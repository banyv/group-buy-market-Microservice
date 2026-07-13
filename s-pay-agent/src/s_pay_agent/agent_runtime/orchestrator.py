import asyncio
import logging
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from s_pay_agent.agent_runtime.evidence_ledger import EvidenceLedger
from s_pay_agent.agent_runtime.guard import DiagnosisGuard, GuardViolation
from s_pay_agent.agent_runtime.order_path import OrderPathCollector
from s_pay_agent.agent_runtime.tool_executor import ToolExecutor
from s_pay_agent.agent_runtime.tool_registry import AgentToolRegistry
from s_pay_agent.core import ModelBackend, Settings
from s_pay_agent.llm import AgentModelRouter, ModelUnavailable, render_diagnosis_template
from s_pay_agent.schema import (
    CollectOrderPathAction,
    Confidence,
    CurrentStage,
    DiagnosisOutcome,
    DiagnosisRequest,
    DiagnosisResult,
    ExecutionSummary,
    FinishAction,
    ModelDiagnosis,
    RecommendedAction,
    OrderPathStatus,
    ToolCallAction,
)

logger = logging.getLogger(__name__)


class ModelDrivenDiagnosisService:
    def __init__(
        self,
        model_router: AgentModelRouter,
        tool_executor: ToolExecutor,
        registry: AgentToolRegistry,
        guard: DiagnosisGuard,
        settings: Settings,
    ):
        self.model_router = model_router
        self.tool_executor = tool_executor
        self.registry = registry
        self.guard = guard
        self.settings = settings
        self.order_path_collector = OrderPathCollector(tool_executor, settings)

    async def close(self) -> None:
        await self.model_router.close()
        await self.tool_executor.close()

    async def diagnose(self, request: DiagnosisRequest) -> DiagnosisResult:
        request_id = str(uuid4())
        ledger = EvidenceLedger()
        summary = ExecutionSummary()
        try:
            async with asyncio.timeout(self.settings.AGENT_TOTAL_TIMEOUT_SECONDS):
                result = await self._run(request, request_id, ledger, summary)
        except TimeoutError:
            result = self._partial_result(
                request,
                request_id,
                ledger,
                code="AGENT_TOTAL_TIMEOUT",
                conclusion="诊断超过总耗时限制",
                cause="模型规划或只读工具查询没有在规定时间内完成。",
                missing=["诊断工作流超时"],
            )
        return self._attach_execution_summary(result, summary)

    async def _run(
        self,
        request: DiagnosisRequest,
        request_id: str,
        ledger: EvidenceLedger,
        summary: ExecutionSummary,
    ) -> DiagnosisResult:
        order_path = OrderPathStatus(state="not_requested")
        validation_feedback: list[str] = []
        invalid_counts: dict[ModelBackend, int] = {}
        excluded: set[ModelBackend] = set()
        preferred: ModelBackend | None = None
        tool_calls = 0
        # The controlled fixed chain is one model action and does not consume the
        # supplemental-tool budget.
        max_turns = self.settings.AGENT_MAX_STEPS + self.settings.MODEL_MAX_RETRIES * 4 + 3

        for _ in range(max_turns):
            must_finish = tool_calls >= self.settings.AGENT_MAX_STEPS
            context = self._context(
                request,
                request_id,
                ledger,
                validation_feedback,
                order_path=order_path,
                must_finish=must_finish,
            )
            try:
                response = await self.model_router.next_action(
                    context,
                    preferred=preferred,
                    excluded=excluded,
                )
            except ModelUnavailable:
                if must_finish:
                    return self._partial_result(
                        request,
                        request_id,
                        ledger,
                        code="AGENT_MAX_STEPS_EXCEEDED",
                        conclusion="诊断达到最大工具调用次数",
                        cause="模型在查询次数用尽后仍未返回合法的最终诊断。",
                        missing=["模型最终诊断"],
                        order_path=order_path,
                    )
                return self._partial_result(
                    request,
                    request_id,
                    ledger,
                    code="MODEL_UNAVAILABLE",
                    conclusion="诊断模型暂时不可用（GPT 主模型未能完成规划）",
                    cause="已配置的 GPT 主模型未在时限内返回合法的诊断动作。",
                    missing=["GPT primary model planning result"],
                    order_path=order_path,
                )

            preferred = response.backend
            action = response.action
            if summary.first_plan_action is None:
                summary.model_backend = response.backend.value
                summary.first_plan_action = action.action
                summary.first_plan_reason = getattr(action, "reason", None)
            logger.info(
                "model action selected request_id=%s backend=%s action=%s tool_calls=%d",
                request_id,
                response.backend.value,
                action.action,
                tool_calls,
            )
            if isinstance(action, CollectOrderPathAction):
                try:
                    self.guard.validate_collect_order_path_action(action, request, order_path)
                except GuardViolation as exc:
                    self._reject_backend(
                        response.backend,
                        "；".join(exc.errors),
                        validation_feedback,
                        invalid_counts,
                        excluded,
                    )
                    preferred = None if response.backend in excluded else response.backend
                    continue

                order_path = await self.order_path_collector.collect(request, ledger)
                summary.order_path_state = order_path.state
                continue

            if isinstance(action, ToolCallAction):
                if request.order_id and order_path.state == "not_requested":
                    self._reject_backend(
                        response.backend,
                        "带 order_id 的请求必须先输出 collect_order_path。",
                        validation_feedback,
                        invalid_counts,
                        excluded,
                    )
                    preferred = None if response.backend in excluded else response.backend
                    continue
                if must_finish:
                    self._reject_backend(
                        response.backend,
                        "工具调用已达到上限，下一步必须输出 finish。",
                        validation_feedback,
                        invalid_counts,
                        excluded,
                    )
                    preferred = None if response.backend in excluded else response.backend
                    continue
                try:
                    arguments = self.guard.validate_tool_action(action)
                except GuardViolation as exc:
                    self._reject_backend(
                        response.backend,
                        "；".join(exc.errors),
                        validation_feedback,
                        invalid_counts,
                        excluded,
                    )
                    preferred = None if response.backend in excluded else response.backend
                    continue

                reused = ledger.reused(action.tool, arguments)
                if reused:
                    self._reject_backend(
                        response.backend,
                        f"重复工具调用已拒绝，请使用已有证据 {reused.observation_id}。",
                        validation_feedback,
                        invalid_counts,
                        excluded,
                    )
                    preferred = None if response.backend in excluded else response.backend
                    continue

                observation = await self.tool_executor.execute(action.tool, arguments)
                ledger.add(observation)
                tool_calls += 1
                continue

            if isinstance(action, FinishAction):
                try:
                    self.guard.validate_diagnosis(
                        action.diagnosis,
                        ledger,
                        order_path,
                        requires_order_path=bool(request.order_id),
                    )
                except GuardViolation as exc:
                    logger.warning(
                        "model diagnosis rejected request_id=%s backend=%s errors=%s",
                        request_id,
                        response.backend.value,
                        exc.errors,
                    )
                    required = self.guard.required_diagnosis(ledger, order_path)
                    if required is not None:
                        return self._evidence_bound_result(
                            request,
                            request_id,
                            ledger,
                            current_stage=required[0],
                            diagnosis_code=required[1],
                            order_path=order_path,
                        )
                    self._reject_backend(
                        response.backend,
                        "；".join(exc.errors),
                        validation_feedback,
                        invalid_counts,
                        excluded,
                    )
                    preferred = None if response.backend in excluded else response.backend
                    continue
                return self._model_result(
                    request, request_id, ledger, action.diagnosis, order_path=order_path
                )

        return self._partial_result(
            request,
            request_id,
            ledger,
            code="AGENT_MAX_STEPS_EXCEEDED",
            conclusion="诊断没有在最大步骤内收敛",
            cause="模型重复或持续产生无效动作，工作流已停止。",
            missing=["模型最终诊断"],
            order_path=order_path,
        )

    def _context(
        self,
        request: DiagnosisRequest,
        request_id: str,
        ledger: EvidenceLedger,
        validation_feedback: list[str],
        *,
        order_path: OrderPathStatus,
        must_finish: bool,
    ) -> dict[str, Any]:
        return {
            "task": "诊断拼团交易当前阶段、故障原因并给出只读人工排查建议",
            "request_id": request_id,
            "evaluation_time_utc": datetime.now(timezone.utc).isoformat(),
            "request": request.model_dump(mode="json"),
            "available_tools": self.registry.prompt_schemas(),
            "controlled_workflow": {
                "action": "collect_order_path",
                "required_before_finish": bool(request.order_id),
                "order_id": request.order_id,
                "description": (
                    "当 request.order_id 有值且订单链尚未采集时，必须先输出此动作。"
                ),
            },
            "observations": ledger.prompt_payload(),
            "order_path": order_path.model_dump(mode="json"),
            "validation_feedback": validation_feedback[-5:],
            "must_finish": must_finish,
            "finish_schema": {
                "top_level": {
                    "action": "finish",
                    "diagnosis": "required object containing every diagnosis field",
                },
                "current_stage": [item.value for item in CurrentStage],
                "confidence": [item.value for item in Confidence],
                "recommendation_priority": ["HIGH", "MEDIUM", "LOW"],
                "recommendation_fields": [
                    "priority",
                    "action",
                    "reason",
                    "manual_required",
                ],
            },
        }

    def _reject_backend(
        self,
        backend: ModelBackend,
        feedback: str,
        validation_feedback: list[str],
        invalid_counts: dict[ModelBackend, int],
        excluded: set[ModelBackend],
    ) -> None:
        validation_feedback.append(feedback)
        invalid_counts[backend] = invalid_counts.get(backend, 0) + 1
        if invalid_counts[backend] >= max(2, self.settings.MODEL_MAX_RETRIES):
            excluded.add(backend)

    def _model_result(
        self,
        request: DiagnosisRequest,
        request_id: str,
        ledger: EvidenceLedger,
        diagnosis: ModelDiagnosis,
        *,
        order_path: OrderPathStatus | None = None,
    ) -> DiagnosisResult:
        diagnosis = self._clarify_unpaid_refund_diagnosis(diagnosis, ledger, order_path)
        identity, _ = ledger.resolve_identity(request)
        path_missing = order_path.missing_evidence if order_path else []
        missing = list(
            dict.fromkeys([*diagnosis.missing_evidence, *path_missing, *ledger.missing_evidence()])
        )
        candidates = ledger.candidate_orders()
        outcome = DiagnosisOutcome.DIAGNOSED
        if diagnosis.diagnosis_code == "IDENTITY_REQUIRED":
            outcome = DiagnosisOutcome.NEEDS_INPUT
        elif diagnosis.diagnosis_code == "MULTIPLE_ORDERS":
            outcome = DiagnosisOutcome.NEEDS_SELECTION
        elif diagnosis.diagnosis_code == "ORDER_NOT_FOUND":
            outcome = DiagnosisOutcome.NOT_FOUND
        elif order_path is not None and order_path.state == "partial":
            outcome = DiagnosisOutcome.PARTIAL

        result = DiagnosisResult(
            request_id=request_id,
            diagnosed_at=datetime.now(timezone.utc),
            outcome=outcome,
            resolved_identity=identity,
            current_stage=diagnosis.current_stage,
            diagnosis_code=diagnosis.diagnosis_code,
            conclusion=diagnosis.conclusion,
            direct_cause=diagnosis.direct_cause,
            evidence=ledger.evidence(diagnosis.evidence_refs),
            recommendations=diagnosis.recommendations,
            confidence=diagnosis.confidence,
            missing_evidence=missing,
            candidate_orders=candidates,
            order_path=order_path,
        )
        result.rendered_message = render_diagnosis_template(result)
        return result

    @staticmethod
    def _clarify_unpaid_refund_diagnosis(
        diagnosis: ModelDiagnosis,
        ledger: EvidenceLedger,
        order_path: OrderPathStatus | None,
    ) -> ModelDiagnosis:
        """Avoid describing an unpaid cancellation as a money refund."""
        verification = order_path.downstream_verification if order_path else None
        if not verification or verification.event_type != "TEAM_REFUND":
            return diagnosis

        for observation in ledger.observations:
            if observation.tool != "query_pay_order" or not isinstance(observation.data, dict):
                continue
            pay_order = observation.data
            if pay_order.get("status") == "CLOSE" and pay_order.get("pay_time") is None:
                return diagnosis.model_copy(
                    update={
                        "conclusion": "订单未完成支付，现已取消；拼团退单通知已被商城成功处理，锁定资源已释放。",
                        "direct_cause": "商城订单状态为 CLOSE 且 pay_time 为空，没有已付款证据；拼团退单通知已被下游成功消费，不表示发生了资金退款。",
                    }
                )
        return diagnosis

    def _evidence_bound_result(
        self,
        request: DiagnosisRequest,
        request_id: str,
        ledger: EvidenceLedger,
        *,
        current_stage: CurrentStage,
        diagnosis_code: str,
        order_path: OrderPathStatus | None,
    ) -> DiagnosisResult:
        identity, _ = ledger.resolve_identity(request)
        outcome = DiagnosisOutcome.DIAGNOSED
        confidence = Confidence.HIGH
        recommendations: list[RecommendedAction] = []
        missing = list(
            dict.fromkeys(
                [
                    *(order_path.missing_evidence if order_path else []),
                    *ledger.missing_evidence(),
                ]
            )
        )
        conclusion = "固定证据要求该诊断结论。"
        cause = "Guard 根据已采集的只读订单证据限制了诊断码和处理阶段。"

        if diagnosis_code == "ORDER_NOT_FOUND":
            outcome = DiagnosisOutcome.NOT_FOUND
            conclusion = "未找到与输入订单号关联的商城或拼团订单。"
            cause = "固定订单链已分别按商城订单号、支付流水号和拼团内部订单号查询，均未匹配记录。"
        elif diagnosis_code == "IDENTITY_CONFLICT":
            outcome = DiagnosisOutcome.PARTIAL
            conclusion = "输入订单号关联到了冲突的拼团身份，不能合并诊断。"
            cause = "固定订单链解析出了多个不一致的业务对象。"
            recommendations = [
                RecommendedAction(
                    priority="HIGH",
                    action="人工核对订单号、支付流水号和团号的对应关系。",
                    reason="避免将不同订单的证据混合后得出错误结论。",
                    manual_required=True,
                )
            ]
        elif diagnosis_code == "DATA_SOURCE_UNAVAILABLE":
            outcome = DiagnosisOutcome.PARTIAL
            confidence = Confidence.LOW
            conclusion = "订单核心链路数据暂时无法完整读取，当前不能确认订单状态。"
            cause = "至少一个必需的商城或拼团只读查询不可用。"
            recommendations = [
                RecommendedAction(
                    priority="HIGH",
                    action="检查商城与拼团数据库的只读账号、网络和表结构。",
                    reason="恢复核心订单查询后才能继续基于真实证据诊断。",
                    manual_required=True,
                )
            ]
        elif diagnosis_code == "GROUP_EXPIRED":
            conclusion = "拼团尚未成团且有效期已经结束。"
            cause = "只读拼团主单显示 status=0，且 valid_end_time 已早于本次诊断时刻。"
            recommendations = [
                RecommendedAction(
                    priority="HIGH",
                    action="人工核对过期团的退款或关单业务流程。",
                    reason="订单在有效期结束前未达到成团人数，后续处理需由业务侧按既有流程确认。",
                    manual_required=True,
                )
            ]

        result = DiagnosisResult(
            request_id=request_id,
            diagnosed_at=datetime.now(timezone.utc),
            outcome=(DiagnosisOutcome.PARTIAL if order_path and order_path.state == "partial" else outcome),
            resolved_identity=identity,
            current_stage=current_stage,
            diagnosis_code=diagnosis_code,
            conclusion=conclusion,
            direct_cause=cause,
            evidence=ledger.evidence(),
            recommendations=recommendations,
            confidence=confidence,
            missing_evidence=missing,
            order_path=order_path,
        )
        result.rendered_message = render_diagnosis_template(result)
        return result

    @staticmethod
    def _attach_execution_summary(
        result: DiagnosisResult,
        summary: ExecutionSummary,
    ) -> DiagnosisResult:
        if result.order_path is not None:
            summary.order_path_state = result.order_path.state
        result.execution_summary = summary
        result.rendered_message = render_diagnosis_template(result)
        return result

    def _order_not_found_result(
        self,
        request: DiagnosisRequest,
        request_id: str,
        ledger: EvidenceLedger,
        order_path: OrderPathStatus,
    ) -> DiagnosisResult:
        identity, _ = ledger.resolve_identity(request)
        result = DiagnosisResult(
            request_id=request_id,
            diagnosed_at=datetime.now(timezone.utc),
            outcome=DiagnosisOutcome.NOT_FOUND,
            resolved_identity=identity,
            current_stage=CurrentStage.IDENTITY,
            diagnosis_code="ORDER_NOT_FOUND",
            conclusion="没有找到对应订单",
            direct_cause="商城支付单和拼团订单记录均未匹配输入的订单号",
            evidence=ledger.evidence(),
            confidence=Confidence.HIGH,
            missing_evidence=order_path.missing_evidence,
            order_path=order_path,
        )
        result.rendered_message = render_diagnosis_template(result)
        return result

    def _identity_conflict_result(
        self,
        request: DiagnosisRequest,
        request_id: str,
        ledger: EvidenceLedger,
        conflict: str,
        *,
        order_path: OrderPathStatus | None = None,
    ) -> DiagnosisResult:
        identity, _ = ledger.resolve_identity(request)
        result = DiagnosisResult(
            request_id=request_id,
            diagnosed_at=datetime.now(timezone.utc),
            outcome=DiagnosisOutcome.PARTIAL,
            resolved_identity=identity,
            current_stage=CurrentStage.IDENTITY,
            diagnosis_code="IDENTITY_CONFLICT",
            conclusion="提供的标识指向不同业务对象",
            direct_cause=conflict,
            evidence=ledger.evidence(),
            recommendations=[
                RecommendedAction(
                    priority="HIGH",
                    action="核对订单号和团号",
                    reason="禁止把不同订单的证据合并诊断",
                    manual_required=True,
                )
            ],
            confidence=Confidence.HIGH,
            missing_evidence=ledger.missing_evidence(),
            order_path=order_path,
        )
        result.rendered_message = render_diagnosis_template(result)
        return result

    def _partial_result(
        self,
        request: DiagnosisRequest,
        request_id: str,
        ledger: EvidenceLedger,
        *,
        code: str,
        conclusion: str,
        cause: str,
        missing: list[str],
        order_path: OrderPathStatus | None = None,
    ) -> DiagnosisResult:
        identity, conflict = ledger.resolve_identity(request)
        if conflict:
            return self._identity_conflict_result(
                request, request_id, ledger, conflict, order_path=order_path
            )
        result = DiagnosisResult(
            request_id=request_id,
            diagnosed_at=datetime.now(timezone.utc),
            outcome=DiagnosisOutcome.PARTIAL,
            resolved_identity=identity,
            current_stage=CurrentStage.UNKNOWN,
            diagnosis_code=code,
            conclusion=conclusion,
            direct_cause=cause,
            evidence=ledger.evidence(),
            recommendations=[
                RecommendedAction(
                    priority="HIGH",
                    action="检查模型服务配置和运行状态",
                    reason="恢复模型后才能继续自主规划诊断",
                    manual_required=True,
                )
            ],
            confidence=Confidence.LOW,
            missing_evidence=list(
                dict.fromkeys([*missing, *ledger.missing_evidence()])
            ),
            candidate_orders=ledger.candidate_orders(),
            order_path=order_path,
        )
        result.rendered_message = render_diagnosis_template(result)
        return result
