import asyncio
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from s_pay_agent.core import Environment, Settings
from s_pay_agent.diagnosis import DiagnosisService
from s_pay_agent.schema import (
    DependencyStatus,
    DiagnosisRequest,
    GroupBuyOrderItemRecord,
    GroupBuyOrderRecord,
    NotifyTaskRecord,
    PayOrderRecord,
    QueueHealth,
    ReadinessResponse,
    ServiceHealth,
)
from s_pay_agent.tools import LiveDiagnosticTools, ToolUnavailable
from s_pay_agent.tools.read_only_tools import ReadOnlyMySQLPool


NOW = datetime.now(timezone.utc)


def make_settings() -> Settings:
    return Settings(
        _env_file=None,
        ENVIRONMENT=Environment.TEST,
        GROUP_BUY_HEALTH_URL=None,
        MALL_HEALTH_URL=None,
        LLM_ENABLED=False,
    )


def pay_order(
    status: str,
    *,
    order_id: str = "O-10001",
    user_id: str = "U-1",
    market_type: int = 1,
    age_seconds: int = 60,
) -> PayOrderRecord:
    timestamp = NOW - timedelta(seconds=age_seconds)
    return PayOrderRecord(
        id=1,
        user_id=user_id,
        product_name="测试商品",
        order_id=order_id,
        status=status,
        market_type=market_type,
        order_time=timestamp,
        pay_time=timestamp if status not in ("CREATE", "PAY_WAIT") else None,
        create_time=timestamp,
        update_time=timestamp,
    )


def group_item(
    status: int,
    *,
    out_trade_no: str = "O-10001",
    order_id: str = "GB-10001",
    team_id: str = "T-1",
    user_id: str = "U-1",
) -> GroupBuyOrderItemRecord:
    return GroupBuyOrderItemRecord(
        id=1,
        user_id=user_id,
        team_id=team_id,
        order_id=order_id,
        out_trade_no=out_trade_no,
        status=status,
        create_time=NOW - timedelta(minutes=10),
        update_time=NOW - timedelta(minutes=1),
    )


def group_order(
    status: int,
    *,
    team_id: str = "T-1",
    target: int = 1,
    lock: int = 1,
    complete: int = 1,
    expired: bool = False,
) -> GroupBuyOrderRecord:
    return GroupBuyOrderRecord(
        id=1,
        team_id=team_id,
        target_count=target,
        lock_count=lock,
        complete_count=complete,
        status=status,
        valid_start_time=NOW - timedelta(hours=1),
        valid_end_time=NOW - timedelta(minutes=1)
        if expired
        else NOW + timedelta(hours=1),
        update_time=NOW - timedelta(minutes=1),
    )


def notify_task(
    status: int,
    *,
    category: str = "trade_settlement",
    count: int = 1,
    team_id: str = "T-1",
    age_seconds: int = 60,
) -> NotifyTaskRecord:
    timestamp = NOW - timedelta(seconds=age_seconds)
    parameters = (
        {"outTradeNo": "O-10001", "orderId": "GB-10001"}
        if "refund" in category
        else {"teamId": team_id, "outTradeNoList": ["O-10001"]}
    )
    return NotifyTaskRecord(
        id=1,
        team_id=team_id,
        notify_category=category,
        notify_type="MQ",
        notify_mq="topic.team_refund" if "refund" in category else "topic.team_success",
        notify_count=count,
        notify_status=status,
        parameter_json=json.dumps(parameters),
        create_time=timestamp,
        update_time=timestamp,
    )


@dataclass
class FakeTools:
    pay_orders: dict[str, PayOrderRecord] = field(default_factory=dict)
    items: list[GroupBuyOrderItemRecord] = field(default_factory=list)
    teams: dict[str, GroupBuyOrderRecord] = field(default_factory=dict)
    tasks: dict[str, list[NotifyTaskRecord]] = field(default_factory=dict)
    unavailable: set[str] = field(default_factory=set)

    def _check(self, source: str) -> None:
        if source in self.unavailable:
            raise ToolUnavailable(source, "test dependency unavailable")

    async def query_pay_order(self, order_id: str) -> PayOrderRecord | None:
        self._check("mall_mysql")
        return self.pay_orders.get(order_id)

    async def query_pay_orders_by_user(
        self, user_id: str, limit: int = 10
    ) -> list[PayOrderRecord]:
        self._check("mall_mysql")
        return [order for order in self.pay_orders.values() if order.user_id == user_id][:limit]

    async def query_group_buy_order_items(
        self,
        *,
        out_trade_no: str | None = None,
        internal_order_id: str | None = None,
        team_id: str | None = None,
        limit: int = 500,
    ) -> list[GroupBuyOrderItemRecord]:
        self._check("market_mysql")
        values = self.items
        if out_trade_no is not None:
            values = [item for item in values if item.out_trade_no == out_trade_no]
        elif internal_order_id is not None:
            values = [item for item in values if item.order_id == internal_order_id]
        elif team_id is not None:
            values = [item for item in values if item.team_id == team_id]
        return values[:limit]

    async def query_group_buy_order(self, team_id: str) -> GroupBuyOrderRecord | None:
        self._check("market_mysql")
        return self.teams.get(team_id)

    async def query_notify_tasks(self, team_id: str) -> list[NotifyTaskRecord]:
        self._check("market_mysql")
        return self.tasks.get(team_id, [])

    async def query_queue_health(self, queue_name: str) -> QueueHealth:
        self._check("rabbitmq")
        return QueueHealth(
            queue_name=queue_name,
            reachable=True,
            state="running",
            consumers=1,
            messages_ready=0,
            messages_unacknowledged=0,
        )

    async def query_service_health(self, service_name: str) -> ServiceHealth:
        self._check("service_health")
        return ServiceHealth(
            service_name=service_name,
            reachable=True,
            healthy=True,
            status_code=200,
            detail="UP",
        )

    async def readiness(self) -> ReadinessResponse:
        return ReadinessResponse(
            status="ready",
            dependencies=[DependencyStatus(name="fake", status="up")],
        )


