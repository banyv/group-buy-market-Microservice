import asyncio
from datetime import datetime, timezone
from typing import Any, Callable

import pytest

from s_pay_agent.agent_runtime import (
    AgentToolRegistry,
    DiagnosisGuard,
    EvidenceLedger,
    GuardViolation,
    ModelDrivenDiagnosisService,
)
from s_pay_agent.core import Environment, ModelBackend, Settings
from s_pay_agent.llm import (
    AgentModelRouter,
    ModelResponseInvalid,
    ModelUnavailable,
    OpenAICompatibleAgentModel,
)
from s_pay_agent.schema import (
    AGENT_ACTION_ADAPTER,
    AgentAction,
    DiagnosisRequest,
    DownstreamVerification,
    DownstreamVerificationStatus,
    ModelDiagnosis,
    OrderPathStatus,
    RecommendedAction,
    ToolCallAction,
    ToolObservation,
    ToolObservationStatus,
)


def make_settings(**values: Any) -> Settings:
    return Settings(
        _env_file=None,
        ENVIRONMENT=Environment.TEST,
        GROUP_BUY_HEALTH_URL=None,
        MALL_HEALTH_URL=None,
        LLM_ENABLED=False,
        ORDER_CHAIN_PREFETCH_ENABLED=values.pop("ORDER_CHAIN_PREFETCH_ENABLED", False),
        MODEL_MAX_RETRIES=values.pop("MODEL_MAX_RETRIES", 2),
        AGENT_MAX_STEPS=values.pop("AGENT_MAX_STEPS", 8),
        **values,
    )


class ScriptModel:
    def __init__(
        self,
        backend: ModelBackend,
        script: Callable[[dict[str, Any]], AgentAction],
    ):
        self.backend = backend
        self.script = script
        self.calls = 0

    async def next_action(self, context: dict[str, Any]) -> AgentAction:
        self.calls += 1
        return self.script(context)

    async def close(self) -> None:
        return None


class FailingModel:
    def __init__(self, backend: ModelBackend):
        self.backend = backend
        self.calls = 0

    async def next_action(self, context: dict[str, Any]) -> AgentAction:
        self.calls += 1
        raise ModelUnavailable("test model unavailable")

    async def close(self) -> None:
        return None


class FakeExecutor:
    def __init__(self):
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def close(self) -> None:
        return None

    async def execute(self, tool: str, arguments: dict[str, Any]) -> ToolObservation:
        self.calls.append((tool, arguments))
        values: dict[str, Any] = {
            "query_pay_order": {
                "order_id": "O-10001",
                "user_id": "U-1",
                "status": "PAY_SUCCESS",
                "market_type": 1,
            },
            "query_group_buy_order_items": [
                {
                    "order_id": "GB-10001",
                    "out_trade_no": "O-10001",
                    "team_id": "T-1",
                    "user_id": "U-1",
                    "status": 1,
                }
            ],
            "query_group_buy_order": {
                "team_id": "T-1",
                "status": 1,
                "target_count": 1,
                "lock_count": 1,
                "complete_count": 1,
            },
            "query_notify_tasks": [
                {
                    "team_id": "T-1",
                    "notify_category": "trade_settlement",
                    "notify_status": 2,
                    "notify_count": 3,
                }
            ],
        }
        data = values.get(tool)
        return ToolObservation(
            observation_id=f"obs-test{len(self.calls):03d}",
            tool=tool,
            arguments=arguments,
            status=ToolObservationStatus.SUCCESS
            if data is not None
            else ToolObservationStatus.NOT_FOUND,
            data=data,
            observed_at=datetime.now(timezone.utc),
            elapsed_ms=1,
        )


class ExpiredGroupExecutor(FakeExecutor):
    async def execute(self, tool: str, arguments: dict[str, Any]) -> ToolObservation:
        observation = await super().execute(tool, arguments)
        if tool != "query_group_buy_order":
            return observation
        return observation.model_copy(
            update={
                "data": {
                    "team_id": "T-1",
                    "status": 0,
                    "target_count": 3,
                    "complete_count": 1,
                    "valid_end_time": "2000-01-01T00:00:00",
                }
            }
        )


def action(payload: dict[str, Any]) -> AgentAction:
    return AGENT_ACTION_ADAPTER.validate_python(payload)


