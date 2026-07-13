import json
from dataclasses import dataclass, field
from typing import Any

from s_pay_agent.schema import (
    CandidateOrder,
    DiagnosisRequest,
    Evidence,
    ResolvedIdentity,
    ToolObservation,
    ToolObservationStatus,
)


@dataclass
class EvidenceLedger:
    observations: list[ToolObservation] = field(default_factory=list)
    _call_keys: dict[str, str] = field(default_factory=dict)

    @staticmethod
    def call_key(tool: str, arguments: dict[str, Any]) -> str:
        return json.dumps([tool, arguments], ensure_ascii=True, sort_keys=True, default=str)

    def add(self, observation: ToolObservation) -> None:
        self.observations.append(observation)
        self._call_keys[self.call_key(observation.tool, observation.arguments)] = (
            observation.observation_id
        )

    def reused(self, tool: str, arguments: dict[str, Any]) -> ToolObservation | None:
        observation_id = self._call_keys.get(self.call_key(tool, arguments))
        return self.get(observation_id) if observation_id else None

    def get(self, observation_id: str) -> ToolObservation | None:
        for observation in self.observations:
            if observation.observation_id == observation_id:
                return observation
        return None

    def prompt_payload(self) -> list[dict[str, Any]]:
        return [item.model_dump(mode="json") for item in self.observations]

    def missing_evidence(self) -> list[str]:
        return [
            f"{item.tool}: {item.error_message or item.status.value}"
            for item in self.observations
            if item.status in {ToolObservationStatus.UNAVAILABLE, ToolObservationStatus.INVALID}
        ]

    def evidence(self, refs: list[str] | None = None) -> list[Evidence]:
        selected = self.observations
        if refs is not None:
            ref_set = set(refs)
            selected = [item for item in self.observations if item.observation_id in ref_set]
        return [
            Evidence(
                source="agent_read_only_tool",
                record=item.tool,
                field="result",
                value=item.data if item.data is not None else item.status.value,
                meaning=f"模型引用的只读工具结果（{item.observation_id}）",
                observed_at=item.observed_at,
            )
            for item in selected
            if item.status in {ToolObservationStatus.SUCCESS, ToolObservationStatus.NOT_FOUND}
        ]

    def candidate_orders(self) -> list[CandidateOrder]:
        candidates: list[CandidateOrder] = []
        for item in self.observations:
            if item.tool != "query_pay_orders_by_user" or not isinstance(item.data, list):
                continue
            for record in item.data:
                if not isinstance(record, dict) or not record.get("order_id"):
                    continue
                candidates.append(
                    CandidateOrder(
                        order_id=str(record["order_id"]),
                        status=str(record.get("status", "UNKNOWN")),
                        product_name=record.get("product_name"),
                        pay_amount=record.get("pay_amount"),
                        order_time=record.get("order_time"),
                    )
                )
        return candidates

    def resolve_identity(self, request: DiagnosisRequest) -> tuple[ResolvedIdentity, str | None]:
        # A caller may label a group-buy internal id as order_id. Only reclassify
        # it after the parameterized internal-id lookup proves the relationship;
        # otherwise keep the supplied id as the mall order_id and preserve conflict
        # detection for genuinely unrelated payment records.
        request_is_internal_order_id = self._request_matches_internal_order_id(request)
        identity = ResolvedIdentity(
            order_id=None if request_is_internal_order_id else request.order_id,
            out_trade_no=request.out_trade_no,
            internal_order_id=request.order_id if request_is_internal_order_id else None,
            team_id=request.team_id,
            user_id=request.user_id,
        )
        conflict: str | None = None

        def assign(field_name: str, value: Any) -> None:
            nonlocal conflict
            if value is None or conflict:
                return
            text = str(value)
            current = getattr(identity, field_name)
            if current and current != text:
                conflict = f"{field_name} 同时指向 {current} 和 {text}"
                return
            setattr(identity, field_name, text)

        for item in self.observations:
            if item.status != ToolObservationStatus.SUCCESS:
                continue
            data = item.data
            if item.tool == "query_pay_order" and isinstance(data, dict):
                assign("order_id", data.get("order_id"))
                assign("user_id", data.get("user_id"))
            elif item.tool == "query_pay_orders_by_user":
                assign("user_id", item.arguments.get("user_id"))
            elif item.tool == "query_group_buy_order_items" and isinstance(data, list):
                selected = self._select_group_item(data, request, item.arguments)
                if selected:
                    assign("out_trade_no", selected.get("out_trade_no"))
                    assign("internal_order_id", selected.get("order_id"))
                    assign("team_id", selected.get("team_id"))
                    assign("user_id", selected.get("user_id"))
            elif item.tool in {"query_group_buy_order", "query_notify_tasks"}:
                assign("team_id", item.arguments.get("team_id"))
        return identity, conflict

    def _request_matches_internal_order_id(self, request: DiagnosisRequest) -> bool:
        if not request.order_id:
            return False
        for observation in self.observations:
            if (
                observation.tool != "query_group_buy_order_items"
                or observation.status != ToolObservationStatus.SUCCESS
                or observation.arguments.get("internal_order_id") != request.order_id
                or not isinstance(observation.data, list)
            ):
                continue
            if any(
                isinstance(item, dict)
                and str(item.get("order_id")) == request.order_id
                and item.get("out_trade_no")
                for item in observation.data
            ):
                return True
        return False

    @staticmethod
    def _select_group_item(
        records: list[Any], request: DiagnosisRequest, arguments: dict[str, Any]
    ) -> dict[str, Any] | None:
        values = [item for item in records if isinstance(item, dict)]
        if len(values) == 1:
            return values[0]
        expected_out = request.out_trade_no or request.order_id or arguments.get("out_trade_no")
        expected_internal = arguments.get("internal_order_id")
        for item in values:
            if expected_out and item.get("out_trade_no") == expected_out:
                return item
            if expected_internal and item.get("order_id") == expected_internal:
                return item
        return None
