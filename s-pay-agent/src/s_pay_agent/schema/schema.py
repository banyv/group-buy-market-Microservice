import re
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator


IDENTIFIER_PATTERN = r"^[A-Za-z0-9_:-]{1,128}$"
MESSAGE_ORDER_ID_PATTERN = re.compile(
    r"(?:order_?id|orderId|\u8ba2\u5355)\s*[:#\uff1a]?\s*([A-Za-z0-9_:-]{6,128})",
    re.IGNORECASE,
)


class AgentInfo(BaseModel):
    key: str = Field(description="Agent key.", examples=["order_ops_agent"])
    description: str = Field(description="Agent description.")


class ServiceMetadata(BaseModel):
    service_name: str
    agents: list[AgentInfo]
    default_agent: str


class UserInput(BaseModel):
    message: str = Field(min_length=1, max_length=2000, description="User input to the agent.")
    thread_id: str | None = Field(default=None, max_length=128)
    user_id: str | None = Field(
        default=None,
        pattern=IDENTIFIER_PATTERN,
        description="Optional business user id used to narrow the diagnosis.",
    )


class ChatMessage(BaseModel):
    type: Literal["human", "ai", "tool", "custom"]
    content: str


class DiagnosisRequest(BaseModel):
    message: str | None = Field(default=None, min_length=1, max_length=2000)
    order_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    out_trade_no: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    team_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    user_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)

    @model_validator(mode="after")
    def require_question_or_identifier(self) -> Self:
        # An explicitly labelled order in a question feeds the fixed evidence path.
        if self.order_id is None and self.message:
            match = MESSAGE_ORDER_ID_PATTERN.search(self.message)
            if match:
                self.order_id = match.group(1)
        if not any(
            (self.message, self.order_id, self.out_trade_no, self.team_id, self.user_id)
        ):
            raise ValueError("message or at least one business identifier is required")
        return self


class DiagnosisOutcome(StrEnum):
    DIAGNOSED = "DIAGNOSED"
    PARTIAL = "PARTIAL"
    NEEDS_SELECTION = "NEEDS_SELECTION"
    NEEDS_INPUT = "NEEDS_INPUT"
    NOT_FOUND = "NOT_FOUND"


class CurrentStage(StrEnum):
    IDENTITY = "IDENTITY"
    PAYMENT = "PAYMENT"
    GROUP_BUY = "GROUP_BUY"
    NOTIFICATION = "NOTIFICATION"
    REFUND = "REFUND"
    COMPLETED = "COMPLETED"
    UNKNOWN = "UNKNOWN"