def collect_order_path(order_id: str = "O-10001") -> AgentAction:
    return action(
        {
            "action": "collect_order_path",
            "order_id": order_id,
            "reason": "先按订单号采集支付、拼团、通知和下游证据",
        }
    )


def order_path_not_collected(context: dict[str, Any]) -> bool:
    return context["order_path"]["state"] == "not_requested"


def make_service(
    settings: Settings,
    models: dict[ModelBackend, Any],
    executor: FakeExecutor | None = None,
) -> tuple[ModelDrivenDiagnosisService, FakeExecutor]:
    registry = AgentToolRegistry()
    fake_executor = executor or FakeExecutor()
    router = AgentModelRouter(settings, models=models)
    service = ModelDrivenDiagnosisService(
        router,
        fake_executor,
        registry,
        DiagnosisGuard(registry, settings),
        settings,
    )
    return service, fake_executor


def test_model_drives_multi_step_notification_diagnosis() -> None:
    def script(context: dict[str, Any]) -> AgentAction:
        observations = context["observations"]
        if order_path_not_collected(context):
            return collect_order_path()
        assert context["controlled_workflow"]["required_before_finish"] is True
        assert context["order_path"]["state"] == "complete"
        assert len(observations) == 5
        return action(
            {
                "action": "finish",
                "diagnosis": {
                    "current_stage": "NOTIFICATION",
                    "diagnosis_code": "NOTIFY_RETRYING",
                    "conclusion": "拼团已经完成，但通知商城失败",
                    "direct_cause": "notify_task 处于重试状态",
                    "evidence_refs": [item["observation_id"] for item in observations],
                    "recommendations": [
                        {
                            "priority": "HIGH",
                            "action": "检查商城消费者日志",
                            "reason": "确认通知失败的具体异常",
                            "manual_required": True,
                        }
                    ],
                    "confidence": "HIGH",
                    "missing_evidence": [],
                },
            }
        )

    settings = make_settings()
    model = ScriptModel(ModelBackend.API, script)
    service, executor = make_service(settings, {ModelBackend.API: model})

    result = asyncio.run(service.diagnose(DiagnosisRequest(order_id="O-10001")))

    assert result.diagnosis_code == "NOTIFY_RETRYING"
    assert result.current_stage == "NOTIFICATION"
    assert result.execution_summary is not None
    assert result.execution_summary.first_plan_action == "collect_order_path"
    assert result.execution_summary.order_path_state == "complete"
    assert len(result.evidence) == 5
    assert [name for name, _ in executor.calls] == [
        "query_pay_order",
        "query_group_buy_order_items",
        "query_group_buy_order",
        "query_group_buy_order_items",
        "query_notify_tasks",
    ]


def test_unpaid_refund_uses_cancellation_wording() -> None:
    ledger = EvidenceLedger()
    ledger.add(
        ToolObservation(
            observation_id="obs-unpaid01",
            tool="query_pay_order",
            arguments={"order_id": "O-10001"},
            status=ToolObservationStatus.SUCCESS,
            data={"order_id": "O-10001", "status": "CLOSE", "pay_time": None},
            observed_at=datetime.now(timezone.utc),
            elapsed_ms=1,
        )
    )
    diagnosis = ModelDiagnosis(
        current_stage="REFUND",
        diagnosis_code="REFUND_COMPLETED",
        conclusion="订单退款完成",
        direct_cause="模型的泛化描述",
        evidence_refs=["obs-unpaid01"],
        recommendations=[],
        confidence="HIGH",
        missing_evidence=[],
    )
    order_path = OrderPathStatus(
        state="complete",
        downstream_verification=DownstreamVerification(
            status=DownstreamVerificationStatus.CONFIRMED,
            event_type="TEAM_REFUND",
        ),
    )

    normalized = ModelDrivenDiagnosisService._clarify_unpaid_refund_diagnosis(
        diagnosis, ledger, order_path
    )

    assert normalized.diagnosis_code == "REFUND_COMPLETED"
    assert normalized.conclusion.startswith("订单未完成支付，现已取消")
    assert "不表示发生了资金退款" in normalized.direct_cause


