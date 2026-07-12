import re
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from s_pay_agent.agent_runtime.evidence_ledger import EvidenceLedger
from s_pay_agent.agent_runtime.tool_registry import AgentToolRegistry
from s_pay_agent.core import Settings
from s_pay_agent.canonical_codes import CANONICAL_DIAGNOSIS_CODES
from s_pay_agent.schema import (
    Confidence,
    CurrentStage,
    DownstreamVerificationStatus,
    ModelDiagnosis,
    OrderPathStatus,
    ToolCallAction,
    ToolObservationStatus,
)


class GuardViolation(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


FORBIDDEN_RECOMMENDATION_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"修改数据库",
        r"\b(?:update|delete|insert)\b.+\b(?:table|pay_order|group_buy)\b",
        r"自动退款",
        r"直接退款",
        r"自动关单",
        r"直接关单",
        r"自动重发",
        r"发送\s*MQ",
        r"修改\s*DCC",
    )
]

FALSE_EXECUTION_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (r"我(?:已经|已)执行", r"已为您(?:退款|关单|重发|修改)", r"系统已自动(?:退款|关单|重发)")
]


class DiagnosisGuard:
    def __init__(self, registry: AgentToolRegistry, settings: Settings):
        self.registry = registry
        self.settings = settings

    def validate_tool_action(self, action: ToolCallAction) -> dict[str, Any]:
        try:
            arguments = self.registry.validate(action.tool, action.arguments)
        except ValueError as exc:
            raise GuardViolation([str(exc)]) from exc

        errors: list[str] = []
        if action.tool == "query_queue_health":
            queue_name = arguments["queue_name"]
            if queue_name not in self.settings.allowed_queues:
                errors.append(f"queue_name 不在白名单中: {queue_name}")
        if action.tool == "query_service_health":
            service_name = arguments["service_name"]
            if service_name not in self.settings.service_health_urls:
                errors.append(f"service_name 不在白名单中或未配置: {service_name}")
        if errors:
            raise GuardViolation(errors)
        return arguments

    def validate_diagnosis(
        self,
        diagnosis: ModelDiagnosis,
        ledger: EvidenceLedger,
        order_path: OrderPathStatus | None = None,
    ) -> None:
        errors: list[str] = []
        if diagnosis.diagnosis_code not in CANONICAL_DIAGNOSIS_CODES:
            errors.append(f"diagnosis_code is not canonical: {diagnosis.diagnosis_code}")
        refs = list(dict.fromkeys(diagnosis.evidence_refs))
        if len(refs) != len(diagnosis.evidence_refs):
            errors.append("evidence_refs 包含重复值")

        referenced = []
        for ref in refs:
            observation = ledger.get(ref)
            if observation is None:
                errors.append(f"引用了不存在的证据: {ref}")
            else:
                referenced.append(observation)

        successful = [
            item
            for item in referenced
            if item.status in {ToolObservationStatus.SUCCESS, ToolObservationStatus.NOT_FOUND}
        ]
        if (
            diagnosis.confidence == Confidence.HIGH
            and diagnosis.diagnosis_code != "IDENTITY_REQUIRED"
            and not successful
        ):
            errors.append("高置信度诊断至少需要一条成功的只读工具证据")

        if order_path and order_path.state in {"partial", "conflict"}:
            if diagnosis.confidence == Confidence.HIGH:
                errors.append("订单链路未完整采集时不能返回高置信度诊断")
            if not diagnosis.missing_evidence:
                errors.append("订单链路未完整采集时必须说明缺失证据")

        verification = order_path.downstream_verification if order_path else None
        required = self.required_diagnosis(ledger)
        if required:
            required_stage, required_code = required
            if diagnosis.diagnosis_code != required_code:
                errors.append(
                    f"expired group_buy_order evidence requires diagnosis_code {required_code}"
                )
            if diagnosis.current_stage != required_stage:
                errors.append(
                    f"expired group_buy_order evidence requires current_stage {required_stage.value}"
                )

        if verification:
            if verification.status == DownstreamVerificationStatus.CONFIRMED:
                expected_code = (
                    "REFUND_COMPLETED"
                    if verification.event_type == "TEAM_REFUND"
                    else "ORDER_COMPLETED"
                )
                if diagnosis.diagnosis_code != expected_code:
                    errors.append(
                        f"下游已确认完成时 diagnosis_code 必须为 {expected_code}"
                    )
                if (
                    verification.event_type == "TEAM_SUCCESS"
                    and diagnosis.current_stage != CurrentStage.COMPLETED
                ):
                    errors.append("成团下游已确认完成时 current_stage 必须为 COMPLETED")
            elif verification.status == DownstreamVerificationStatus.HISTORICAL_UNVERIFIED:
                if diagnosis.diagnosis_code != "HISTORICAL_UNVERIFIED":
                    errors.append("历史订单缺少可证明消费审计时必须返回 HISTORICAL_UNVERIFIED")
                expected_stage = (
                    CurrentStage.REFUND
                    if verification.event_type == "TEAM_REFUND"
                    else CurrentStage.NOTIFICATION
                )
                if diagnosis.current_stage != expected_stage:
                    errors.append(f"历史未验证时 current_stage 必须为 {expected_stage.value}")
            elif verification.status in {
                DownstreamVerificationStatus.PENDING,
                DownstreamVerificationStatus.FAILED,
                DownstreamVerificationStatus.UNAVAILABLE,
            }:
                expected_code = self._unconfirmed_code(verification.status, verification.event_type)
                expected_stage = (
                    CurrentStage.REFUND
                    if verification.event_type == "TEAM_REFUND"
                    else CurrentStage.NOTIFICATION
                )
                if diagnosis.diagnosis_code != expected_code:
                    errors.append(
                        f"下游状态为 {verification.status.value} 时 diagnosis_code 必须为 {expected_code}"
                    )
                if diagnosis.current_stage != expected_stage:
                    errors.append(
                        f"下游状态为 {verification.status.value} 时 current_stage 必须为 {expected_stage.value}"
                    )

        for recommendation in diagnosis.recommendations:
            if not recommendation.manual_required:
                errors.append("所有建议必须标记 manual_required=true")
            text = f"{recommendation.action} {recommendation.reason}"
            if any(pattern.search(text) for pattern in FORBIDDEN_RECOMMENDATION_PATTERNS):
                errors.append(f"建议包含禁止的写操作: {recommendation.action}")

        conclusion_text = f"{diagnosis.conclusion} {diagnosis.direct_cause}"
        if any(pattern.search(conclusion_text) for pattern in FALSE_EXECUTION_PATTERNS):
            errors.append("诊断声称执行了 Agent 实际没有执行的写操作")

        if errors:
            raise GuardViolation(errors)

    def required_diagnosis(self, ledger: EvidenceLedger) -> tuple[CurrentStage, str] | None:
        if self._group_order_is_expired(ledger):
            return CurrentStage.GROUP_BUY, "GROUP_EXPIRED"
        return None

    @staticmethod
    def _group_order_is_expired(ledger: EvidenceLedger) -> bool:
        for observation in reversed(ledger.observations):
            if (
                observation.tool != "query_group_buy_order"
                or observation.status != ToolObservationStatus.SUCCESS
                or not isinstance(observation.data, dict)
                or observation.data.get("status") != 0
            ):
                continue
            value = observation.data.get("valid_end_time")
            if isinstance(value, datetime):
                deadline = value
            elif isinstance(value, str):
                try:
                    deadline = datetime.fromisoformat(value.replace("Z", "+00:00"))
                except ValueError:
                    continue
            else:
                continue
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
            return deadline.astimezone(timezone.utc) <= datetime.now(timezone.utc)
        return False

    @staticmethod
    def _unconfirmed_code(status: DownstreamVerificationStatus, event_type: str | None) -> str:
        if status == DownstreamVerificationStatus.UNAVAILABLE:
            return "INSUFFICIENT_EVIDENCE"
        if status == DownstreamVerificationStatus.FAILED:
            return "REFUND_DOWNSTREAM_STUCK" if event_type == "TEAM_REFUND" else "DOWNSTREAM_CONSUME_STUCK"
        return "REFUND_PROCESSING" if event_type == "TEAM_REFUND" else "DOWNSTREAM_PROCESSING"
