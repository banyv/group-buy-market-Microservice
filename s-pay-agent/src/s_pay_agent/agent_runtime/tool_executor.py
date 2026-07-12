import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, Protocol
from uuid import uuid4

import httpx
from pydantic import BaseModel, ValidationError

from s_pay_agent.agent_runtime.tool_registry import AgentToolRegistry
from s_pay_agent.schema import ToolObservation, ToolObservationStatus
from s_pay_agent.tools import DiagnosticTools, ToolUnavailable

logger = logging.getLogger(__name__)


class ToolExecutor(Protocol):
    async def execute(self, tool: str, arguments: dict[str, Any]) -> ToolObservation: ...

    async def close(self) -> None: ...


def _json_value(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [_json_value(item) for item in value]
    return value


def _observation_id() -> str:
    return f"obs-{uuid4().hex[:12]}"


class LocalToolDispatcher:
    """Runs only registered read-only tools. Used behind the protected HTTP routes."""

    def __init__(self, tools: DiagnosticTools, registry: AgentToolRegistry):
        self.tools = tools
        self.registry = registry

    async def close(self) -> None:
        return None

    async def execute(self, tool: str, arguments: dict[str, Any]) -> ToolObservation:
        started = time.monotonic()
        validated = self.registry.validate(tool, arguments)
        try:
            if tool == "query_pay_order":
                value = await self.tools.query_pay_order(validated["order_id"])
            elif tool == "query_pay_orders_by_user":
                value = await self.tools.query_pay_orders_by_user(
                    validated["user_id"], validated.get("limit", 10)
                )
            elif tool == "query_group_buy_order_items":
                value = await self.tools.query_group_buy_order_items(**validated)
            elif tool == "query_group_buy_order":
                value = await self.tools.query_group_buy_order(validated["team_id"])
            elif tool == "query_notify_tasks":
                value = await self.tools.query_notify_tasks(validated["team_id"])
            elif tool == "query_consume_audit":
                value = await self.tools.query_consume_audit(**validated)
            elif tool == "query_queue_health":
                value = await self.tools.query_queue_health(validated["queue_name"])
            elif tool == "query_service_health":
                value = await self.tools.query_service_health(validated["service_name"])
            else:  # Registry validation makes this unreachable.
                raise ValueError(f"unsupported tool: {tool}")

            data = _json_value(value)
            status = (
                ToolObservationStatus.NOT_FOUND
                if value is None or value == []
                else ToolObservationStatus.SUCCESS
            )
            observation = ToolObservation(
                observation_id=_observation_id(),
                tool=tool,
                arguments=validated,
                status=status,
                data=data,
                observed_at=datetime.now(timezone.utc),
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )
            logger.info(
                "readonly tool completed tool=%s argument_keys=%s status=%s elapsed_ms=%d",
                tool,
                sorted(validated),
                observation.status.value,
                observation.elapsed_ms,
            )
            return observation
        except (ToolUnavailable, TimeoutError, asyncio.TimeoutError) as exc:
            reason = exc.reason if isinstance(exc, ToolUnavailable) else "tool timeout"
            observation = ToolObservation(
                observation_id=_observation_id(),
                tool=tool,
                arguments=validated,
                status=ToolObservationStatus.UNAVAILABLE,
                error_type="DEPENDENCY_UNAVAILABLE",
                error_message=reason,
                observed_at=datetime.now(timezone.utc),
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )
            logger.warning(
                "readonly tool unavailable tool=%s argument_keys=%s elapsed_ms=%d",
                tool,
                sorted(validated),
                observation.elapsed_ms,
            )
            return observation


class HttpToolExecutor:
    def __init__(
        self,
        registry: AgentToolRegistry,
        base_url: str,
        internal_secret: str,
        timeout_seconds: float,
        client: httpx.AsyncClient | None = None,
    ):
        self.registry = registry
        self.base_url = base_url.rstrip("/")
        self.internal_secret = internal_secret
        self.timeout_seconds = timeout_seconds
        self._client = client
        self._owns_client = client is None

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(self.timeout_seconds),
                headers={"X-Internal-Tool-Secret": self.internal_secret},
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.aclose()
        self._client = None

    async def execute(self, tool: str, arguments: dict[str, Any]) -> ToolObservation:
        validated = self.registry.validate(tool, arguments)
        spec = self.registry.get(tool)
        started = time.monotonic()
        last_error: Exception | None = None
        for _ in range(2):
            try:
                client = await self._http()
                response = await client.post(spec.path, json=validated)
                response.raise_for_status()
                observation = ToolObservation.model_validate(response.json())
                logger.info(
                    "tool POST completed tool=%s status=%s elapsed_ms=%d",
                    tool,
                    observation.status.value,
                    observation.elapsed_ms,
                )
                return observation
            except httpx.TransportError as exc:
                last_error = exc
                continue
            except (httpx.HTTPStatusError, ValueError, ValidationError) as exc:
                last_error = exc
                break

        observation = ToolObservation(
            observation_id=_observation_id(),
            tool=tool,
            arguments=validated,
            status=ToolObservationStatus.UNAVAILABLE,
            error_type="TOOL_HTTP_ERROR",
            error_message=last_error.__class__.__name__ if last_error else "unknown error",
            observed_at=datetime.now(timezone.utc),
            elapsed_ms=int((time.monotonic() - started) * 1000),
        )
        logger.warning(
            "tool POST failed tool=%s error_type=%s elapsed_ms=%d",
            tool,
            observation.error_type,
            observation.elapsed_ms,
        )
        return observation