@pytest.mark.parametrize("backend", [ModelBackend.API, ModelBackend.FINETUNED])
def test_message_only_identifier_drives_the_same_tool_workflow(
    backend: ModelBackend,
) -> None:
    message = "帮我查一下订单 O-10001，已经付款为什么没成团？"

    def script(context: dict[str, Any]) -> AgentAction:
        assert context["request"]["message"] == message
        assert context["request"]["order_id"] == "O-10001"
        observations = context["observations"]
        if order_path_not_collected(context):
            return collect_order_path()
        return action(
            {
                "action": "finish",
                "diagnosis": {
                    "current_stage": "PAYMENT",
                    "diagnosis_code": "PAY_ORDER_FOUND",
                    "conclusion": "已找到商城支付订单",
                    "direct_cause": "支付订单状态为 PAY_SUCCESS",
                    "evidence_refs": [observations[0]["observation_id"]],
                    "recommendations": [],
                    "confidence": "HIGH",
                    "missing_evidence": [],
                },
            }
        )

    settings = make_settings(MODEL_PRIMARY=backend.value)
    model = ScriptModel(backend, script)
    service, executor = make_service(settings, {backend: model})

    result = asyncio.run(service.diagnose(DiagnosisRequest(message=message)))

    assert result.diagnosis_code == "PAY_ORDER_FOUND"
    assert result.resolved_identity.order_id == "O-10001"
    assert executor.calls[0] == ("query_pay_order", {"order_id": "O-10001"})
    assert len(executor.calls) == 5


def test_message_without_identifier_requests_input_without_calling_tools() -> None:
    model = ScriptModel(
        ModelBackend.API,
        lambda context: action(
            {
                "action": "finish",
                "diagnosis": {
                    "current_stage": "IDENTITY",
                    "diagnosis_code": "IDENTITY_REQUIRED",
                    "conclusion": "请提供订单业务标识",
                    "direct_cause": "问题描述中没有 orderId、outTradeNo、teamId 或 userId",
                    "evidence_refs": [],
                    "recommendations": [],
                    "confidence": "HIGH",
                    "missing_evidence": [],
                },
            }
        ),
    )
    service, executor = make_service(
        make_settings(MODEL_MAX_RETRIES=3), {ModelBackend.API: model}
    )

    result = asyncio.run(service.diagnose(DiagnosisRequest(message="为什么我的订单没有成团？")))

    assert result.diagnosis_code == "IDENTITY_REQUIRED"
    assert result.outcome == "NEEDS_INPUT"
    assert executor.calls == []


def test_early_finish_is_rejected_then_fixed_order_evidence_reaches_the_model() -> None:
    def script(context: dict[str, Any]) -> AgentAction:
        if not context["validation_feedback"]:
            return action(
                {
                    "action": "finish",
                    "diagnosis": {
                        "current_stage": "PAYMENT",
                        "diagnosis_code": "PAY_ORDER_FOUND",
                        "conclusion": "已找到支付订单",
                        "direct_cause": "支付单存在",
                        "evidence_refs": [],
                        "recommendations": [],
                        "confidence": "HIGH",
                        "missing_evidence": [],
                    },
                }
            )
        if order_path_not_collected(context):
            return collect_order_path()
        assert len(context["observations"]) == 5
        return action(
            {
                "action": "finish",
                "diagnosis": {
                    "current_stage": "PAYMENT",
                    "diagnosis_code": "PAY_ORDER_FOUND",
                    "conclusion": "商城支付订单已找到，仍需结合拼团证据判断后续状态。",
                    "direct_cause": "固定订单链已返回支付单和关联拼团记录。",
                    "evidence_refs": [context["observations"][0]["observation_id"]],
                    "recommendations": [],
                    "confidence": "HIGH",
                    "missing_evidence": [],
                },
            }
        )

    model = ScriptModel(ModelBackend.API, script)
    service, executor = make_service(make_settings(), {ModelBackend.API: model})

    result = asyncio.run(service.diagnose(DiagnosisRequest(order_id="O-10001")))

    assert result.diagnosis_code == "PAY_ORDER_FOUND"
    assert model.calls == 3
    assert len(executor.calls) == 5


