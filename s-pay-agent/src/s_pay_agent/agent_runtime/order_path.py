from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from s_pay_agent.agent_runtime.evidence_ledger import EvidenceLedger
from s_pay_agent.agent_runtime.tool_executor import ToolExecutor
from s_pay_agent.core import Settings
from s_pay_agent.schema import (
    DiagnosisRequest,
    DownstreamVerification,
    DownstreamVerificationStatus,
    OrderPathStatus,
    OrderPathStep,
    ToolObservation,
    ToolObservationStatus,
)


class OrderPathCollector:
    """Collects the fixed, read-only order relationship before model diagnosis."""

    def __init__(self, executor: ToolExecutor, settings: Settings):
        self.executor = executor
        self.settings = settings

    async def collect(self, request: DiagnosisRequest, ledger: EvidenceLedger) -> OrderPathStatus:
        order_id = request.order_id
        if not order_id:
            return OrderPathStatus(state="not_requested")

        steps: list[OrderPathStep] = []
        missing: list[str] = []
        pay = await self._execute(
            ledger, steps, missing, "query_pay_order", {"order_id": order_id}
        )
        by_out_trade_no = await self._execute(
            ledger,
            steps,
            missing,
            "query_group_buy_order_items",
            {"out_trade_no": order_id, "limit": 10},
        )
        pay_record = self._record(pay)
        by_internal_order_id: ToolObservation | None = None
        if pay_record is None and not self._item_records(by_out_trade_no):
            by_internal_order_id = await self._execute(
                ledger,
                steps,
                missing,
                "query_group_buy_order_items",
                {"internal_order_id": order_id, "limit": 10},
            )

        item_records = self._item_records(by_out_trade_no)
        if by_internal_order_id is not None:
            item_records += self._item_records(by_internal_order_id)

        # A group-buy internal order id is different from the mall payment order id.
        # Once the relationship lookup resolves exactly one external id, load its mall
        # payment record so downstream status is based on the actual order.
        if pay_record is None:
            out_trade_nos = {
                str(item["out_trade_no"])
                for item in item_records
                if item.get("out_trade_no")
            }
            if len(out_trade_nos) == 1:
                resolved_out_trade_no = next(iter(out_trade_nos))
                if resolved_out_trade_no != order_id:
                    pay = await self._execute(
                        ledger,
                        steps,
                        missing,
                        "query_pay_order",
                        {"order_id": resolved_out_trade_no},
                    )
                    pay_record = self._record(pay)

        team_ids = {str(item["team_id"]) for item in item_records if item.get("team_id")}
        if len(team_ids) > 1:
            missing.append("order path resolved to multiple group-buy team ids")
            return OrderPathStatus(
                state="conflict",
                requested_order_id=order_id,
                steps=steps,
                missing_evidence=missing,
            )

        is_group_buy = bool(pay_record and pay_record.get("market_type") == 1)
        downstream_verification: DownstreamVerification | None = None
        service_health_collected = False
        if team_ids:
            team_id = next(iter(team_ids))
            await self._execute(
                ledger, steps, missing, "query_group_buy_order", {"team_id": team_id}
            )
            await self._execute(
                ledger,
                steps,
                missing,
                "query_group_buy_order_items",
                {"team_id": team_id, "limit": self.settings.TEAM_ORDER_LIMIT},
            )
            notify_tasks = await self._execute(
                ledger, steps, missing, "query_notify_tasks", {"team_id": team_id}
            )
            runtime_unavailable: list[str] = []
            if self._has_sent_matching_notification(
                notify_tasks, request, pay_record, item_records
            ):
                runtime_unavailable = await self._collect_downstream_runtime(
                    ledger, steps, missing
                )
            service_health_collected = True
            downstream_verification = await self._collect_downstream_verification(
                request,
                ledger,
                steps,
                missing,
                pay_record,
                item_records,
                notify_tasks,
                runtime_unavailable,
            )

        if not service_health_collected:
            for service_name in sorted(self.settings.service_health_urls):
                await self._execute(
                    ledger,
                    steps,
                    missing,
                    "query_service_health",
                    {"service_name": service_name},
                    required=False,
                )

        state = self._state(
            pay=pay,
            item_records=item_records,
            is_group_buy=is_group_buy,
            steps=steps,
            missing=missing,
        )
        return OrderPathStatus(
            state=state,
            requested_order_id=order_id,
            steps=steps,
            missing_evidence=list(dict.fromkeys(missing)),
            downstream_verification=downstream_verification,
        )

    async def _collect_downstream_verification(
        self,
        request: DiagnosisRequest,
        ledger: EvidenceLedger,
        steps: list[OrderPathStep],
        missing: list[str],
        pay_record: dict[str, Any] | None,
        item_records: list[dict[str, Any]],
        notify_tasks: ToolObservation,
        runtime_unavailable: list[str],
    ) -> DownstreamVerification | None:
        tasks = self._item_records(notify_tasks)
        matching_tasks = [
            task for task in tasks if self._task_matches(task, request, pay_record, item_records)
        ]
        sent_tasks = [task for task in matching_tasks if task.get("notify_status") == 1]
        if not sent_tasks:
            # Consumer audit proves an already-published MQ event. It is not
            # applicable when no matching notification was ever sent; the
            # group/payment state machine remains responsible for that case.
            return DownstreamVerification(status=DownstreamVerificationStatus.NOT_APPLICABLE)

        task = sent_tasks[-1]
        task_uuid = task.get("uuid")
        out_trade_no = self._out_trade_no(request, pay_record, item_records)
        event_type = self._event_type(task)
        if not task_uuid or not out_trade_no:
            detail = "sent notification is missing a task UUID or out_trade_no"
            missing.append(f"downstream verification: {detail}")
            return DownstreamVerification(
                status=DownstreamVerificationStatus.HISTORICAL_UNVERIFIED,
                event_type=event_type,
                detail=detail,
            )

        base = {
            "event_type": event_type,
            "source_notify_task_uuid": str(task_uuid),
            "out_trade_no": out_trade_no,
        }
        historical_detail = self._historical_detail(task)
        if historical_detail:
            missing.append(f"downstream verification: {historical_detail}")
            return DownstreamVerification(
                status=DownstreamVerificationStatus.HISTORICAL_UNVERIFIED,
                detail=historical_detail,
                **base,
            )

        audit = await self._execute(
            ledger,
            steps,
            missing,
            "query_consume_audit",
            {
                "source_notify_task_uuid": str(task_uuid),
                "event_type": event_type,
                "out_trade_no": out_trade_no,
            },
            required=False,
        )
        base["evidence_refs"] = [audit.observation_id]
        if audit.status == ToolObservationStatus.UNAVAILABLE:
            detail = audit.error_message or "consume audit is unavailable"
            missing.append(f"downstream verification: {detail}")
            return DownstreamVerification(
                status=DownstreamVerificationStatus.UNAVAILABLE, detail=detail, **base
            )
        if audit.status == ToolObservationStatus.NOT_FOUND:
            status = self._missing_audit_status([task])
            detail = "no downstream consumption audit record"
            missing.append(f"downstream verification: {status.value.lower()} ({detail})")
            return DownstreamVerification(status=status, detail=detail, **base)

        audit_record = self._record(audit) or {}
        actual_event_type = audit_record.get("event_type")
        if actual_event_type != event_type:
            detail = (
                f"consume audit event_type={actual_event_type or 'unknown'}, "
                f"expected {event_type}"
            )
            missing.append(f"downstream verification: {detail}")
            return DownstreamVerification(
                status=DownstreamVerificationStatus.FAILED, detail=detail, **base
            )
        audit_status = audit_record.get("status")
        if audit_status == "FAILED":
            detail = str(audit_record.get("last_error") or "downstream consumer failed")
            missing.append(f"downstream verification: {detail}")
            return DownstreamVerification(
                status=DownstreamVerificationStatus.FAILED, detail=detail, **base
            )
        if audit_status != "SUCCEEDED":
            detail = f"downstream consumer status is {audit_status or 'unknown'}"
            missing.append(f"downstream verification: {detail}")
            return DownstreamVerification(
                status=DownstreamVerificationStatus.PENDING, detail=detail, **base
            )

        if runtime_unavailable:
            detail = "; ".join(runtime_unavailable)
            return DownstreamVerification(
                status=DownstreamVerificationStatus.UNAVAILABLE, detail=detail, **base
            )

        expected_statuses = {"MARKET", "DEAL_DONE"} if event_type == "TEAM_SUCCESS" else {"CLOSE"}
        pay_status = str(pay_record.get("status")) if pay_record else "UNKNOWN"
        if pay_status not in expected_statuses:
            detail = f"consumer audit succeeded but pay_order.status={pay_status}"
            missing.append(f"downstream verification: {detail}")
            return DownstreamVerification(
                status=DownstreamVerificationStatus.PENDING, detail=detail, **base
            )
        return DownstreamVerification(
            status=DownstreamVerificationStatus.CONFIRMED,
            detail="consumer audit and terminal mall order status agree",
            **base,
        )

    def _missing_audit_status(
        self, tasks: list[dict[str, Any]]
    ) -> DownstreamVerificationStatus:
        started_at = self.settings.CONSUME_AUDIT_ENFORCEMENT_STARTED_AT
        if started_at is None:
            return DownstreamVerificationStatus.HISTORICAL_UNVERIFIED
        for task in tasks:
            timestamp = self._timestamp(task.get("update_time") or task.get("create_time"))
            if timestamp and self._as_utc(timestamp) < self._as_utc(started_at):
                return DownstreamVerificationStatus.HISTORICAL_UNVERIFIED
        return DownstreamVerificationStatus.PENDING

    def _historical_detail(self, task: dict[str, Any]) -> str | None:
        started_at = self.settings.CONSUME_AUDIT_ENFORCEMENT_STARTED_AT
        if started_at is None:
            return "consume audit enforcement timestamp is not configured"
        timestamp = self._timestamp(task.get("create_time") or task.get("update_time"))
        if timestamp is not None and self._as_utc(timestamp) < self._as_utc(started_at):
            return "notification predates consumer-audit enforcement"
        return None

    async def _collect_downstream_runtime(
        self,
        ledger: EvidenceLedger,
        steps: list[OrderPathStep],
        missing: list[str],
    ) -> list[str]:
        unavailable: list[str] = []
        if not self.settings.rabbitmq_configured:
            detail = "rabbitmq management is not configured"
            missing.append(f"downstream verification: {detail}")
            unavailable.append(detail)
        else:
            for queue_name in sorted(self.settings.allowed_queues):
                observation = await self._execute(
                    ledger,
                    steps,
                    missing,
                    "query_queue_health",
                    {"queue_name": queue_name},
                    required=False,
                )
                queue = self._record(observation) or {}
                if observation.status != ToolObservationStatus.SUCCESS:
                    unavailable.append(f"rabbitmq queue {queue_name} is unavailable")
                elif queue.get("state") == "not_found":
                    detail = f"rabbitmq queue {queue_name} does not exist"
                    missing.append(f"downstream verification: {detail}")
                    unavailable.append(detail)

        for service_name in ("group-buy-market", "s-pay-mall"):
            if service_name not in self.settings.service_health_urls:
                detail = f"{service_name} health endpoint is not configured"
                missing.append(f"downstream verification: {detail}")
                unavailable.append(detail)
                continue
            observation = await self._execute(
                ledger,
                steps,
                missing,
                "query_service_health",
                {"service_name": service_name},
                required=False,
            )
            health = self._record(observation) or {}
            if observation.status != ToolObservationStatus.SUCCESS:
                unavailable.append(f"{service_name} health endpoint is unavailable")
            elif not health.get("healthy"):
                detail = f"{service_name} health endpoint is not healthy"
                missing.append(f"downstream verification: {detail}")
                unavailable.append(detail)
        return list(dict.fromkeys(unavailable))

    @staticmethod
    def _timestamp(value: Any) -> datetime | None:
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return None
        return None

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @staticmethod
    def _event_type(task: dict[str, Any]) -> str:
        category = str(task.get("notify_category") or "").lower()
        return "TEAM_REFUND" if "refund" in category else "TEAM_SUCCESS"

    @staticmethod
    def _out_trade_no(
        request: DiagnosisRequest,
        pay_record: dict[str, Any] | None,
        item_records: list[dict[str, Any]],
    ) -> str | None:
        if pay_record and pay_record.get("order_id"):
            return str(pay_record["order_id"])
        for item in item_records:
            if item.get("out_trade_no"):
                return str(item["out_trade_no"])
        return request.out_trade_no or request.order_id

    @staticmethod
    def _task_matches(
        task: dict[str, Any],
        request: DiagnosisRequest,
        pay_record: dict[str, Any] | None,
        item_records: list[dict[str, Any]],
    ) -> bool:
        identifiers = {
            str(value)
            for value in [
                request.order_id,
                request.out_trade_no,
                pay_record.get("order_id") if pay_record else None,
                *[item.get("out_trade_no") for item in item_records],
                *[item.get("order_id") for item in item_records],
            ]
            if value
        }
        try:
            parameters = json.loads(str(task.get("parameter_json") or "{}"))
        except (TypeError, ValueError):
            return False
        if not isinstance(parameters, dict):
            return False
        values = {
            str(value)
            for key, value in parameters.items()
            if key in {"orderId", "outTradeNo"} and value is not None
        }
        list_values = parameters.get("outTradeNoList")
        if isinstance(list_values, list):
            values.update(str(value) for value in list_values if value is not None)
        return bool(identifiers & values)

    @classmethod
    def _has_sent_matching_notification(
        cls,
        notify_tasks: ToolObservation,
        request: DiagnosisRequest,
        pay_record: dict[str, Any] | None,
        item_records: list[dict[str, Any]],
    ) -> bool:
        return any(
            task.get("notify_status") == 1
            and cls._task_matches(task, request, pay_record, item_records)
            for task in cls._item_records(notify_tasks)
        )

    async def _execute(
        self,
        ledger: EvidenceLedger,
        steps: list[OrderPathStep],
        missing: list[str],
        tool: str,
        arguments: dict[str, Any],
        *,
        required: bool = True,
    ) -> ToolObservation:
        observation = ledger.reused(tool, arguments)
        if observation is None:
            observation = await self.executor.execute(tool, arguments)
            ledger.add(observation)
        detail = observation.error_message
        if observation.status == ToolObservationStatus.NOT_FOUND:
            detail = detail or "no matching record"
        steps.append(
            OrderPathStep(
                tool=tool,
                status=observation.status,
                required=required,
                detail=detail,
            )
        )
        if required and observation.status in {
            ToolObservationStatus.UNAVAILABLE,
            ToolObservationStatus.INVALID,
        }:
            missing.append(f"{tool}: {observation.error_message or observation.status.value}")
        return observation

    @staticmethod
    def _record(observation: ToolObservation) -> dict[str, Any] | None:
        return observation.data if isinstance(observation.data, dict) else None

    @staticmethod
    def _item_records(observation: ToolObservation) -> list[dict[str, Any]]:
        if not isinstance(observation.data, list):
            return []
        return [item for item in observation.data if isinstance(item, dict)]

    @staticmethod
    def _state(
        *,
        pay: ToolObservation,
        item_records: list[dict[str, Any]],
        is_group_buy: bool,
        steps: list[OrderPathStep],
        missing: list[str],
    ) -> str:
        if missing:
            return "partial"
        if pay.status == ToolObservationStatus.NOT_FOUND and not item_records:
            return "not_found"
        if is_group_buy and not item_records:
            return "partial"
        if any(
            step.required and step.status in {ToolObservationStatus.UNAVAILABLE, ToolObservationStatus.INVALID}
            for step in steps
        ):
            return "partial"
        return "complete"
