import asyncio
from datetime import datetime, timezone
from typing import Any

from s_pay_agent.agent_runtime.evidence_ledger import EvidenceLedger
from s_pay_agent.agent_runtime.order_path import OrderPathCollector
from s_pay_agent.core import Environment, Settings
from s_pay_agent.schema import DiagnosisRequest, ToolObservation, ToolObservationStatus


class RecordedExecutor:
    def __init__(self, responses: dict[tuple[str, tuple[tuple[str, Any], ...]], Any]):
        self.responses = responses
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def close(self) -> None:
        return None

    async def execute(self, tool: str, arguments: dict[str, Any]) -> ToolObservation:
        self.calls.append((tool, arguments))
        value = self.responses.get((tool, tuple(sorted(arguments.items()))))
        status = ToolObservationStatus.SUCCESS
        error_message = None
        if value == "UNAVAILABLE":
            status = ToolObservationStatus.UNAVAILABLE
            value = None
            error_message = "dependency unavailable"
        elif value is None:
            status = ToolObservationStatus.NOT_FOUND
        return ToolObservation(
            observation_id=f"obs-path{len(self.calls):03d}",
            tool=tool,
            arguments=arguments,
            status=status,
            data=value,
            error_message=error_message,
            observed_at=datetime.now(timezone.utc),
            elapsed_ms=1,
        )


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "_env_file": None,
        "ENVIRONMENT": Environment.TEST,
        "GROUP_BUY_HEALTH_URL": None,
        "MALL_HEALTH_URL": None,
        "LLM_ENABLED": False,
        "ORDER_CHAIN_PREFETCH_ENABLED": True,
    }
    values.update(overrides)
    return Settings(**values)


def test_order_id_collects_the_complete_real_tool_path() -> None:
    order_id = "O-10001"
    team_id = "T-10001"
    item = {"order_id": "GB-10001", "out_trade_no": order_id, "team_id": team_id}
    executor = RecordedExecutor(
        {
            ("query_pay_order", (("order_id", order_id),)): {"order_id": order_id, "market_type": 1},
            ("query_group_buy_order_items", (("limit", 10), ("out_trade_no", order_id))): [item],
            ("query_group_buy_order", (("team_id", team_id),)): {"team_id": team_id},
            ("query_group_buy_order_items", (("limit", 500), ("team_id", team_id))): [item],
            ("query_notify_tasks", (("team_id", team_id),)): [],
        }
    )
    ledger = EvidenceLedger()

    result = asyncio.run(
        OrderPathCollector(executor, make_settings()).collect(
            DiagnosisRequest(order_id=order_id), ledger
        )
    )

    assert result.state == "complete"
    assert [step.tool for step in result.steps] == [
        "query_pay_order",
        "query_group_buy_order_items",
        "query_group_buy_order",
        "query_group_buy_order_items",
        "query_notify_tasks",
    ]
    assert len(ledger.observations) == 5


def test_order_id_falls_back_to_internal_group_buy_order_id() -> None:
    order_id = "GB-10002"
    team_id = "T-10002"
    item = {"order_id": order_id, "out_trade_no": "O-10002", "team_id": team_id}
    executor = RecordedExecutor(
        {
            ("query_pay_order", (("order_id", order_id),)): None,
            ("query_group_buy_order_items", (("limit", 10), ("out_trade_no", order_id))): [],
            ("query_group_buy_order_items", (("internal_order_id", order_id), ("limit", 10))): [item],
            ("query_pay_order", (("order_id", "O-10002"),)): {
                "order_id": "O-10002",
                "market_type": 1,
            },
            ("query_group_buy_order", (("team_id", team_id),)): {"team_id": team_id},
            ("query_group_buy_order_items", (("limit", 500), ("team_id", team_id))): [item],
            ("query_notify_tasks", (("team_id", team_id),)): [],
        }
    )

    result = asyncio.run(
        OrderPathCollector(executor, make_settings()).collect(
            DiagnosisRequest(order_id=order_id), EvidenceLedger()
        )
    )

    assert result.state == "complete"
    assert executor.calls[2] == (
        "query_group_buy_order_items",
        {"internal_order_id": order_id, "limit": 10},
    )
    assert executor.calls[3] == ("query_pay_order", {"order_id": "O-10002"})