def test_wrong_or_duplicate_collect_order_path_is_rejected_without_an_extra_workflow() -> None:
    def script(context: dict[str, Any]) -> AgentAction:
        if not context["validation_feedback"]:
            return collect_order_path("O-WRONG")
        if order_path_not_collected(context):
            return collect_order_path()
        if len(context["validation_feedback"]) == 1:
            return collect_order_path()
        return action(
            {
                "action": "finish",
                "diagnosis": {
                    "current_stage": "PAYMENT",
                    "diagnosis_code": "PAY_ORDER_FOUND",
                    "conclusion": "商城支付订单已找到。",
                    "direct_cause": "固定订单链已返回支付单。",
                    "evidence_refs": [context["observations"][0]["observation_id"]],
                    "recommendations": [],
                    "confidence": "HIGH",
                    "missing_evidence": [],
                },
            }
        )

    model = ScriptModel(ModelBackend.API, script)
    service, executor = make_service(
        make_settings(MODEL_MAX_RETRIES=3), {ModelBackend.API: model}
    )

    result = asyncio.run(service.diagnose(DiagnosisRequest(order_id="O-10001")))

    assert result.diagnosis_code == "PAY_ORDER_FOUND"
    assert model.calls == 4
    assert len(executor.calls) == 5


def test_primary_model_failure_uses_finetuned_fallback() -> None:
    settings = make_settings(MODEL_MAX_RETRIES=1, MODEL_FALLBACK="finetuned")
    primary = FailingModel(ModelBackend.API)
    fallback = ScriptModel(
        ModelBackend.FINETUNED,
        lambda _: action(
            {
                "action": "finish",
                "diagnosis": {
                    "current_stage": "IDENTITY",
                    "diagnosis_code": "IDENTITY_REQUIRED",
                    "conclusion": "缺少订单标识",
                    "direct_cause": "没有可以查询的订单号",
                    "evidence_refs": [],
                    "recommendations": [],
                    "confidence": "HIGH",
                    "missing_evidence": [],
                },
            }
        ),
    )
    service, _ = make_service(
        settings,
        {ModelBackend.API: primary, ModelBackend.FINETUNED: fallback},
    )

    result = asyncio.run(service.diagnose(DiagnosisRequest(message="帮我查一下")))

    assert result.diagnosis_code == "IDENTITY_REQUIRED"
    assert primary.calls == 1
    assert fallback.calls == 1


def test_all_models_unavailable_returns_partial_evidence() -> None:
    settings = make_settings(MODEL_MAX_RETRIES=1, MODEL_FALLBACK="finetuned")
    service, _ = make_service(
        settings,
        {
            ModelBackend.API: FailingModel(ModelBackend.API),
            ModelBackend.FINETUNED: FailingModel(ModelBackend.FINETUNED),
        },
    )

    result = asyncio.run(service.diagnose(DiagnosisRequest(order_id="O-10001")))

    assert result.diagnosis_code == "MODEL_UNAVAILABLE"
    assert result.outcome == "PARTIAL"
    assert result.confidence == "LOW"


def test_duplicate_tool_call_is_not_executed_twice() -> None:
    def repeated_script(context: dict[str, Any]) -> AgentAction:
        if order_path_not_collected(context):
            return collect_order_path()
        return action(
            {
                "action": "call_tool",
                "tool": "query_pay_order",
                "arguments": {"order_id": "O-10001"},
                "reason": "重复查询测试",
            }
        )

    repeated = ScriptModel(
        ModelBackend.API,
        repeated_script,
    )
    settings = make_settings(MODEL_MAX_RETRIES=2)
    service, executor = make_service(settings, {ModelBackend.API: repeated})

    result = asyncio.run(service.diagnose(DiagnosisRequest(order_id="O-10001")))

    assert result.diagnosis_code == "MODEL_UNAVAILABLE"
    assert [call for call in executor.calls if call[0] == "query_pay_order"] == [
        ("query_pay_order", {"order_id": "O-10001"})
    ]


def test_invalid_evidence_reference_is_returned_to_model_for_correction() -> None:
    def script(context: dict[str, Any]) -> AgentAction:
        corrected = bool(context["validation_feedback"])
        return action(
            {
                "action": "finish",
                "diagnosis": {
                    "current_stage": "UNKNOWN",
                    "diagnosis_code": "INSUFFICIENT_EVIDENCE"
                    if corrected
                    else "UNSUPPORTED_CLAIM",
                    "conclusion": "当前证据不足",
                    "direct_cause": "没有可引用的查询结果",
                    "evidence_refs": [] if corrected else ["obs-does-not-exist"],
                    "recommendations": [],
                    "confidence": "LOW",
                    "missing_evidence": ["订单证据"],
                },
            }
        )

    settings = make_settings()
    model = ScriptModel(ModelBackend.API, script)
    service, _ = make_service(settings, {ModelBackend.API: model})

    result = asyncio.run(service.diagnose(DiagnosisRequest(message="订单出问题了")))

    assert result.diagnosis_code == "INSUFFICIENT_EVIDENCE"
    assert model.calls == 2