def diagnose(tools: FakeTools, request: DiagnosisRequest):
    service = DiagnosisService(tools, make_settings())
    return asyncio.run(service.diagnose(request))


def complete_tools(
    *,
    pay_status: str = "PAY_SUCCESS",
    item_status: int = 1,
    team_status: int = 0,
    target: int = 2,
    lock: int = 1,
    complete: int = 1,
    tasks: list[NotifyTaskRecord] | None = None,
) -> FakeTools:
    return FakeTools(
        pay_orders={"O-10001": pay_order(pay_status)},
        items=[group_item(item_status)],
        teams={
            "T-1": group_order(
                team_status, target=target, lock=lock, complete=complete
            )
        },
        tasks={"T-1": tasks or []},
    )


def test_pay_wait_timeout_is_diagnosed() -> None:
    tools = FakeTools(
        pay_orders={
            "O-10001": pay_order("PAY_WAIT", age_seconds=31 * 60),
        }
    )

    result = diagnose(tools, DiagnosisRequest(order_id="O-10001"))

    assert result.diagnosis_code == "PAYMENT_CALLBACK_STUCK"
    assert result.current_stage == "PAYMENT"


def test_pay_success_but_group_item_not_settled_is_diagnosed() -> None:
    tools = complete_tools(
        item_status=0,
        team_status=0,
        target=2,
        lock=1,
        complete=0,
    )
    tools.pay_orders["O-10001"] = pay_order("PAY_SUCCESS", age_seconds=180)

    result = diagnose(tools, DiagnosisRequest(order_id="O-10001"))

    assert result.diagnosis_code == "MARKET_SETTLEMENT_STUCK"


def test_group_waiting_for_members_is_not_reported_as_failure() -> None:
    result = diagnose(
        complete_tools(),
        DiagnosisRequest(out_trade_no="O-10001"),
    )

    assert result.diagnosis_code == "GROUP_WAITING_MEMBERS"


def test_expired_group_has_priority_over_closed_mall_order() -> None:
    tools = complete_tools(
        pay_status="CLOSE",
        item_status=0,
        team_status=0,
        target=1,
        lock=1,
        complete=0,
    )
    tools.teams["T-1"] = group_order(
        0,
        target=1,
        lock=1,
        complete=0,
        expired=True,
    )

    result = diagnose(tools, DiagnosisRequest(order_id="O-10001"))

    assert result.diagnosis_code == "GROUP_EXPIRED"
    assert result.current_stage == "GROUP_BUY"


def test_group_count_inconsistency_has_priority() -> None:
    tools = complete_tools(target=3, lock=2, complete=1)

    result = diagnose(tools, DiagnosisRequest(order_id="O-10001"))

    assert result.diagnosis_code == "GROUP_COUNT_INCONSISTENT"
    assert "有效子单数" in result.direct_cause


def test_completed_team_without_notify_task_is_diagnosed() -> None:
    tools = complete_tools(team_status=1, target=1, lock=1, complete=1)

    result = diagnose(tools, DiagnosisRequest(order_id="O-10001"))

    assert result.diagnosis_code == "NOTIFY_TASK_MISSING"


def test_notify_retry_is_deterministic() -> None:
    tools = complete_tools(
        team_status=1,
        target=1,
        lock=1,
        complete=1,
        tasks=[notify_task(2, count=3)],
    )

    first = diagnose(tools, DiagnosisRequest(order_id="O-10001"))
    second = diagnose(tools, DiagnosisRequest(order_id="O-10001"))

    assert first.diagnosis_code == second.diagnosis_code == "NOTIFY_RETRYING"
    assert [
        (item.record, item.field, item.value) for item in first.evidence
    ] == [(item.record, item.field, item.value) for item in second.evidence]
    assert "诊断结论" in first.rendered_message


