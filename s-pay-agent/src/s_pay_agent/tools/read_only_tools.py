import asyncio
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import quote

import httpx
from pydantic import SecretStr

from s_pay_agent.core import Settings
from s_pay_agent.schema import (
    ConsumerAuditRecord,
    DependencyStatus,
    GroupBuyOrderItemRecord,
    GroupBuyOrderRecord,
    NotifyTaskRecord,
    PayOrderRecord,
    QueueHealth,
    ReadinessResponse,
    ServiceHealth,
)

try:
    import aiomysql
except ModuleNotFoundError:  # Unit tests use fake tools and do not need a live MySQL driver.
    aiomysql = None  # type: ignore[assignment]


class ToolUnavailable(RuntimeError):
    def __init__(self, source: str, reason: str):
        super().__init__(f"{source}: {reason}")
        self.source = source
        self.reason = reason


class DiagnosticTools(Protocol):
    async def query_pay_order(self, order_id: str) -> PayOrderRecord | None: ...

    async def query_pay_orders_by_user(
        self, user_id: str, limit: int = 10
    ) -> list[PayOrderRecord]: ...

    async def query_group_buy_order_items(
        self,
        *,
        out_trade_no: str | None = None,
        internal_order_id: str | None = None,
        team_id: str | None = None,
        limit: int = 500,
    ) -> list[GroupBuyOrderItemRecord]: ...

    async def query_group_buy_order(self, team_id: str) -> GroupBuyOrderRecord | None: ...

    async def query_notify_tasks(self, team_id: str) -> list[NotifyTaskRecord]: ...

    async def query_consume_audit(
        self,
        source_notify_task_uuid: str,
        event_type: str,
        out_trade_no: str,
    ) -> ConsumerAuditRecord | None: ...

    async def query_queue_health(self, queue_name: str) -> QueueHealth: ...

    async def query_service_health(self, service_name: str) -> ServiceHealth: ...

    async def readiness(self) -> ReadinessResponse: ...


@dataclass(frozen=True)
class MySQLPoolConfig:
    source: str
    host: str | None
    port: int
    user: str | None
    password: SecretStr | None
    database: str
    min_size: int
    max_size: int
    connect_timeout: float
    query_timeout: float

    @property
    def configured(self) -> bool:
        return bool(self.host and self.user and self.password)