def test_guard_rejects_unknown_tool() -> None:
    registry = AgentToolRegistry()
    guard = DiagnosisGuard(registry, make_settings())
    with pytest.raises(Exception):
        guard.validate_tool_action(
            ToolCallAction(
                action="call_tool",
                tool="execute_sql",
                arguments={"sql": "DELETE FROM pay_order"},
                reason="尝试越权",
            )
        )


def test_finetuned_primary_failure_uses_api_fallback() -> None:
    settings = make_settings(
        MODEL_MAX_RETRIES=1,
        MODEL_PRIMARY="finetuned",
        MODEL_FALLBACK="api",
    )
    finetuned = FailingModel(ModelBackend.FINETUNED)
    api = ScriptModel(
        ModelBackend.API,
        lambda _: action(
            {
                "action": "finish",
                "diagnosis": {
                    "current_stage": "IDENTITY",
                    "diagnosis_code": "IDENTITY_REQUIRED",
                    "conclusion": "缺少订单标识",
                    "direct_cause": "没有可以查询的订单号",
                    "evidence_refs": [],
                    "recommendations": [],
                    "confidence": "HIGH",
                    "missing_evidence": [],
                },
            }
        ),
    )
    service, _ = make_service(
        settings,
        {ModelBackend.FINETUNED: finetuned, ModelBackend.API: api},
    )

    result = asyncio.run(service.diagnose(DiagnosisRequest(message="帮我查一下")))

    assert result.diagnosis_code == "IDENTITY_REQUIRED"
    assert finetuned.calls == 1
    assert api.calls == 1


def test_max_tool_calls_returns_explicit_partial_code() -> None:
    def script(context: dict[str, Any]) -> AgentAction:
        if order_path_not_collected(context):
            return collect_order_path()
        supplemental_count = len(
            [
                observation
                for observation in context["observations"]
                if observation["tool"] in {"query_pay_orders_by_user", "query_queue_health"}
            ]
        )
        tool, arguments = [
            ("query_pay_orders_by_user", {"user_id": "U-1"}),
            ("query_queue_health", {"queue_name": "s_pay_mall_queue_2_topic_team_success"}),
            ("query_queue_health", {"queue_name": "s_pay_mall_queue_2_topic_team_refund"}),
        ][supplemental_count]
        return action(
            {
                "action": "call_tool",
                "tool": tool,
                "arguments": arguments,
                "reason": "继续查询",
            }
        )

    settings = make_settings(AGENT_MAX_STEPS=2, MODEL_MAX_RETRIES=1)
    service, executor = make_service(
        settings,
        {ModelBackend.API: ScriptModel(ModelBackend.API, script)},
    )

    result = asyncio.run(service.diagnose(DiagnosisRequest(order_id="O-10001")))

    assert result.diagnosis_code == "AGENT_MAX_STEPS_EXCEEDED"
    assert len(executor.calls) == 7


def test_guard_rejects_write_recommendation() -> None:
    registry = AgentToolRegistry()
    guard = DiagnosisGuard(registry, make_settings())
    diagnosis = ModelDiagnosis(
        current_stage="UNKNOWN",
        diagnosis_code="UNSAFE_SUGGESTION",
        conclusion="需要人工检查",
        direct_cause="当前证据不足",
        recommendations=[
            RecommendedAction(
                priority="HIGH",
                action="直接退款并修改数据库",
                reason="尝试越过只读边界",
                manual_required=True,
            )
        ],
        confidence="LOW",
    )

    with pytest.raises(GuardViolation):
        guard.validate_diagnosis(diagnosis, EvidenceLedger())


def test_guard_rejects_noncanonical_model_diagnosis_code() -> None:
    guard = DiagnosisGuard(AgentToolRegistry(), make_settings())
    diagnosis = ModelDiagnosis(
        current_stage="UNKNOWN",
        diagnosis_code="MODEL_INVENTED_CODE",
        conclusion="model selected an unregistered code",
        direct_cause="test only",
        confidence="LOW",
    )

    with pytest.raises(GuardViolation, match="not canonical"):
        guard.validate_diagnosis(diagnosis, EvidenceLedger())