def test_internal_order_id_and_resolved_payment_order_are_one_business_identity() -> None:
    internal_order_id = "GB-10003"
    out_trade_no = "O-10003"
    ledger = EvidenceLedger()
    ledger.add(
        ToolObservation(
            observation_id="obs-internal-10003",
            tool="query_group_buy_order_items",
            arguments={"internal_order_id": internal_order_id, "limit": 10},
            status=ToolObservationStatus.SUCCESS,
            data=[
                {
                    "order_id": internal_order_id,
                    "out_trade_no": out_trade_no,
                    "team_id": "T-10003",
                    "user_id": "U-10003",
                }
            ],
            observed_at=datetime.now(timezone.utc),
            elapsed_ms=1,
        )
    )
    ledger.add(
        ToolObservation(
            observation_id="obs-payment-10003",
            tool="query_pay_order",
            arguments={"order_id": out_trade_no},
            status=ToolObservationStatus.SUCCESS,
            data={"order_id": out_trade_no, "user_id": "U-10003"},
            observed_at=datetime.now(timezone.utc),
            elapsed_ms=1,
        )
    )

    identity, conflict = ledger.resolve_identity(DiagnosisRequest(order_id=internal_order_id))

    assert conflict is None
    assert identity.order_id == out_trade_no
    assert identity.internal_order_id == internal_order_id
    assert identity.out_trade_no == out_trade_no


def test_unrelated_payment_order_still_returns_an_identity_conflict() -> None:
    ledger = EvidenceLedger()
    ledger.add(
        ToolObservation(
            observation_id="obs-payment-10004",
            tool="query_pay_order",
            arguments={"order_id": "O-10004"},
            status=ToolObservationStatus.SUCCESS,
            data={"order_id": "O-DIFFERENT", "user_id": "U-10004"},
            observed_at=datetime.now(timezone.utc),
            elapsed_ms=1,
        )
    )

    _, conflict = ledger.resolve_identity(DiagnosisRequest(order_id="O-10004"))

    assert conflict == "order_id 同时指向 O-10004 和 O-DIFFERENT"


def test_order_path_returns_partial_when_a_required_source_is_unavailable() -> None:
    order_id = "O-10002"
    executor = RecordedExecutor(
        {
            ("query_pay_order", (("order_id", order_id),)): "UNAVAILABLE",
            ("query_group_buy_order_items", (("limit", 10), ("out_trade_no", order_id))): [],
            ("query_group_buy_order_items", (("internal_order_id", order_id), ("limit", 10))): [],
        }
    )

    result = asyncio.run(
        OrderPathCollector(executor, make_settings()).collect(
            DiagnosisRequest(order_id=order_id), EvidenceLedger()
        )
    )

    assert result.state == "partial"
    assert result.missing_evidence == ["query_pay_order: dependency unavailable"]


def test_no_sent_notification_does_not_require_downstream_consumer_evidence() -> None:
    order_id = "O-10005"
    team_id = "T-10005"
    item = {"order_id": "GB-10005", "out_trade_no": order_id, "team_id": team_id}
    executor = RecordedExecutor(
        {
            ("query_pay_order", (("order_id", order_id),)): {
                "order_id": order_id,
                "market_type": 1,
                "status": "CLOSE",
            },
            ("query_group_buy_order_items", (("limit", 10), ("out_trade_no", order_id))): [item],
            ("query_group_buy_order", (("team_id", team_id),)): {"team_id": team_id, "status": 0},
            ("query_group_buy_order_items", (("limit", 500), ("team_id", team_id))): [item],
            ("query_notify_tasks", (("team_id", team_id),)): [],
        }
    )

    result = asyncio.run(
        OrderPathCollector(executor, make_settings()).collect(
            DiagnosisRequest(order_id=order_id), EvidenceLedger()
        )
    )

    assert result.state == "complete"
    assert result.downstream_verification is not None
    assert result.downstream_verification.status == "NOT_APPLICABLE"