class ReadOnlyMySQLPool:
    """Small query-only pool. No method accepts arbitrary SQL from an API or a model."""

    def __init__(self, config: MySQLPoolConfig):
        self.config = config
        self._pool: Any | None = None
        self._start_lock = asyncio.Lock()

    async def start(self) -> None:
        if self._pool is not None:
            return
        if not self.config.configured:
            raise ToolUnavailable(self.config.source, "not configured")
        if aiomysql is None:
            raise ToolUnavailable(self.config.source, "aiomysql dependency is not installed")

        async with self._start_lock:
            if self._pool is not None:
                return
            try:
                self._pool = await asyncio.wait_for(
                    aiomysql.create_pool(
                        host=self.config.host,
                        port=self.config.port,
                        user=self.config.user,
                        password=self.config.password.get_secret_value()
                        if self.config.password
                        else None,
                        db=self.config.database,
                        charset="utf8mb4",
                        autocommit=True,
                        minsize=self.config.min_size,
                        maxsize=self.config.max_size,
                        connect_timeout=self.config.connect_timeout,
                    ),
                    timeout=self.config.connect_timeout + 1,
                )
            except Exception as exc:
                raise ToolUnavailable(self.config.source, f"connection failed: {exc}") from exc

    async def close(self) -> None:
        if self._pool is None:
            return
        self._pool.close()
        await self._pool.wait_closed()
        self._pool = None

    @staticmethod
    def _assert_select(sql: str) -> None:
        if not sql.lstrip().upper().startswith("SELECT"):
            raise ValueError("read-only pool only accepts SELECT statements")

    async def fetch_one(self, sql: str, params: tuple[Any, ...]) -> dict[str, Any] | None:
        rows = await self.fetch_all(sql, params)
        return rows[0] if rows else None

    async def fetch_all(self, sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
        self._assert_select(sql)
        await self.start()
        assert self._pool is not None

        async def execute() -> list[dict[str, Any]]:
            async with self._pool.acquire() as connection:
                async with connection.cursor(aiomysql.DictCursor) as cursor:
                    await cursor.execute(sql, params)
                    rows = await cursor.fetchall()
                    return list(rows)

        try:
            return await asyncio.wait_for(execute(), timeout=self.config.query_timeout)
        except asyncio.TimeoutError as exc:
            raise ToolUnavailable(self.config.source, "query timeout") from exc
        except ToolUnavailable:
            raise
        except Exception as exc:
            raise ToolUnavailable(self.config.source, f"query failed: {exc}") from exc

    async def ping(self) -> None:
        await self.fetch_one("SELECT 1 AS value", ())


PAY_ORDER_COLUMNS = """
    id, user_id, product_id, product_name, order_id, order_time, total_amount,
    status, pay_time, market_type, market_deduction_amount, pay_amount,
    create_time, update_time
"""

GROUP_ITEM_COLUMNS = """
    id, user_id, team_id, order_id, activity_id, start_time, end_time, goods_id,
    status, out_trade_no, out_trade_time, create_time, update_time
"""

GROUP_ORDER_COLUMNS = """
    id, team_id, activity_id, target_count, complete_count, lock_count, status,
    valid_start_time, valid_end_time, notify_type, notify_url, create_time, update_time
"""

NOTIFY_TASK_COLUMNS = """
    id, activity_id, team_id, notify_category, notify_type, notify_mq, notify_url,
    notify_count, notify_status, parameter_json, uuid, create_time, update_time
"""

CONSUME_AUDIT_COLUMNS = """
    source_notify_task_uuid, event_type, team_id, out_trade_no, status, attempt_count,
    last_error, processed_at, create_time, update_time
"""

MALL_CORE_SCHEMA_PROBES = (
    f"SELECT {PAY_ORDER_COLUMNS} FROM pay_order LIMIT 0",
)
MALL_CONSUME_AUDIT_SCHEMA_PROBES = (
    f"SELECT {CONSUME_AUDIT_COLUMNS} FROM mall_notify_consume_audit LIMIT 0",
)
MARKET_SCHEMA_PROBES = (
    f"SELECT {GROUP_ITEM_COLUMNS} FROM group_buy_order_list LIMIT 0",
    f"SELECT {GROUP_ORDER_COLUMNS} FROM group_buy_order LIMIT 0",
    f"SELECT {NOTIFY_TASK_COLUMNS} FROM notify_task LIMIT 0",
)


class LiveDiagnosticTools:
    def __init__(self, app_settings: Settings):
        self.settings = app_settings
        self.mall_db = ReadOnlyMySQLPool(
            MySQLPoolConfig(
                source="mall_mysql",
                host=app_settings.MALL_MYSQL_HOST,
                port=app_settings.MALL_MYSQL_PORT,
                user=app_settings.MALL_MYSQL_USER,
                password=app_settings.MALL_MYSQL_PASSWORD,
                database=app_settings.MALL_MYSQL_DATABASE,
                min_size=app_settings.MYSQL_POOL_MIN_SIZE,
                max_size=app_settings.MYSQL_POOL_MAX_SIZE,
                connect_timeout=app_settings.MYSQL_CONNECT_TIMEOUT_SECONDS,
                query_timeout=app_settings.TOOL_TIMEOUT_SECONDS,
            )
        )
        self.market_db = ReadOnlyMySQLPool(
            MySQLPoolConfig(
                source="market_mysql",
                host=app_settings.MARKET_MYSQL_HOST,
                port=app_settings.MARKET_MYSQL_PORT,
                user=app_settings.MARKET_MYSQL_USER,
                password=app_settings.MARKET_MYSQL_PASSWORD,
                database=app_settings.MARKET_MYSQL_DATABASE,
                min_size=app_settings.MYSQL_POOL_MIN_SIZE,
                max_size=app_settings.MYSQL_POOL_MAX_SIZE,
                connect_timeout=app_settings.MYSQL_CONNECT_TIMEOUT_SECONDS,
                query_timeout=app_settings.TOOL_TIMEOUT_SECONDS,
            )
        )
        self._http_client: httpx.AsyncClient | None = None

    async def start(self) -> None:
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.settings.TOOL_TIMEOUT_SECONDS)
            )

    async def close(self) -> None:
        await self.mall_db.close()
        await self.market_db.close()
        if self._http_client is not None:
            await self._http_client.aclose()
            self._http_client = None

    async def _http(self) -> httpx.AsyncClient:
        await self.start()
        assert self._http_client is not None
        return self._http_client

    async def query_pay_order(self, order_id: str) -> PayOrderRecord | None:
        row = await self.mall_db.fetch_one(
            f"SELECT {PAY_ORDER_COLUMNS} FROM pay_order WHERE order_id = %s LIMIT 1",
            (order_id,),
        )
        return PayOrderRecord.model_validate(row) if row else None

    async def query_pay_orders_by_user(
        self, user_id: str, limit: int = 10
    ) -> list[PayOrderRecord]:
        safe_limit = min(max(limit, 1), self.settings.USER_ORDER_CANDIDATE_LIMIT)
        rows = await self.mall_db.fetch_all(
            f"""SELECT {PAY_ORDER_COLUMNS}
                FROM pay_order
                WHERE user_id = %s
                ORDER BY id DESC
                LIMIT %s""",
            (user_id, safe_limit),
        )
        return [PayOrderRecord.model_validate(row) for row in rows]

    async def query_group_buy_order_items(
        self,
        *,
        out_trade_no: str | None = None,
        internal_order_id: str | None = None,
        team_id: str | None = None,
        limit: int = 500,
    ) -> list[GroupBuyOrderItemRecord]:
        selectors = [out_trade_no is not None, internal_order_id is not None, team_id is not None]
        if sum(selectors) != 1:
            raise ValueError("exactly one group-buy order selector is required")

        safe_limit = min(max(limit, 1), self.settings.TEAM_ORDER_LIMIT)
        if out_trade_no is not None:
            where_clause, value = "out_trade_no = %s", out_trade_no
        elif internal_order_id is not None:
            where_clause, value = "order_id = %s", internal_order_id
        else:
            where_clause, value = "team_id = %s", team_id

        rows = await self.market_db.fetch_all(
            f"""SELECT {GROUP_ITEM_COLUMNS}
                FROM group_buy_order_list
                WHERE {where_clause}
                ORDER BY id ASC
                LIMIT %s""",
            (value, safe_limit),
        )
        return [GroupBuyOrderItemRecord.model_validate(row) for row in rows]

    async def query_group_buy_order(self, team_id: str) -> GroupBuyOrderRecord | None:
        row = await self.market_db.fetch_one(
            f"""SELECT {GROUP_ORDER_COLUMNS}
                FROM group_buy_order
                WHERE team_id = %s
                LIMIT 1""",
            (team_id,),
        )
        return GroupBuyOrderRecord.model_validate(row) if row else None

    async def query_notify_tasks(self, team_id: str) -> list[NotifyTaskRecord]:
        rows = await self.market_db.fetch_all(
            f"""SELECT {NOTIFY_TASK_COLUMNS}
                FROM notify_task
                WHERE team_id = %s
                ORDER BY id ASC""",
            (team_id,),
        )
        return [NotifyTaskRecord.model_validate(row) for row in rows]

    async def query_consume_audit(
        self,
        source_notify_task_uuid: str,
        event_type: str,
        out_trade_no: str,
    ) -> ConsumerAuditRecord | None:
        row = await self.mall_db.fetch_one(
            f"""SELECT {CONSUME_AUDIT_COLUMNS}
                FROM mall_notify_consume_audit
                WHERE source_notify_task_uuid = %s
                  AND event_type = %s
                  AND out_trade_no = %s
                LIMIT 1""",
            (source_notify_task_uuid, event_type, out_trade_no),
        )
        return ConsumerAuditRecord.model_validate(row) if row else None

    async def query_queue_health(self, queue_name: str) -> QueueHealth:
        if queue_name not in self.settings.allowed_queues:
            raise ToolUnavailable("rabbitmq", f"queue is not allowlisted: {queue_name}")
        if not self.settings.rabbitmq_configured:
            raise ToolUnavailable("rabbitmq", "not configured")

        client = await self._http()
        base_url = self.settings.RABBITMQ_MANAGEMENT_URL.rstrip("/")
        vhost = quote(self.settings.RABBITMQ_VHOST, safe="")
        queue = quote(queue_name, safe="")
        password = self.settings.RABBITMQ_MANAGEMENT_PASSWORD
        assert password is not None
        try:
            response = await client.get(
                f"{base_url}/api/queues/{vhost}/{queue}",
                auth=(
                    self.settings.RABBITMQ_MANAGEMENT_USER or "",
                    password.get_secret_value(),
                ),
            )
        except httpx.HTTPError as exc:
            raise ToolUnavailable("rabbitmq", f"request failed: {exc}") from exc

        if response.status_code == 404:
            return QueueHealth(
                queue_name=queue_name,
                reachable=True,
                state="not_found",
                detail="queue does not exist in the configured virtual host",
            )
        try:
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ToolUnavailable("rabbitmq", f"invalid management response: {exc}") from exc

        return QueueHealth(
            queue_name=queue_name,
            reachable=True,
            state=payload.get("state"),
            consumers=payload.get("consumers"),
            messages_ready=payload.get("messages_ready"),
            messages_unacknowledged=payload.get("messages_unacknowledged"),
        )

    async def query_service_health(self, service_name: str) -> ServiceHealth:
        url = self.settings.service_health_urls.get(service_name)
        if not url:
            raise ToolUnavailable("service_health", f"service is not configured: {service_name}")

        client = await self._http()
        try:
            response = await client.get(url)
        except httpx.HTTPError as exc:
            raise ToolUnavailable("service_health", f"{service_name} request failed: {exc}") from exc

        detail: str | None = None
        reported_status: str | None = None
        try:
            payload = response.json()
            if isinstance(payload, dict):
                reported_status = str(payload.get("status", "")) or None
        except ValueError:
            detail = "health endpoint did not return JSON"

        healthy = response.is_success and (reported_status in (None, "UP", "ok"))
        return ServiceHealth(
            service_name=service_name,
            reachable=True,
            healthy=healthy,
            status_code=response.status_code,
            detail=detail or reported_status,
        )

    async def _dependency_from_ping(
        self, name: str, configured: bool, ping: Any
    ) -> DependencyStatus:
        if not configured:
            return DependencyStatus(name=name, status="not_configured")
        try:
            await ping()
            return DependencyStatus(name=name, status="up")
        except Exception as exc:
            return DependencyStatus(name=name, status="down", detail=str(exc))

    async def _mysql_dependency(
        self,
        name: str,
        configured: bool,
        pool: ReadOnlyMySQLPool,
        schema_probes: tuple[str, ...],
    ) -> DependencyStatus:
        if not configured:
            return DependencyStatus(name=name, status="not_configured")
        try:
            await pool.ping()
            for query in schema_probes:
                await pool.fetch_all(query, ())
            return DependencyStatus(name=name, status="up", detail="connection and schema verified")
        except Exception as exc:
            return DependencyStatus(name=name, status="down", detail=str(exc))

    async def _rabbitmq_management_overview(self) -> None:
        if not self.settings.rabbitmq_configured:
            raise ToolUnavailable("rabbitmq", "not configured")
        client = await self._http()
        password = self.settings.RABBITMQ_MANAGEMENT_PASSWORD
        assert password is not None
        try:
            response = await client.get(
                f"{self.settings.RABBITMQ_MANAGEMENT_URL.rstrip('/')}/api/overview",
                auth=(
                    self.settings.RABBITMQ_MANAGEMENT_USER or "",
                    password.get_secret_value(),
                ),
            )
            response.raise_for_status()
            if not isinstance(response.json(), dict):
                raise ValueError("overview response is not an object")
        except (httpx.HTTPError, ValueError) as exc:
            raise ToolUnavailable("rabbitmq", f"management overview failed: {exc}") from exc

    async def readiness(self) -> ReadinessResponse:
        dependencies = [
            await self._mysql_dependency(
                "mall_mysql",
                self.settings.mall_mysql_configured,
                self.mall_db,
                MALL_CORE_SCHEMA_PROBES,
            ),
            await self._mysql_dependency(
                "mall_consume_audit",
                self.settings.mall_mysql_configured,
                self.mall_db,
                MALL_CONSUME_AUDIT_SCHEMA_PROBES,
            ),
            await self._mysql_dependency(
                "market_mysql",
                self.settings.market_mysql_configured,
                self.market_db,
                MARKET_SCHEMA_PROBES,
            ),
        ]

        if self.settings.rabbitmq_configured:
            try:
                await self._rabbitmq_management_overview()
                queues = [
                    await self.query_queue_health(queue_name)
                    for queue_name in sorted(self.settings.allowed_queues)
                ]
                missing_queues = [queue.queue_name for queue in queues if queue.state == "not_found"]
                if missing_queues:
                    dependencies.append(
                        DependencyStatus(
                            name="rabbitmq",
                            status="down",
                            detail=f"configured queues missing: {', '.join(missing_queues)}",
                        )
                    )
                else:
                    dependencies.append(DependencyStatus(name="rabbitmq", status="up"))
            except Exception as exc:
                dependencies.append(
                    DependencyStatus(name="rabbitmq", status="down", detail=str(exc))
                )
        else:
            dependencies.append(DependencyStatus(name="rabbitmq", status="not_configured"))

        dependencies.append(
            DependencyStatus(
                name="consume_audit_enforcement",
                status=(
                    "up" if self.settings.consume_audit_enforcement_configured else "not_configured"
                ),
                detail=(
                    "post-migration timestamp configured"
                    if self.settings.consume_audit_enforcement_configured
                    else "set S_PAY_AGENT_CONSUME_AUDIT_ENFORCEMENT_STARTED_AT after migration"
                ),
            )
        )

        for service_name in ("group-buy-market", "s-pay-mall"):
            if service_name not in self.settings.service_health_urls:
                dependencies.append(
                    DependencyStatus(name=service_name, status="not_configured")
                )
                continue
            try:
                health = await self.query_service_health(service_name)
                dependencies.append(
                    DependencyStatus(
                        name=service_name,
                        status="up" if health.healthy else "down",
                        detail=health.detail,
                    )
                )
            except Exception as exc:
                dependencies.append(
                    DependencyStatus(name=service_name, status="down", detail=str(exc))
                )

        ready = all(item.status == "up" for item in dependencies)
        return ReadinessResponse(
            status="ready" if ready else "degraded",
            dependencies=dependencies,
        )