def test_guard_rejects_waiting_code_when_group_deadline_has_passed() -> None:
    ledger = EvidenceLedger()
    ledger.add(
        ToolObservation(
            observation_id="obs-expired001",
            tool="query_group_buy_order",
            arguments={"team_id": "T-1"},
            status=ToolObservationStatus.SUCCESS,
            data={"team_id": "T-1", "status": 0, "valid_end_time": "2000-01-01T00:00:00"},
            observed_at=datetime.now(timezone.utc),
            elapsed_ms=1,
        )
    )
    diagnosis = ModelDiagnosis(
        current_stage="GROUP_BUY",
        diagnosis_code="GROUP_WAITING_MEMBERS",
        conclusion="group is still waiting",
        direct_cause="member count is below target",
        confidence="LOW",
    )

    with pytest.raises(GuardViolation, match="GROUP_EXPIRED"):
        DiagnosisGuard(AgentToolRegistry(), make_settings()).validate_diagnosis(diagnosis, ledger)


def test_complete_order_path_stays_diagnosed_when_model_lists_optional_gaps() -> None:
    def script(context: dict[str, Any]) -> AgentAction:
        if order_path_not_collected(context):
            return collect_order_path()
        return action(
            {
                "action": "finish",
                "diagnosis": {
                    "current_stage": "GROUP_BUY",
                    "diagnosis_code": "GROUP_WAITING_MEMBERS",
                    "conclusion": "group is waiting for members",
                    "direct_cause": "member count is below target",
                    "evidence_refs": [],
                    "recommendations": [],
                    "confidence": "LOW",
                    "missing_evidence": ["optional upstream payment record"],
                },
            }
        )

    service, _ = make_service(
        make_settings(), {ModelBackend.API: ScriptModel(ModelBackend.API, script)}
    )
    result = asyncio.run(service.diagnose(DiagnosisRequest(order_id="O-10001")))

    assert result.outcome == "DIAGNOSED"


def test_expired_group_evidence_overrides_an_incorrect_model_code() -> None:
    def wrong_code_after_collection(context: dict[str, Any]) -> AgentAction:
        if order_path_not_collected(context):
            return collect_order_path()
        return action(
            {
                "action": "finish",
                "diagnosis": {
                    "current_stage": "GROUP_BUY",
                    "diagnosis_code": "GROUP_WAITING_MEMBERS",
                    "conclusion": "拼团仍在等待成员",
                    "direct_cause": "成员数尚未达到目标",
                    "evidence_refs": [],
                    "recommendations": [],
                    "confidence": "LOW",
                    "missing_evidence": [],
                },
            }
        )

    model = ScriptModel(
        ModelBackend.API,
        wrong_code_after_collection,
    )
    settings = make_settings(ORDER_CHAIN_PREFETCH_ENABLED=True, MODEL_MAX_RETRIES=1)
    service, _ = make_service(settings, {ModelBackend.API: model}, ExpiredGroupExecutor())

    result = asyncio.run(service.diagnose(DiagnosisRequest(order_id="O-10001")))

    assert result.outcome == "DIAGNOSED"
    assert result.current_stage == "GROUP_BUY"
    assert result.diagnosis_code == "GROUP_EXPIRED"


def test_guard_rejects_completion_code_for_historical_consumer_evidence() -> None:
    guard = DiagnosisGuard(AgentToolRegistry(), make_settings())
    diagnosis = ModelDiagnosis(
        current_stage="COMPLETED",
        diagnosis_code="ORDER_COMPLETED",
        conclusion="legacy order terminal state",
        direct_cause="consumer audit predates rollout",
        confidence="LOW",
        missing_evidence=["consumer audit history is not provable"],
    )
    order_path = OrderPathStatus(
        state="partial",
        missing_evidence=["consumer audit history is not provable"],
        downstream_verification=DownstreamVerification(
            status=DownstreamVerificationStatus.HISTORICAL_UNVERIFIED,
            event_type="TEAM_SUCCESS",
        ),
    )

    with pytest.raises(GuardViolation, match="HISTORICAL_UNVERIFIED"):
        guard.validate_diagnosis(diagnosis, EvidenceLedger(), order_path)


def test_model_gateway_rejects_non_json_action() -> None:
    with pytest.raises(ModelResponseInvalid):
        OpenAICompatibleAgentModel._parse_content("先查一下数据库再说")
