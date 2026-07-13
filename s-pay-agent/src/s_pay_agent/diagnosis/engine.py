import re
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Awaitable, TypeVar
from uuid import uuid4

from s_pay_agent.core import Settings
from s_pay_agent.llm import OpenAICompatibleLLM, render_diagnosis_template
from s_pay_agent.schema import (
    CandidateOrder,
    Confidence,
    CurrentStage,
    DiagnosisOutcome,
    DiagnosisRequest,
    DiagnosisResult,
    Evidence,
    GroupBuyOrderItemRecord,
    GroupBuyOrderRecord,
    IdentifierCandidates,
    NotifyTaskRecord,
    PayOrderRecord,
    QueueHealth,
    RecommendedAction,
    ResolvedIdentity,
    ServiceHealth,
)
from s_pay_agent.tools import DiagnosticTools, ToolUnavailable

T = TypeVar("T")
_LEGACY_EXPLANATION_ENABLED: ContextVar[bool] = ContextVar(
    "legacy_explanation_enabled", default=True
)


LABEL_PATTERNS = {
    "out_trade_no": re.compile(
        r"(?:out_?trade_?no|outTradeNo|外部交易(?:单)?号)\s*[:：=#]?\s*([A-Za-z0-9_:-]{3,128})",
        re.IGNORECASE,
    ),
    "team_id": re.compile(
        r"(?:team_?id|teamId|团号|队伍号)\s*[:：=#]?\s*([A-Za-z0-9_:-]{3,128})",
        re.IGNORECASE,
    ),
    "user_id": re.compile(
        r"(?:user_?id|userId|用户ID)\s*[:：=#]?\s*([A-Za-z0-9_:-]{3,128})",
        re.IGNORECASE,
    ),
    "order_id": re.compile(
        r"(?:order_?id|orderId|订单号|订单)\s*[:：=#]?\s*([A-Za-z0-9_:-]{3,128})",
        re.IGNORECASE,
    ),
}
UNTYPED_PATTERN = re.compile(r"(?<![A-Za-z0-9_:-])([A-Za-z0-9][A-Za-z0-9_:-]{5,127})")


@dataclass
class DiagnosticSnapshot:
    identity: ResolvedIdentity = field(default_factory=ResolvedIdentity)
    pay_orders: list[PayOrderRecord] = field(default_factory=list)
    items: list[GroupBuyOrderItemRecord] = field(default_factory=list)
    selected_item: GroupBuyOrderItemRecord | None = None
    team: GroupBuyOrderRecord | None = None
    tasks: list[NotifyTaskRecord] = field(default_factory=list)
    queues: list[QueueHealth] = field(default_factory=list)
    services: list[ServiceHealth] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    conflict: str | None = None

    @property
    def pay_order(self) -> PayOrderRecord | None:
        if self.identity.order_id:
            for order in self.pay_orders:
                if order.order_id == self.identity.order_id:
                    return order
        if self.selected_item:
            for order in self.pay_orders:
                if order.order_id == self.selected_item.out_trade_no:
                    return order
        return self.pay_orders[0] if len(self.pay_orders) == 1 else None