def test_sent_notification_is_confirmed_by_consume_audit_and_terminal_order() -> None:
    order_id = "O-20001"
    team_id = "T-20001"
    task_uuid = "T-20001_trade_settlement_O-20001"
    item = {"order_id": "GB-20001", "out_trade_no": order_id, "team_id": team_id}
    executor = RecordedExecutor(
        {
            ("query_pay_order", (("order_id", order_id),)): {
                "order_id": order_id,
                "market_type": 1,
                "status": "DEAL_DONE",
            },
            ("query_group_buy_order_items", (("limit", 10), ("out_trade_no", order_id))): [item],
            ("query_group_buy_order", (("team_id", team_id),)): {"team_id": team_id},
            ("query_group_buy_order_items", (("limit", 500), ("team_id", team_id))): [item],
            ("query_notify_tasks", (("team_id", team_id),)): [
                {
                    "uuid": task_uuid,
                    "notify_category": "trade_settlement",
                    "notify_status": 1,
                    "parameter_json": '{"outTradeNoList":["O-20001"]}',
                    "create_time": "2026-07-13T00:00:00+00:00",
                }
            ],
            (
                "query_queue_health",
                (("queue_name", "s_pay_mall_queue_2_topic_team_refund"),),
            ): {"state": "running"},
            (
                "query_queue_health",
                (("queue_name", "s_pay_mall_queue_2_topic_team_success"),),
            ): {"state": "running"},
            ("query_service_health", (("service_name", "group-buy-market"),)): {
                "healthy": True
            },
            ("query_service_health", (("service_name", "s-pay-mall"),)): {"healthy": True},
            (
                "query_consume_audit",
                (
                    ("event_type", "TEAM_SUCCESS"),
                    ("out_trade_no", order_id),
                    ("source_notify_task_uuid", task_uuid),
                ),
            ): {
                "source_notify_task_uuid": task_uuid,
                "event_type": "TEAM_SUCCESS",
                "out_trade_no": order_id,
                "status": "SUCCEEDED",
            },
        }
    )

    result = asyncio.run(
        OrderPathCollector(
            executor,
            make_settings(
                CONSUME_AUDIT_ENFORCEMENT_STARTED_AT=datetime(2026, 7, 12, tzinfo=timezone.utc),
                RABBITMQ_MANAGEMENT_URL="http://rabbitmq.test:15672",
                RABBITMQ_MANAGEMENT_USER="readonly",
                RABBITMQ_MANAGEMENT_PASSWORD="readonly",
                GROUP_BUY_HEALTH_URL="http://group-buy.test/actuator/health",
                MALL_HEALTH_URL="http://mall.test/actuator/health",
            ),
        ).collect(
            DiagnosisRequest(order_id=order_id), EvidenceLedger()
        )
    )

    assert result.state == "complete"
    assert result.downstream_verification is not None
    assert result.downstream_verification.status == "CONFIRMED"


def test_sent_notification_without_audit_is_historical_unverified() -> None:
    order_id = "O-20002"
    team_id = "T-20002"
    task_uuid = "T-20002_trade_settlement_O-20002"
    item = {"order_id": "GB-20002", "out_trade_no": order_id, "team_id": team_id}
    executor = RecordedExecutor(
        {
            ("query_pay_order", (("order_id", order_id),)): {
                "order_id": order_id,
                "market_type": 1,
                "status": "DEAL_DONE",
            },
            ("query_group_buy_order_items", (("limit", 10), ("out_trade_no", order_id))): [item],
            ("query_group_buy_order", (("team_id", team_id),)): {"team_id": team_id},
            ("query_group_buy_order_items", (("limit", 500), ("team_id", team_id))): [item],
            ("query_notify_tasks", (("team_id", team_id),)): [
                {
                    "uuid": task_uuid,
                    "notify_category": "trade_settlement",
                    "notify_status": 1,
                    "parameter_json": '{"outTradeNoList":["O-20002"]}',
                }
            ],
        }
    )

    result = asyncio.run(
        OrderPathCollector(executor, make_settings()).collect(
            DiagnosisRequest(order_id=order_id), EvidenceLedger()
        )
    )

    assert result.state == "partial"
    assert result.downstream_verification is not None
    assert result.downstream_verification.status == "HISTORICAL_UNVERIFIED"
    assert "query_consume_audit" not in [tool for tool, _ in executor.calls]


def test_post_enforcement_audit_unavailable_is_downstream_evidence_not_core_failure() -> None:
    order_id = "O-20005"
    team_id = "T-20005"
    task_uuid = "T-20005_trade_settlement_O-20005"
    item = {"order_id": "GB-20005", "out_trade_no": order_id, "team_id": team_id}
    executor = RecordedExecutor(
        {
            ("query_pay_order", (("order_id", order_id),)): {
                "order_id": order_id,
                "market_type": 1,
                "status": "DEAL_DONE",
            },
            ("query_group_buy_order_items", (("limit", 10), ("out_trade_no", order_id))): [item],
            ("query_group_buy_order", (("team_id", team_id),)): {"team_id": team_id},
            ("query_group_buy_order_items", (("limit", 500), ("team_id", team_id))): [item],
            ("query_notify_tasks", (("team_id", team_id),)): [
                {
                    "uuid": task_uuid,
                    "notify_category": "trade_settlement",
                    "notify_status": 1,
                    "parameter_json": '{"outTradeNoList":["O-20005"]}',
                    "create_time": "2026-07-13T00:00:00+00:00",
                }
            ],
            (
                "query_consume_audit",
                (
                    ("event_type", "TEAM_SUCCESS"),
                    ("out_trade_no", order_id),
                    ("source_notify_task_uuid", task_uuid),
                ),
            ): "UNAVAILABLE",
        }
    )

    result = asyncio.run(
        OrderPathCollector(
            executor,
            make_settings(
                CONSUME_AUDIT_ENFORCEMENT_STARTED_AT=datetime(2026, 7, 12, tzinfo=timezone.utc)
            ),
        ).collect(DiagnosisRequest(order_id=order_id), EvidenceLedger())
    )

    audit_step = next(step for step in result.steps if step.tool == "query_consume_audit")
    assert result.state == "partial"
    assert audit_step.required is False
    assert result.downstream_verification is not None
    assert result.downstream_verification.status == "UNAVAILABLE"


