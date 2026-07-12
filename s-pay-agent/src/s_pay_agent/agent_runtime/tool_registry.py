from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from s_pay_agent.schema.schema import IDENTIFIER_PATTERN


class ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PayOrderArguments(ToolArguments):
    order_id: str = Field(pattern=IDENTIFIER_PATTERN)


class PayOrdersByUserArguments(ToolArguments):
    user_id: str = Field(pattern=IDENTIFIER_PATTERN)
    limit: int = Field(default=10, ge=1, le=100)


class GroupBuyOrderItemsArguments(ToolArguments):
    out_trade_no: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    internal_order_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    team_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    limit: int = Field(default=500, ge=1, le=500)

    @model_validator(mode="after")
    def exactly_one_selector(self) -> "GroupBuyOrderItemsArguments":
        if sum(
            value is not None
            for value in (self.out_trade_no, self.internal_order_id, self.team_id)
        ) != 1:
            raise ValueError("exactly one order selector is required")
        return self


class TeamArguments(ToolArguments):
    team_id: str = Field(pattern=IDENTIFIER_PATTERN)


class ConsumeAuditArguments(ToolArguments):
    source_notify_task_uuid: str = Field(pattern=IDENTIFIER_PATTERN)
    event_type: Literal["TEAM_SUCCESS", "TEAM_REFUND"]
    out_trade_no: str = Field(pattern=IDENTIFIER_PATTERN)


class QueueHealthArguments(ToolArguments):
    queue_name: str = Field(min_length=1, max_length=255)


class ServiceHealthArguments(ToolArguments):
    service_name: str = Field(min_length=1, max_length=100)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    path: str
    description: str
    arguments_model: type[ToolArguments]

    def prompt_schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.arguments_model.model_json_schema(),
        }


class UnknownToolError(ValueError):
    pass


class InvalidToolArguments(ValueError):
    pass


class AgentToolRegistry:
    def __init__(self) -> None:
        specs = [
            ToolSpec(
                "query_pay_order",
                "/internal/tools/query-pay-order",
                "按商城 order_id 查询一笔 pay_order。",
                PayOrderArguments,
            ),
            ToolSpec(
                "query_pay_orders_by_user",
                "/internal/tools/query-pay-orders-by-user",
                "按 user_id 查询最近的商城订单；只有 userId 时先用这个工具。",
                PayOrdersByUserArguments,
            ),
            ToolSpec(
                "query_group_buy_order_items",
                "/internal/tools/query-group-buy-order-items",
                "按 out_trade_no、拼团内部订单号或 team_id 查询拼团子单，三种条件只能传一个。",
                GroupBuyOrderItemsArguments,
            ),
            ToolSpec(
                "query_group_buy_order",
                "/internal/tools/query-group-buy-order",
                "按 team_id 查询拼团主单和人数状态。",
                TeamArguments,
            ),
            ToolSpec(
                "query_notify_tasks",
                "/internal/tools/query-notify-tasks",
                "按 team_id 查询成团或退款通知任务。",
                TeamArguments,
            ),
            ToolSpec(
                "query_consume_audit",
                "/internal/tools/query-consume-audit",
                "Query one mall downstream-consumption audit by notification UUID, event type, and order.",
                ConsumeAuditArguments,
            ),
            ToolSpec(
                "query_queue_health",
                "/internal/tools/query-queue-health",
                "查询白名单 RabbitMQ 队列当前的消费者和积压状态。",
                QueueHealthArguments,
            ),
            ToolSpec(
                "query_service_health",
                "/internal/tools/query-service-health",
                "查询白名单 Java 服务当前健康状态。",
                ServiceHealthArguments,
            ),
        ]
        self._specs = {spec.name: spec for spec in specs}
        self._paths = {spec.path: spec for spec in specs}

    def get(self, name: str) -> ToolSpec:
        try:
            return self._specs[name]
        except KeyError as exc:
            raise UnknownToolError(f"tool is not allowlisted: {name}") from exc

    def get_by_path(self, path: str) -> ToolSpec:
        try:
            return self._paths[path]
        except KeyError as exc:
            raise UnknownToolError(f"tool path is not allowlisted: {path}") from exc

    def validate(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        spec = self.get(name)
        try:
            value = spec.arguments_model.model_validate(arguments)
        except ValidationError as exc:
            raise InvalidToolArguments(str(exc)) from exc
        return value.model_dump(exclude_none=True)

    def prompt_schemas(self) -> list[dict[str, Any]]:
        return [spec.prompt_schema() for spec in self._specs.values()]

    @property
    def specs(self) -> tuple[ToolSpec, ...]:
        return tuple(self._specs.values())