def test_refund_sent_but_mall_not_closed_is_diagnosed_without_guessing_alipay_error() -> None:
    tools = complete_tools(
        pay_status="WAIT_REFUND",
        item_status=2,
        team_status=0,
        target=2,
        lock=0,
        complete=0,
        tasks=[
            notify_task(
                1,
                category="trade_paid2refund",
                age_seconds=31 * 60,
            )
        ],
    )

    result = diagnose(tools, DiagnosisRequest(order_id="O-10001"))

    assert result.diagnosis_code == "REFUND_DOWNSTREAM_STUCK"
    assert "无法继续区分" in result.direct_cause


def test_market_order_is_completed_even_if_task_history_is_absent() -> None:
    tools = complete_tools(
        pay_status="MARKET",
        team_status=1,
        target=1,
        lock=1,
        complete=1,
    )

    result = diagnose(tools, DiagnosisRequest(order_id="O-10001"))

    assert result.diagnosis_code == "ORDER_COMPLETED"


def test_user_id_returns_candidates_instead_of_selecting_one() -> None:
    tools = FakeTools(
        pay_orders={
            "O-10001": pay_order("PAY_WAIT"),
            "O-10002": pay_order("PAY_SUCCESS", order_id="O-10002"),
        }
    )

    result = diagnose(tools, DiagnosisRequest(user_id="U-1"))

    assert result.diagnosis_code == "MULTIPLE_ORDERS"
    assert result.outcome == "NEEDS_SELECTION"
    assert len(result.candidate_orders) == 2


def test_conflicting_team_and_order_are_rejected() -> None:
    tools = complete_tools()
    tools.teams["T-2"] = group_order(0, team_id="T-2", target=2, lock=0, complete=0)

    result = diagnose(
        tools,
        DiagnosisRequest(order_id="O-10001", team_id="T-2"),
    )

    assert result.diagnosis_code == "IDENTITY_CONFLICT"


def test_non_group_buy_order_does_not_enter_group_rules() -> None:
    tools = FakeTools(
        pay_orders={"O-10001": pay_order("PAY_SUCCESS", market_type=0)}
    )

    result = diagnose(tools, DiagnosisRequest(order_id="O-10001"))

    assert result.diagnosis_code == "NON_GROUP_BUY_ORDER"


def test_dependency_failure_returns_partial_result() -> None:
    tools = FakeTools(unavailable={"mall_mysql", "market_mysql"})

    result = diagnose(tools, DiagnosisRequest(order_id="O-10001"))

    assert result.diagnosis_code == "DATA_SOURCE_UNAVAILABLE"
    assert result.outcome == "PARTIAL"
    assert result.confidence == "LOW"


def test_read_only_pool_rejects_non_select_sql() -> None:
    ReadOnlyMySQLPool._assert_select("SELECT 1")
    with pytest.raises(ValueError):
        ReadOnlyMySQLPool._assert_select("UPDATE pay_order SET status='CLOSE'")


def test_queue_name_must_be_allowlisted() -> None:
    tools = LiveDiagnosticTools(make_settings())

    with pytest.raises(ToolUnavailable):
        asyncio.run(tools.query_queue_health("arbitrary_queue"))


def test_consume_audit_query_uses_uuid_event_type_and_trade_number() -> None:
    tools = LiveDiagnosticTools(make_settings())
    fetch_one = AsyncMock(
        return_value={
            "source_notify_task_uuid": "task-1",
            "event_type": "TEAM_SUCCESS",
            "out_trade_no": "O-10001",
            "status": "SUCCEEDED",
        }
    )
    tools.mall_db.fetch_one = fetch_one  # type: ignore[method-assign]

    record = asyncio.run(
        tools.query_consume_audit("task-1", "TEAM_SUCCESS", "O-10001")
    )

    assert record is not None
    sql, params = fetch_one.await_args.args
    assert "AND event_type = %s" in sql
    assert params == ("task-1", "TEAM_SUCCESS", "O-10001")


def test_readiness_reports_core_mall_schema_separately_from_consume_audit() -> None:
    tools = LiveDiagnosticTools(
        Settings(
            _env_file=None,
            ENVIRONMENT=Environment.TEST,
            MALL_MYSQL_HOST="db.test",
            MALL_MYSQL_USER="readonly",
            MALL_MYSQL_PASSWORD="readonly",
            MARKET_MYSQL_HOST="db.test",
            MARKET_MYSQL_USER="readonly",
            MARKET_MYSQL_PASSWORD="readonly",
            GROUP_BUY_HEALTH_URL=None,
            MALL_HEALTH_URL=None,
        )
    )

    async def schema_status(name: str, *_: object) -> DependencyStatus:
        return DependencyStatus(
            name=name,
            status="down" if name == "mall_consume_audit" else "up",
            detail="audit table is missing" if name == "mall_consume_audit" else None,
        )

    tools._mysql_dependency = schema_status  # type: ignore[method-assign]
    readiness = asyncio.run(tools.readiness())
    dependencies = {item.name: item for item in readiness.dependencies}

    assert dependencies["mall_mysql"].status == "up"
    assert dependencies["mall_consume_audit"].status == "down"