class DiagnosisService:
    def __init__(
        self,
        tools: DiagnosticTools,
        app_settings: Settings,
        llm: OpenAICompatibleLLM | None = None,
    ):
        self.tools = tools
        self.settings = app_settings
        self.llm = llm or OpenAICompatibleLLM(app_settings)

    async def close(self) -> None:
        await self.llm.close()

    async def diagnose(self, request: DiagnosisRequest) -> DiagnosisResult:
        now = datetime.now(timezone.utc)
        request_id = str(uuid4())
        candidates = await self._parse_identifiers(request)

        if not self._has_identifier(candidates):
            return await self._finish(
                self._result(
                    request_id=request_id,
                    now=now,
                    outcome=DiagnosisOutcome.NEEDS_INPUT,
                    stage=CurrentStage.IDENTITY,
                    code="IDENTITY_REQUIRED",
                    conclusion="缺少可识别的订单标识",
                    cause="问题中没有找到 orderId、outTradeNo、teamId 或 userId。",
                    confidence=Confidence.HIGH,
                    recommendations=[
                        self._action("补充订单标识", "至少提供一种可查询的业务标识")
                    ],
                )
            )

        if self._is_user_only(candidates):
            return await self._diagnose_user_candidates(candidates.user_id or "", request_id, now)

        snapshot = await self._collect_snapshot(candidates)
        if snapshot.conflict:
            return await self._finish(
                self._result(
                    request_id=request_id,
                    now=now,
                    outcome=DiagnosisOutcome.PARTIAL,
                    stage=CurrentStage.IDENTITY,
                    code="IDENTITY_CONFLICT",
                    conclusion="提供的标识指向不同业务对象",
                    cause=snapshot.conflict,
                    confidence=Confidence.HIGH,
                    identity=snapshot.identity,
                    missing=snapshot.missing,
                    recommendations=[
                        self._action("核对订单号和团号", "避免把不同订单的证据拼在一起")
                    ],
                )
            )

        if not snapshot.pay_orders and not snapshot.items and not snapshot.team:
            if snapshot.missing:
                return await self._finish(
                    self._result(
                        request_id=request_id,
                        now=now,
                        outcome=DiagnosisOutcome.PARTIAL,
                        stage=CurrentStage.UNKNOWN,
                        code="DATA_SOURCE_UNAVAILABLE",
                        conclusion="数据源不可用，暂时无法完成诊断",
                        cause="核心数据库查询失败或尚未配置。",
                        confidence=Confidence.LOW,
                        identity=snapshot.identity,
                        missing=snapshot.missing,
                        recommendations=[
                            self._action("检查 Agent 数据源配置", "恢复只读查询后才能获得订单证据")
                        ],
                    )
                )
            return await self._finish(
                self._result(
                    request_id=request_id,
                    now=now,
                    outcome=DiagnosisOutcome.NOT_FOUND,
                    stage=CurrentStage.IDENTITY,
                    code="ORDER_NOT_FOUND",
                    conclusion="没有查到对应订单",
                    cause="商城订单、拼团子单和拼团主单中都没有匹配记录。",
                    confidence=Confidence.HIGH,
                    identity=snapshot.identity,
                    recommendations=[
                        self._action("核对标识和运行环境", "订单可能属于其他环境或标识输入有误")
                    ],
                )
            )

        return await self._finish(self._evaluate(snapshot, request_id, now))

    async def diagnose_reference(self, request: DiagnosisRequest) -> DiagnosisResult:
        """Return the deterministic legacy baseline without an extra model rewrite."""
        token = _LEGACY_EXPLANATION_ENABLED.set(False)
        try:
            return await self.diagnose(request)
        finally:
            _LEGACY_EXPLANATION_ENABLED.reset(token)

    async def _parse_identifiers(self, request: DiagnosisRequest) -> IdentifierCandidates:
        candidates = IdentifierCandidates(
            order_id=request.order_id,
            out_trade_no=request.out_trade_no,
            team_id=request.team_id,
            user_id=request.user_id,
        )
        message = request.message or ""
        for field_name, pattern in LABEL_PATTERNS.items():
            if getattr(candidates, field_name) is None:
                match = pattern.search(message)
                if match:
                    setattr(candidates, field_name, match.group(1))

        typed_values = {
            value
            for value in (
                candidates.order_id,
                candidates.out_trade_no,
                candidates.team_id,
                candidates.user_id,
            )
            if value
        }
        candidates.untyped = [
            token
            for token in dict.fromkeys(UNTYPED_PATTERN.findall(message))
            if token not in typed_values and any(character.isdigit() for character in token)
        ][:3]

        if not self._has_identifier(candidates) and message:
            model_candidates = await self.llm.extract_identifiers(message)
            if model_candidates:
                return model_candidates
        return candidates

    @staticmethod
    def _has_identifier(candidates: IdentifierCandidates) -> bool:
        return bool(
            candidates.order_id
            or candidates.out_trade_no
            or candidates.team_id
            or candidates.user_id
            or candidates.untyped
        )

    @staticmethod
    def _is_user_only(candidates: IdentifierCandidates) -> bool:
        return bool(
            candidates.user_id
            and not candidates.order_id
            and not candidates.out_trade_no
            and not candidates.team_id
            and not candidates.untyped
        )

    async def _safe(
        self,
        label: str,
        awaitable: Awaitable[T],
        missing: list[str],
        default: T,
    ) -> T:
        try:
            return await awaitable
        except ToolUnavailable as exc:
            missing.append(f"{label}: {exc.reason}")
            return default
        except TimeoutError:
            missing.append(f"{label}: timeout")
            return default

    async def _diagnose_user_candidates(
        self, user_id: str, request_id: str, now: datetime
    ) -> DiagnosisResult:
        missing: list[str] = []
        orders = await self._safe(
            "mall_mysql.pay_order",
            self.tools.query_pay_orders_by_user(
                user_id, limit=self.settings.USER_ORDER_CANDIDATE_LIMIT
            ),
            missing,
            [],
        )
        candidate_orders = [
            CandidateOrder(
                order_id=order.order_id,
                status=order.status,
                product_name=order.product_name,
                pay_amount=order.pay_amount,
                order_time=order.order_time,
            )
            for order in orders
        ]
        if not orders and missing:
            code = "DATA_SOURCE_UNAVAILABLE"
            conclusion = "商城订单数据源不可用"
            cause = "无法根据 userId 查询候选订单。"
            outcome = DiagnosisOutcome.PARTIAL
            confidence = Confidence.LOW
        elif not orders:
            code = "ORDER_NOT_FOUND"
            conclusion = "该用户没有可诊断的订单"
            cause = "商城 pay_order 中没有找到这个 userId。"
            outcome = DiagnosisOutcome.NOT_FOUND
            confidence = Confidence.HIGH
        else:
            code = "MULTIPLE_ORDERS"
            conclusion = "需要选择一笔具体订单"
            cause = "userId 可能对应多笔订单，Agent 不会自动选择最新一笔。"
            outcome = DiagnosisOutcome.NEEDS_SELECTION
            confidence = Confidence.HIGH

        return await self._finish(
            self._result(
                request_id=request_id,
                now=now,
                outcome=outcome,
                stage=CurrentStage.IDENTITY,
                code=code,
                conclusion=conclusion,
                cause=cause,
                confidence=confidence,
                identity=ResolvedIdentity(user_id=user_id),
                missing=missing,
                candidates=candidate_orders,
                recommendations=[
                    self._action("提供候选列表中的 orderId", "单笔订单才能继续查询拼团和通知链")
                ]
                if orders
                else [],
            )
        )

    async def _collect_snapshot(
        self, candidates: IdentifierCandidates
    ) -> DiagnosticSnapshot:
        snapshot = DiagnosticSnapshot(
            identity=ResolvedIdentity(
                order_id=candidates.order_id,
                out_trade_no=candidates.out_trade_no,
                team_id=candidates.team_id,
                user_id=candidates.user_id,
            )
        )
        lookup_values = list(
            dict.fromkeys(
                value
                for value in (
                    candidates.order_id,
                    candidates.out_trade_no,
                    *candidates.untyped,
                )
                if value
            )
        )
        targeted_items: list[GroupBuyOrderItemRecord] = []

        for value in lookup_values:
            pay_order = await self._safe(
                "mall_mysql.pay_order",
                self.tools.query_pay_order(value),
                snapshot.missing,
                None,
            )
            if pay_order:
                snapshot.pay_orders.append(pay_order)

            out_items = await self._safe(
                "market_mysql.group_buy_order_list",
                self.tools.query_group_buy_order_items(out_trade_no=value, limit=10),
                snapshot.missing,
                [],
            )
            internal_items = await self._safe(
                "market_mysql.group_buy_order_list",
                self.tools.query_group_buy_order_items(internal_order_id=value, limit=10),
                snapshot.missing,
                [],
            )
            targeted_items.extend(out_items)
            targeted_items.extend(internal_items)

        possible_team_ids = {item.team_id for item in targeted_items}
        if candidates.team_id:
            possible_team_ids.add(candidates.team_id)
        if not lookup_values:
            possible_team_ids.update(candidates.untyped)
        elif not possible_team_ids and candidates.untyped:
            possible_team_ids.update(candidates.untyped)

        # An untyped token may itself be a team id. Probe it only through the fixed team query.
        for value in candidates.untyped:
            if value in lookup_values and value not in possible_team_ids:
                team_probe = await self._safe(
                    "market_mysql.group_buy_order",
                    self.tools.query_group_buy_order(value),
                    snapshot.missing,
                    None,
                )
                if team_probe:
                    snapshot.team = team_probe
                    possible_team_ids.add(value)

        if candidates.team_id and targeted_items:
            wrong_teams = {item.team_id for item in targeted_items if item.team_id != candidates.team_id}
            if wrong_teams:
                snapshot.conflict = (
                    f"teamId={candidates.team_id}，但订单记录属于 {sorted(wrong_teams)}。"
                )

        if len(possible_team_ids) > 1 and not snapshot.conflict:
            snapshot.conflict = f"输入标识解析到了多个 teamId：{sorted(possible_team_ids)}。"

        team_id = next(iter(possible_team_ids), None)
        if team_id:
            snapshot.identity.team_id = team_id
            if snapshot.team is None or snapshot.team.team_id != team_id:
                snapshot.team = await self._safe(
                    "market_mysql.group_buy_order",
                    self.tools.query_group_buy_order(team_id),
                    snapshot.missing,
                    None,
                )
            snapshot.items = await self._safe(
                "market_mysql.group_buy_order_list",
                self.tools.query_group_buy_order_items(
                    team_id=team_id, limit=self.settings.TEAM_ORDER_LIMIT
                ),
                snapshot.missing,
                [],
            )
            snapshot.tasks = await self._safe(
                "market_mysql.notify_task",
                self.tools.query_notify_tasks(team_id),
                snapshot.missing,
                [],
            )
        else:
            snapshot.items = self._deduplicate_items(targeted_items)

        snapshot.selected_item = self._select_item(targeted_items, candidates)
        if snapshot.selected_item:
            snapshot.identity.out_trade_no = snapshot.selected_item.out_trade_no
            snapshot.identity.internal_order_id = snapshot.selected_item.order_id
            snapshot.identity.team_id = snapshot.selected_item.team_id
            snapshot.identity.user_id = snapshot.identity.user_id or snapshot.selected_item.user_id

        # Team-level queries also need mall-side states. Query each distinct external order once.
        known_pay_ids = {order.order_id for order in snapshot.pay_orders}
        for item in snapshot.items:
            if item.out_trade_no in known_pay_ids:
                continue
            pay_order = await self._safe(
                "mall_mysql.pay_order",
                self.tools.query_pay_order(item.out_trade_no),
                snapshot.missing,
                None,
            )
            if pay_order:
                snapshot.pay_orders.append(pay_order)
                known_pay_ids.add(pay_order.order_id)

        snapshot.pay_orders = self._deduplicate_pay_orders(snapshot.pay_orders)
        if len(snapshot.pay_orders) == 1:
            pay_order = snapshot.pay_orders[0]
            snapshot.identity.order_id = pay_order.order_id
            snapshot.identity.user_id = snapshot.identity.user_id or pay_order.user_id

        self._validate_identity(candidates, targeted_items, snapshot)
        if snapshot.pay_orders or snapshot.items or snapshot.team:
            await self._collect_operational_health(snapshot)
        snapshot.missing = list(dict.fromkeys(snapshot.missing))
        return snapshot

    async def _collect_operational_health(self, snapshot: DiagnosticSnapshot) -> None:
        for queue_name in (
            self.settings.TEAM_SUCCESS_QUEUE,
            self.settings.TEAM_REFUND_QUEUE,
        ):
            queue = await self._safe(
                f"rabbitmq.{queue_name}",
                self.tools.query_queue_health(queue_name),
                snapshot.missing,
                None,
            )
            if queue:
                snapshot.queues.append(queue)
        for service_name in ("group-buy-market", "s-pay-mall"):
            service = await self._safe(
                f"service_health.{service_name}",
                self.tools.query_service_health(service_name),
                snapshot.missing,
                None,
            )
            if service:
                snapshot.services.append(service)

    @staticmethod
    def _deduplicate_items(
        items: list[GroupBuyOrderItemRecord],
    ) -> list[GroupBuyOrderItemRecord]:
        values: dict[tuple[str, str, str], GroupBuyOrderItemRecord] = {}
        for item in items:
            values[(item.team_id, item.order_id, item.out_trade_no)] = item
        return list(values.values())

    @staticmethod
    def _deduplicate_pay_orders(orders: list[PayOrderRecord]) -> list[PayOrderRecord]:
        return list({order.order_id: order for order in orders}.values())

    @staticmethod
    def _select_item(
        items: list[GroupBuyOrderItemRecord], candidates: IdentifierCandidates
    ) -> GroupBuyOrderItemRecord | None:
        unique = DiagnosisService._deduplicate_items(items)
        for item in unique:
            if candidates.out_trade_no and item.out_trade_no == candidates.out_trade_no:
                return item
            if candidates.order_id and (
                item.out_trade_no == candidates.order_id or item.order_id == candidates.order_id
            ):
                return item
        return unique[0] if len(unique) == 1 else None

    @staticmethod
    def _validate_identity(
        candidates: IdentifierCandidates,
        targeted_items: list[GroupBuyOrderItemRecord],
        snapshot: DiagnosticSnapshot,
    ) -> None:
        if snapshot.conflict:
            return
        if candidates.user_id:
            found_users = {order.user_id for order in snapshot.pay_orders}
            found_users.update(item.user_id for item in targeted_items)
            if found_users and candidates.user_id not in found_users:
                snapshot.conflict = (
                    f"userId={candidates.user_id}，但订单记录属于 {sorted(found_users)}。"
                )
                return
        if candidates.order_id and candidates.out_trade_no:
            same_business = candidates.order_id == candidates.out_trade_no or any(
                item.order_id == candidates.order_id
                and item.out_trade_no == candidates.out_trade_no
                for item in targeted_items
            )
            if not same_business:
                snapshot.conflict = "orderId 与 outTradeNo 没有解析到同一条拼团子单。"

    def _evaluate(
        self, snapshot: DiagnosticSnapshot, request_id: str, now: datetime
    ) -> DiagnosisResult:
        pay = snapshot.pay_order
        item = snapshot.selected_item
        team = snapshot.team
        evidence = self._base_evidence(snapshot, now)
        outcome = DiagnosisOutcome.PARTIAL if snapshot.missing else DiagnosisOutcome.DIAGNOSED
        confidence = Confidence.MEDIUM if snapshot.missing else Confidence.HIGH

        if pay and pay.market_type not in (None, 1):
            return self._result(
                request_id=request_id,
                now=now,
                outcome=outcome,
                stage=CurrentStage.PAYMENT,
                code="NON_GROUP_BUY_ORDER",
                conclusion="这不是拼团营销订单",
                cause=f"pay_order.market_type={pay.market_type}，不应套用拼团故障链。",
                confidence=confidence,
                snapshot=snapshot,
                evidence=evidence,
                recommendations=[
                    self._action("按普通商城订单链路排查", "该订单没有拼团营销标记")
                ],
            )

        count_problem = self._count_inconsistency(snapshot)
        if count_problem:
            return self._result(
                request_id=request_id,
                now=now,
                outcome=outcome,
                stage=CurrentStage.GROUP_BUY,
                code="GROUP_COUNT_INCONSISTENT",
                conclusion="拼团主单和子单计数不一致",
                cause=count_problem,
                confidence=confidence,
                snapshot=snapshot,
                evidence=evidence,
                recommendations=[
                    self._action("核对子单更新和主单计数日志", "先确认是否存在并发更新或退单补偿异常")
                ],
            )

        refund_tasks = self._matching_refund_tasks(snapshot)
        refund_started = bool(
            refund_tasks
            or (item and item.status == 2)
            or (pay and pay.status == "WAIT_REFUND")
        )
        if refund_started:
            return self._evaluate_refund(
                snapshot, refund_tasks, request_id, now, evidence, outcome, confidence
            )

        if pay and pay.status == "CLOSE" and not self._team_is_expired(team, now):
            return self._result(
                request_id=request_id,
                now=now,
                outcome=outcome,
                stage=CurrentStage.COMPLETED,
                code="ORDER_CLOSED",
                conclusion="订单已经关闭",
                cause="商城订单状态为 CLOSE，且没有查到明确退款任务证据。",
                confidence=confidence,
                snapshot=snapshot,
                evidence=evidence,
                recommendations=[
                    self._action("核对关单原因", "确认是未支付超时关单还是其他人工流程", "LOW")
                ],
            )

        if team and team.status == 0 and team.complete_count >= team.target_count:
            return self._result(
                request_id=request_id,
                now=now,
                outcome=outcome,
                stage=CurrentStage.GROUP_BUY,
                code="GROUP_COMPLETION_STUCK",
                conclusion="人数已经满足，但队伍没有变成已成团",
                cause=(
                    f"complete_count={team.complete_count} 已达到 target_count={team.target_count}，"
                    "group_buy_order.status 仍为 0。"
                ),
                confidence=confidence,
                snapshot=snapshot,
                evidence=evidence,
                recommendations=[
                    self._action("检查最后一笔结算事务", "重点查看主单状态更新和事务回滚日志")
                ],
            )

        if team and team.status in (1, 3):
            return self._evaluate_notification(
                snapshot, request_id, now, evidence, outcome, confidence
            )

        if pay and pay.status in ("CREATE", "PAY_WAIT"):
            timestamp = pay.update_time or pay.create_time or pay.order_time
            age = self._age_seconds(timestamp, now)
            if age is not None and age >= self.settings.PAYMENT_STUCK_SECONDS:
                code = "PAYMENT_CREATION_STUCK" if pay.status == "CREATE" else "PAYMENT_CALLBACK_STUCK"
                conclusion = (
                    "支付单创建流程长时间未完成"
                    if pay.status == "CREATE"
                    else "订单长时间等待支付或支付回调"
                )
                cause = (
                    f"pay_order.status={pay.status} 已持续约 {int(age // 60)} 分钟。"
                )
                actions = [
                    self._action(
                        "检查支付宝回调、主动查单和超时关单任务",
                        "仅凭数据库无法区分用户未支付和回调未到达",
                    )
                ]
            else:
                code = "PAYMENT_PENDING"
                conclusion = "订单正在等待支付"
                cause = f"pay_order.status={pay.status}，尚未超过等待阈值。"
                actions = [
                    self._action("继续观察支付状态", "当前仍在正常支付等待窗口", "LOW")
                ]
            return self._result(
                request_id=request_id,
                now=now,
                outcome=outcome,
                stage=CurrentStage.PAYMENT,
                code=code,
                conclusion=conclusion,
                cause=cause,
                confidence=confidence,
                snapshot=snapshot,
                evidence=evidence,
                recommendations=actions,
            )

        if pay and pay.status == "PAY_SUCCESS" and item and item.status == 0:
            timestamp = pay.update_time or pay.pay_time
            age = self._age_seconds(timestamp, now)
            stuck = age is not None and age >= self.settings.SETTLEMENT_STUCK_SECONDS
            return self._result(
                request_id=request_id,
                now=now,
                outcome=outcome,
                stage=CurrentStage.GROUP_BUY,
                code="MARKET_SETTLEMENT_STUCK" if stuck else "MARKET_SETTLEMENT_PROCESSING",
                conclusion=(
                    "支付成功，但拼团结算没有推进"
                    if stuck
                    else "支付成功，拼团结算正在处理"
                ),
                cause=(
                    "商城订单已是 PAY_SUCCESS，拼团子单仍为初始锁定状态 0。"
                    + (f" 已持续约 {int(age or 0)} 秒。" if age is not None else "")
                ),
                confidence=confidence,
                snapshot=snapshot,
                evidence=evidence,
                recommendations=[
                    self._action(
                        "检查商城调用 settlement_market_pay_order 的日志",
                        "支付状态已推进，但拼团子单没有完成结算",
                    )
                ],
            )

        if team and team.status == 0:
            expired = self._team_is_expired(team, now)
            if expired:
                code = "GROUP_EXPIRED"
                conclusion = "拼团已过有效期，等待或缺少退单处理"
                cause = "group_buy_order 仍为拼单中，但 valid_end_time 已经过期。"
                actions = [
                    self._action("检查 TimeoutRefundJob 和退款通知任务", "过期队伍应进入退单补偿链")
                ]
            else:
                code = "GROUP_WAITING_MEMBERS"
                conclusion = "支付结算已完成，当前正常等待其他成员"
                cause = (
                    f"队伍目标 {team.target_count} 人，当前完成 {team.complete_count} 人，"
                    "仍在有效期内。"
                )
                actions = [
                    self._action("继续等待成团或到期退款", "当前人数尚未达到目标", "LOW")
                ]
            return self._result(
                request_id=request_id,
                now=now,
                outcome=outcome,
                stage=CurrentStage.GROUP_BUY,
                code=code,
                conclusion=conclusion,
                cause=cause,
                confidence=confidence,
                snapshot=snapshot,
                evidence=evidence,
                recommendations=actions,
            )

        if pay and pay.status in ("MARKET", "DEAL_DONE"):
            return self._completed_result(snapshot, request_id, now, evidence, outcome, confidence)

        code = "GROUP_DATA_MISSING" if pay and pay.market_type == 1 else "DIAGNOSIS_INCOMPLETE"
        return self._result(
            request_id=request_id,
            now=now,
            outcome=DiagnosisOutcome.PARTIAL,
            stage=CurrentStage.UNKNOWN,
            code=code,
            conclusion="现有证据不足以确定卡点",
            cause="核心记录存在，但缺少能把状态链完整关联起来的数据。",
            confidence=Confidence.LOW,
            snapshot=snapshot,
            evidence=evidence,
            recommendations=[
                self._action("补齐缺失数据源后重新诊断", "不能用推测替代订单证据")
            ],
        )

    def _evaluate_notification(
        self,
        snapshot: DiagnosticSnapshot,
        request_id: str,
        now: datetime,
        evidence: list[Evidence],
        outcome: DiagnosisOutcome,
        confidence: Confidence,
    ) -> DiagnosisResult:
        pay = snapshot.pay_order
        if pay and pay.status in ("MARKET", "DEAL_DONE"):
            return self._completed_result(snapshot, request_id, now, evidence, outcome, confidence)

        settlement_tasks = [
            task for task in snapshot.tasks if task.notify_category == "trade_settlement"
        ]
        if not settlement_tasks:
            return self._result(
                request_id=request_id,
                now=now,
                outcome=outcome,
                stage=CurrentStage.NOTIFICATION,
                code="NOTIFY_TASK_MISSING",
                conclusion="队伍已成团，但没有成团通知任务",
                cause="group_buy_order 已完成，notify_task 中没有 trade_settlement 记录。",
                confidence=confidence,
                snapshot=snapshot,
                evidence=evidence,
                recommendations=[
                    self._action("检查最后一笔结算事务和 notify_task 插入日志", "成团与写通知任务本应在同一事务")
                ],
            )

        task = self._latest_task(settlement_tasks)
        evidence.append(self._task_evidence(task, now))
        if task.notify_status == 3:
            code, conclusion = "NOTIFY_FAILED", "成团通知重试已经失败"
            cause = f"notify_status=3，累计执行 {task.notify_count} 次。"
            action = self._action("检查商城消费者和通知发送日志", "确认根因和幂等性后再由人工决定是否补偿")
        elif task.notify_status == 2:
            code, conclusion = "NOTIFY_RETRYING", "成团通知正在等待重试"
            cause = f"notify_status=2，已经执行 {task.notify_count} 次。"
            action = self._action("检查最近一次通知失败日志", "任务仍有补偿机会，但应先确认失败原因")
        elif task.notify_status == 0:
            age = self._age_seconds(task.update_time or task.create_time, now)
            stuck = age is not None and age >= self.settings.NOTIFY_STUCK_SECONDS
            code = "NOTIFY_PENDING_STUCK" if stuck else "NOTIFY_PENDING"
            conclusion = "成团通知长时间未执行" if stuck else "成团通知等待首次执行"
            cause = "notify_status=0" + (
                f"，已等待约 {int(age // 60)} 分钟。" if age is not None else "。"
            )
            action = self._action(
                "检查即时通知线程和 GroupBuyNotifyJob",
                "通知任务已经落库但尚未成功执行",
            )
        elif task.notify_status == 1:
            age = self._age_seconds(task.update_time or task.create_time, now)
            stuck = pay is not None and age is not None and age >= self.settings.NOTIFY_STUCK_SECONDS
            if stuck:
                code, conclusion = "DOWNSTREAM_CONSUME_STUCK", "通知已发送，但商城状态没有推进"
                cause = (
                    f"notify_status=1，但 pay_order.status={pay.status}，商城仍未进入 MARKET。"
                )
                action = self._action("检查商城 TeamSuccessTopicListener 日志", "MQ 发送成功不等于消费者业务处理成功")
            else:
                code, conclusion = "DOWNSTREAM_PROCESSING", "成团通知已发送，等待商城处理"
                cause = "notify_status=1，当前还没有足够时间证据判定下游卡住。"
                action = self._action("短暂观察商城订单是否进入 MARKET", "通知发送后下游状态可能有短暂延迟", "LOW")
        else:
            code, conclusion = "NOTIFY_STATE_UNKNOWN", "通知任务状态无法识别"
            cause = f"notify_status={task.notify_status} 不在 0/1/2/3 范围内。"
            action = self._action("核对 notify_task 数据", "未知状态无法套用既定状态机")

        return self._result(
            request_id=request_id,
            now=now,
            outcome=outcome,
            stage=CurrentStage.NOTIFICATION,
            code=code,
            conclusion=conclusion,
            cause=cause,
            confidence=confidence,
            snapshot=snapshot,
            evidence=evidence,
            recommendations=[action],
        )

    def _evaluate_refund(
        self,
        snapshot: DiagnosticSnapshot,
        refund_tasks: list[NotifyTaskRecord],
        request_id: str,
        now: datetime,
        evidence: list[Evidence],
        outcome: DiagnosisOutcome,
        confidence: Confidence,
    ) -> DiagnosisResult:
        pay = snapshot.pay_order
        if pay and pay.status == "CLOSE":
            code, conclusion = "REFUND_COMPLETED", "退款或退单已经完成"
            cause = "商城订单已进入 CLOSE，并且存在拼团退单证据。"
            actions = [self._action("无需补偿，保留记录备查", "当前状态链已经闭环", "LOW")]
        elif not refund_tasks:
            code, conclusion = "REFUND_NOTIFY_MISSING", "退单已经开始，但没有退款通知任务"
            cause = "子单已退或商城进入 WAIT_REFUND，notify_task 中没有匹配退款任务。"
            actions = [
                self._action("检查拼团退款事务和 notify_task 插入日志", "退单与写退款通知任务应保持一致")
            ]
        else:
            task = self._latest_task(refund_tasks)
            evidence.append(self._task_evidence(task, now))
            if task.notify_status == 3:
                code, conclusion = "REFUND_NOTIFY_FAILED", "退款通知重试已经失败"
                cause = f"退款 notify_status=3，累计执行 {task.notify_count} 次。"
                actions = [
                    self._action("检查退款 MQ 发送和商城退款消费者日志", "先确认失败点，避免重复退款")
                ]
            elif task.notify_status == 2:
                code, conclusion = "REFUND_NOTIFY_RETRYING", "退款通知正在等待重试"
                cause = f"退款 notify_status=2，已经执行 {task.notify_count} 次。"
                actions = [
                    self._action("检查最近一次退款通知失败日志", "任务仍在补偿队列中")
                ]
            elif task.notify_status == 0:
                age = self._age_seconds(task.update_time or task.create_time, now)
                stuck = age is not None and age >= self.settings.NOTIFY_STUCK_SECONDS
                code = "REFUND_NOTIFY_PENDING_STUCK" if stuck else "REFUND_NOTIFY_PENDING"
                conclusion = "退款通知长时间未执行" if stuck else "退款通知等待执行"
                cause = "退款 notify_status=0，尚未发送成功。"
                actions = [
                    self._action("检查退款即时通知和定时补偿任务", "退款任务已落库但没有完成发送")
                ]
            elif task.notify_status == 1:
                age = self._age_seconds(task.update_time or task.create_time, now)
                stuck = (
                    pay is not None
                    and pay.status in ("WAIT_REFUND", "PAY_SUCCESS")
                    and age is not None
                    and age >= self.settings.NOTIFY_STUCK_SECONDS
                )
                if stuck:
                    code, conclusion = "REFUND_DOWNSTREAM_STUCK", "退款通知已发送，但商城退款没有完成"
                    cause = (
                        f"退款 notify_status=1，但 pay_order.status={pay.status}。"
                        "现有数据无法继续区分 MQ 消费和支付宝退款失败。"
                    )
                    actions = [
                        self._action("检查 RefundSuccessTopicListener 和支付宝退款日志", "确认是否消费失败或支付宝返回失败，严禁盲目重复退款")
                    ]
                else:
                    code, conclusion = "REFUND_PROCESSING", "退款通知已发送，等待商城完成退款"
                    cause = "notify_status=1，但尚未达到下游卡住阈值。"
                    actions = [
                        self._action("继续观察订单是否进入 CLOSE", "当前仍在正常退款处理窗口", "LOW")
                    ]
            else:
                code, conclusion = "REFUND_STATE_UNKNOWN", "退款通知状态无法识别"
                cause = f"notify_status={task.notify_status} 不在 0/1/2/3 范围内。"
                actions = [self._action("核对 notify_task 数据", "未知状态无法套用退款状态机")]

        return self._result(
            request_id=request_id,
            now=now,
            outcome=outcome,
            stage=CurrentStage.REFUND,
            code=code,
            conclusion=conclusion,
            cause=cause,
            confidence=confidence,
            snapshot=snapshot,
            evidence=evidence,
            recommendations=actions,
        )

    def _completed_result(
        self,
        snapshot: DiagnosticSnapshot,
        request_id: str,
        now: datetime,
        evidence: list[Evidence],
        outcome: DiagnosisOutcome,
        confidence: Confidence,
    ) -> DiagnosisResult:
        pay = snapshot.pay_order
        return self._result(
            request_id=request_id,
            now=now,
            outcome=outcome,
            stage=CurrentStage.COMPLETED,
            code="ORDER_COMPLETED",
            conclusion="拼团通知已经被商城处理",
            cause=f"pay_order.status={pay.status if pay else 'UNKNOWN'}，交易已越过成团通知阶段。",
            confidence=confidence,
            snapshot=snapshot,
            evidence=evidence,
            recommendations=[
                self._action("无需执行故障补偿", "当前订单状态链已正常推进", "LOW")
            ],
        )

    @staticmethod
    def _matching_refund_tasks(snapshot: DiagnosticSnapshot) -> list[NotifyTaskRecord]:
        refund_tasks = [task for task in snapshot.tasks if "refund" in task.notify_category]
        item = snapshot.selected_item
        pay = snapshot.pay_order
        if not item and not pay:
            return refund_tasks
        identifiers = {
            value
            for value in (
                item.order_id if item else None,
                item.out_trade_no if item else None,
                pay.order_id if pay else None,
            )
            if value
        }
        matched: list[NotifyTaskRecord] = []
        for task in refund_tasks:
            parameters = task.parameters()
            task_identifiers = {
                str(value)
                for key, value in parameters.items()
                if key in ("orderId", "outTradeNo") and value is not None
            }
            if not task_identifiers or identifiers.intersection(task_identifiers):
                matched.append(task)
        return matched

    @staticmethod
    def _latest_task(tasks: list[NotifyTaskRecord]) -> NotifyTaskRecord:
        def timestamp(task: NotifyTaskRecord) -> float:
            value = task.update_time or task.create_time
            if value is None:
                return float("-inf")
            if value.tzinfo is None:
                value = value.replace(tzinfo=datetime.now().astimezone().tzinfo)
            return value.timestamp()

        return max(
            tasks,
            key=lambda task: (timestamp(task), task.id or 0),
        )

    @staticmethod
    def _count_inconsistency(snapshot: DiagnosticSnapshot) -> str | None:
        team = snapshot.team
        if not team or not snapshot.items:
            return None
        if not (0 <= team.complete_count <= team.lock_count <= team.target_count):
            return (
                f"主单计数不满足 0 <= complete_count({team.complete_count}) <= "
                f"lock_count({team.lock_count}) <= target_count({team.target_count})。"
            )
        active_count = sum(item.status in (0, 1) for item in snapshot.items)
        completed_count = sum(item.status == 1 for item in snapshot.items)
        if active_count != team.lock_count:
            return f"有效子单数={active_count}，但主单 lock_count={team.lock_count}。"
        if completed_count != team.complete_count:
            return f"完成子单数={completed_count}，但主单 complete_count={team.complete_count}。"
        return None

    @staticmethod
    def _age_seconds(timestamp: datetime | None, now: datetime) -> float | None:
        if timestamp is None:
            return None
        if timestamp.tzinfo is None:
            local_timezone = datetime.now().astimezone().tzinfo
            timestamp = timestamp.replace(tzinfo=local_timezone)
        return (now - timestamp.astimezone(timezone.utc)).total_seconds()

    @staticmethod
    def _team_is_expired(team: GroupBuyOrderRecord | None, now: datetime) -> bool:
        return bool(
            team
            and team.status == 0
            and team.valid_end_time
            and DiagnosisService._age_seconds(team.valid_end_time, now) >= 0
        )

    @staticmethod
    def _action(
        action: str, reason: str, priority: str = "HIGH"
    ) -> RecommendedAction:
        return RecommendedAction(
            priority=priority,  # type: ignore[arg-type]
            action=action,
            reason=reason,
            manual_required=True,
        )

    @staticmethod
    def _task_evidence(task: NotifyTaskRecord, now: datetime) -> Evidence:
        return Evidence(
            source="market_mysql",
            record="notify_task",
            field="notify_status/notify_count",
            value=f"{task.notify_status}/{task.notify_count}",
            meaning=f"{task.notify_category} 通知任务的当前执行状态和次数",
            observed_at=now,
        )

    @staticmethod
    def _base_evidence(snapshot: DiagnosticSnapshot, now: datetime) -> list[Evidence]:
        evidence: list[Evidence] = []
        pay = snapshot.pay_order
        if pay:
            evidence.extend(
                [
                    Evidence(
                        source="mall_mysql",
                        record="pay_order",
                        field="status",
                        value=pay.status,
                        meaning="商城订单当前状态",
                        observed_at=now,
                    ),
                    Evidence(
                        source="mall_mysql",
                        record="pay_order",
                        field="market_type",
                        value=pay.market_type,
                        meaning="1 表示拼团营销订单",
                        observed_at=now,
                    ),
                ]
            )
        if snapshot.selected_item:
            evidence.append(
                Evidence(
                    source="market_mysql",
                    record="group_buy_order_list",
                    field="status",
                    value=snapshot.selected_item.status,
                    meaning="0初始锁定、1结算完成、2退单",
                    observed_at=now,
                )
            )
        if snapshot.team:
            evidence.extend(
                [
                    Evidence(
                        source="market_mysql",
                        record="group_buy_order",
                        field="status",
                        value=snapshot.team.status,
                        meaning="0拼单中、1完成、2失败、3完成后含退单",
                        observed_at=now,
                    ),
                    Evidence(
                        source="market_mysql",
                        record="group_buy_order",
                        field="target/lock/complete",
                        value=(
                            f"{snapshot.team.target_count}/"
                            f"{snapshot.team.lock_count}/"
                            f"{snapshot.team.complete_count}"
                        ),
                        meaning="目标人数、锁单人数、完成人数",
                        observed_at=now,
                    ),
                ]
            )
        for queue in snapshot.queues:
            evidence.append(
                Evidence(
                    source="rabbitmq",
                    record=queue.queue_name,
                    field="state/consumers/ready/unacked",
                    value=f"{queue.state}/{queue.consumers}/{queue.messages_ready}/{queue.messages_unacknowledged}",
                    meaning="队列当前健康快照，不代表单条历史消息轨迹",
                    observed_at=now,
                )
            )
        for service in snapshot.services:
            evidence.append(
                Evidence(
                    source="service_health",
                    record=service.service_name,
                    field="healthy",
                    value=service.healthy,
                    meaning="Java 服务健康端点当前状态",
                    observed_at=now,
                )
            )
        return evidence

    def _result(
        self,
        *,
        request_id: str,
        now: datetime,
        outcome: DiagnosisOutcome,
        stage: CurrentStage,
        code: str,
        conclusion: str,
        cause: str,
        confidence: Confidence,
        identity: ResolvedIdentity | None = None,
        snapshot: DiagnosticSnapshot | None = None,
        evidence: list[Evidence] | None = None,
        recommendations: list[RecommendedAction] | None = None,
        missing: list[str] | None = None,
        candidates: list[CandidateOrder] | None = None,
    ) -> DiagnosisResult:
        return DiagnosisResult(
            request_id=request_id,
            diagnosed_at=now,
            outcome=outcome,
            resolved_identity=identity
            or (snapshot.identity if snapshot else ResolvedIdentity()),
            current_stage=stage,
            diagnosis_code=code,
            conclusion=conclusion,
            direct_cause=cause,
            evidence=evidence or [],
            recommendations=recommendations or [],
            confidence=confidence,
            missing_evidence=missing
            if missing is not None
            else (snapshot.missing if snapshot else []),
            candidate_orders=candidates or [],
        )

    async def _finish(self, result: DiagnosisResult) -> DiagnosisResult:
        result.rendered_message = (
            await self.llm.explain(result)
            if _LEGACY_EXPLANATION_ENABLED.get()
            else render_diagnosis_template(result)
        )
        return result