class Confidence(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class ResolvedIdentity(BaseModel):
    order_id: str | None = None
    out_trade_no: str | None = None
    internal_order_id: str | None = None
    team_id: str | None = None
    user_id: str | None = None


class Evidence(BaseModel):
    source: str
    record: str
    field: str
    value: Any
    meaning: str
    observed_at: datetime


class RecommendedAction(BaseModel):
    priority: Literal["HIGH", "MEDIUM", "LOW"]
    action: str
    reason: str
    manual_required: bool = True


class ToolObservationStatus(StrEnum):
    SUCCESS = "success"
    NOT_FOUND = "not_found"
    UNAVAILABLE = "unavailable"
    INVALID = "invalid"


class ConsumerAuditStatus(StrEnum):
    PROCESSING = "PROCESSING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class DownstreamVerificationStatus(StrEnum):
    CONFIRMED = "CONFIRMED"
    PENDING = "PENDING"
    FAILED = "FAILED"
    UNAVAILABLE = "UNAVAILABLE"
    HISTORICAL_UNVERIFIED = "HISTORICAL_UNVERIFIED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class OrderPathStep(BaseModel):
    tool: str
    status: ToolObservationStatus
    required: bool = True
    detail: str | None = None


class OrderPathStatus(BaseModel):
    state: Literal["not_requested", "complete", "partial", "not_found", "conflict"]
    requested_order_id: str | None = None
    steps: list[OrderPathStep] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    downstream_verification: "DownstreamVerification | None" = None


class ExecutionSummary(BaseModel):
    """Auditable, non-sensitive summary of the controlled Agent execution."""

    model_backend: str | None = None
    first_plan_action: Literal["collect_order_path", "call_tool", "finish"] | None = None
    first_plan_reason: str | None = None
    order_path_state: str | None = None


class ConsumerAuditRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    source_notify_task_uuid: str
    event_type: str
    team_id: str | None = None
    out_trade_no: str
    status: ConsumerAuditStatus
    attempt_count: int = 0
    last_error: str | None = None
    processed_at: datetime | None = None
    create_time: datetime | None = None
    update_time: datetime | None = None


class DownstreamVerification(BaseModel):
    status: DownstreamVerificationStatus
    event_type: str | None = None
    source_notify_task_uuid: str | None = None
    out_trade_no: str | None = None
    detail: str | None = None
    evidence_refs: list[str] = Field(default_factory=list)


class ShadowComparison(BaseModel):
    reference_mode: Literal["legacy"] = "legacy"
    reference_diagnosis_code: str
    reference_current_stage: CurrentStage
    matches_model: bool
    mismatch_reason: str | None = None


class CandidateOrder(BaseModel):
    order_id: str
    status: str
    product_name: str | None = None
    pay_amount: Decimal | None = None
    order_time: datetime | None = None


class DiagnosisResult(BaseModel):
    request_id: str
    diagnosed_at: datetime
    outcome: DiagnosisOutcome
    resolved_identity: ResolvedIdentity = Field(default_factory=ResolvedIdentity)
    current_stage: CurrentStage
    diagnosis_code: str
    conclusion: str
    direct_cause: str
    evidence: list[Evidence] = Field(default_factory=list)
    recommendations: list[RecommendedAction] = Field(default_factory=list)
    confidence: Confidence
    missing_evidence: list[str] = Field(default_factory=list)
    candidate_orders: list[CandidateOrder] = Field(default_factory=list)
    order_path: OrderPathStatus | None = None
    downstream_verification: DownstreamVerification | None = None
    shadow_comparison: ShadowComparison | None = None
    execution_summary: ExecutionSummary | None = None
    rendered_message: str = ""


class PayOrderRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    user_id: str
    product_id: str | None = None
    product_name: str | None = None
    order_id: str
    order_time: datetime | None = None
    total_amount: Decimal | None = None
    status: str
    pay_time: datetime | None = None
    market_type: int | None = None
    market_deduction_amount: Decimal | None = None
    pay_amount: Decimal | None = None
    create_time: datetime | None = None
    update_time: datetime | None = None


class GroupBuyOrderItemRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    user_id: str
    team_id: str
    order_id: str
    activity_id: int | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    goods_id: str | None = None
    status: int
    out_trade_no: str
    out_trade_time: datetime | None = None
    create_time: datetime | None = None
    update_time: datetime | None = None


class GroupBuyOrderRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    team_id: str
    activity_id: int | None = None
    target_count: int
    complete_count: int
    lock_count: int
    status: int
    valid_start_time: datetime | None = None
    valid_end_time: datetime | None = None
    notify_type: str | None = None
    notify_url: str | None = None
    create_time: datetime | None = None
    update_time: datetime | None = None


class NotifyTaskRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    activity_id: int | None = None
    team_id: str
    notify_category: str
    notify_type: str
    notify_mq: str | None = None
    notify_url: str | None = None
    notify_count: int
    notify_status: int
    parameter_json: str | None = None
    uuid: str | None = None
    create_time: datetime | None = None
    update_time: datetime | None = None

    def parameters(self) -> dict[str, Any]:
        if not self.parameter_json:
            return {}
        import json

        try:
            value = json.loads(self.parameter_json)
        except (TypeError, ValueError):
            return {}
        return value if isinstance(value, dict) else {}


class QueueHealth(BaseModel):
    queue_name: str
    reachable: bool
    state: str | None = None
    consumers: int | None = None
    messages_ready: int | None = None
    messages_unacknowledged: int | None = None
    detail: str | None = None


class ServiceHealth(BaseModel):
    service_name: str
    reachable: bool
    healthy: bool
    status_code: int | None = None
    detail: str | None = None


class DependencyStatus(BaseModel):
    name: str
    status: Literal["up", "down", "not_configured"]
    detail: str | None = None


class ReadinessResponse(BaseModel):
    status: Literal["ready", "degraded"]
    dependencies: list[DependencyStatus]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ToolCallAction(StrictModel):
    action: Literal["call_tool"]
    tool: str = Field(pattern=r"^[a-z][a-z0-9_]{2,63}$")
    arguments: dict[str, Any]
    reason: str = Field(min_length=1, max_length=300)


class CollectOrderPathAction(StrictModel):
    """The only model action allowed to trigger the fixed order evidence workflow."""

    action: Literal["collect_order_path"]
    order_id: str = Field(pattern=IDENTIFIER_PATTERN)
    reason: str = Field(min_length=1, max_length=300)


class ModelDiagnosis(StrictModel):
    current_stage: CurrentStage
    diagnosis_code: str = Field(pattern=r"^[A-Z][A-Z0-9_]{2,63}$")
    conclusion: str = Field(min_length=1, max_length=500)
    direct_cause: str = Field(min_length=1, max_length=1000)
    evidence_refs: list[str] = Field(default_factory=list, max_length=30)
    recommendations: list[RecommendedAction] = Field(default_factory=list, max_length=20)
    confidence: Confidence
    missing_evidence: list[str] = Field(default_factory=list, max_length=30)


class FinishAction(StrictModel):
    action: Literal["finish"]
    diagnosis: ModelDiagnosis


AgentAction = Annotated[
    ToolCallAction | CollectOrderPathAction | FinishAction,
    Field(discriminator="action"),
]
AGENT_ACTION_ADAPTER: TypeAdapter[AgentAction] = TypeAdapter(AgentAction)


class ToolObservation(StrictModel):
    observation_id: str = Field(pattern=r"^obs-[A-Za-z0-9-]{6,64}$")
    tool: str
    arguments: dict[str, Any]
    status: ToolObservationStatus
    data: Any = None
    error_type: str | None = None
    error_message: str | None = None
    observed_at: datetime
    elapsed_ms: int = Field(ge=0)


class AgentRunTrace(StrictModel):
    request_id: str
    model_backend: str | None = None
    tool_calls: int = Field(default=0, ge=0)
    observations: list[ToolObservation] = Field(default_factory=list)
    validation_feedback: list[str] = Field(default_factory=list)


class IdentifierCandidates(BaseModel):
    order_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    out_trade_no: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    team_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    user_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    untyped: list[str] = Field(default_factory=list)