def test_pre_enforcement_order_never_becomes_confirmed_from_late_audit() -> None:
    order_id = "O-20003"
    team_id = "T-20003"
    task_uuid = "T-20003_trade_settlement_O-20003"
    item = {"order_id": "GB-20003", "out_trade_no": order_id, "team_id": team_id}
    executor = RecordedExecutor(
        {
            ("query_pay_order", (("order_id", order_id),)): {
                "order_id": order_id,
                "market_type": 1,
                "status": "DEAL_DONE",
            },
            ("query_group_buy_order_items", (("limit", 10), ("out_trade_no", order_id))): [
                item
            ],
            ("query_group_buy_order", (("team_id", team_id),)): {"team_id": team_id},
            ("query_group_buy_order_items", (("limit", 500), ("team_id", team_id))): [item],
            ("query_notify_tasks", (("team_id", team_id),)): [
                {
                    "uuid": task_uuid,
                    "notify_category": "trade_settlement",
                    "notify_status": 1,
                    "parameter_json": '{"outTradeNoList":["O-20003"]}',
                    "create_time": "2026-07-11T00:00:00+00:00",
                }
            ],
            (
                "query_consume_audit",
                (
                    ("event_type", "TEAM_SUCCESS"),
                    ("out_trade_no", order_id),
                    ("source_notify_task_uuid", task_uuid),
                ),
            ): {
                "source_notify_task_uuid": task_uuid,
                "event_type": "TEAM_SUCCESS",
                "out_trade_no": order_id,
                "status": "SUCCEEDED",
            },
        }
    )

    result = asyncio.run(
        OrderPathCollector(
            executor,
            make_settings(
                CONSUME_AUDIT_ENFORCEMENT_STARTED_AT=datetime(2026, 7, 12, tzinfo=timezone.utc)
            ),
        ).collect(DiagnosisRequest(order_id=order_id), EvidenceLedger())
    )

    assert result.state == "partial"
    assert result.downstream_verification is not None
    assert result.downstream_verification.status == "HISTORICAL_UNVERIFIED"


def test_sent_notification_requires_mq_and_java_health_evidence() -> None:
    order_id = "O-20004"
    team_id = "T-20004"
    task_uuid = "T-20004_trade_settlement_O-20004"
    item = {"order_id": "GB-20004", "out_trade_no": order_id, "team_id": team_id}
    executor = RecordedExecutor(
        {
            ("query_pay_order", (("order_id", order_id),)): {
                "order_id": order_id,
                "market_type": 1,
                "status": "DEAL_DONE",
            },
            ("query_group_buy_order_items", (("limit", 10), ("out_trade_no", order_id))): [
                item
            ],
            ("query_group_buy_order", (("team_id", team_id),)): {"team_id": team_id},
            ("query_group_buy_order_items", (("limit", 500), ("team_id", team_id))): [item],
            ("query_notify_tasks", (("team_id", team_id),)): [
                {
                    "uuid": task_uuid,
                    "notify_category": "trade_settlement",
                    "notify_status": 1,
                    "parameter_json": '{"outTradeNoList":["O-20004"]}',
                    "create_time": "2026-07-13T00:00:00+00:00",
                }
            ],
            (
                "query_consume_audit",
                (
                    ("event_type", "TEAM_SUCCESS"),
                    ("out_trade_no", order_id),
                    ("source_notify_task_uuid", task_uuid),
                ),
            ): {
                "source_notify_task_uuid": task_uuid,
                "event_type": "TEAM_SUCCESS",
                "out_trade_no": order_id,
                "status": "SUCCEEDED",
            },
        }
    )

    result = asyncio.run(
        OrderPathCollector(
            executor,
            make_settings(
                CONSUME_AUDIT_ENFORCEMENT_STARTED_AT=datetime(2026, 7, 12, tzinfo=timezone.utc)
            ),
        ).collect(DiagnosisRequest(order_id=order_id), EvidenceLedger())
    )

    assert result.state == "partial"
    assert result.downstream_verification is not None
    assert result.downstream_verification.status == "UNAVAILABLE"
