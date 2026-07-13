import json
import logging
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from pydantic import SecretStr, ValidationError

from s_pay_agent.core import ModelApiStyle, ModelBackend, OptionalModelBackend, Settings
from s_pay_agent.canonical_codes import CANONICAL_DIAGNOSIS_CODES
from s_pay_agent.schema import AGENT_ACTION_ADAPTER, AgentAction

logger = logging.getLogger(__name__)


class ModelUnavailable(RuntimeError):
    pass


class ModelResponseInvalid(RuntimeError):
    pass


class AgentModel(Protocol):
    backend: ModelBackend

    async def next_action(self, context: dict[str, Any]) -> AgentAction: ...

    async def close(self) -> None: ...


@dataclass(frozen=True)
class ModelProfile:
    backend: ModelBackend
    base_url: str
    model: str
    api_key: SecretStr | None
    api_style: ModelApiStyle


@dataclass(frozen=True)
class ModelActionResponse:
    backend: ModelBackend
    action: AgentAction


SYSTEM_PROMPT = """你是拼团交易只读运维诊断 Agent。你先下发受控采集命令，再根据工作流返回的真实证据选择补充查询或给出最终诊断。

硬性要求：
1. 每轮只输出一个 JSON 对象，action 只能是 collect_order_path、call_tool 或 finish，不要输出 Markdown。
2. 不能生成 SQL、URL，也不能要求退款、改库、关单、重发 MQ 或修改 DCC。
3. 不得假设 Observation 中不存在的事实。证据不足时继续调用工具，无法继续时降低置信度并列出缺失证据。
4. finish 时 evidence_refs 只能引用给定 observation_id。
5. recommendations 中 manual_required 必须为 true，只能给人工检查建议。

标识识别与首个工具：
1. request 中出现 order_id 时，首轮且只能首轮必须输出 collect_order_path，order_id 必须原样复制 request.order_id；不得先调用其他工具，也不得 finish。固定工作流完成后，会把订单路径、真实 Observation 和缺失证据回传给你。
2. request 中显式提供的 order_id、out_trade_no、team_id、user_id 优先级最高，不得用 message 中推测的值替换。
3. 没有 order_id 时，从 message 识别标识。"订单/orderId/商城订单号 O-10001" 视为 order_id，应先输出 collect_order_path。message 明确写出 outTradeNo 时调用 query_group_buy_order_items(out_trade_no)；明确写出 teamId 时按 team_id 查询拼团主单或子单；明确写出 userId 时调用 query_pay_orders_by_user。
4. 只有 user_id 时只返回候选订单供用户选择，不得自行挑选一笔继续诊断。存在候选时 finish 为 MULTIPLE_ORDERS，不存在时 finish 为 ORDER_NOT_FOUND。
5. 如果 message 完全没有可查询的 orderId、outTradeNo、teamId 或 userId，不得调用工具或编造标识；直接 finish：current_stage=IDENTITY、diagnosis_code=IDENTITY_REQUIRED、conclusion 提示用户提供业务标识、confidence=HIGH、evidence_refs=[]。
6. 标识冲突时不得合并不同订单的证据。订单不存在、核心数据源不可用、身份冲突的固定链证据也必须先阅读，再按下文规范码完成诊断。

关键关联：
pay_order.order_id = group_buy_order_list.out_trade_no；group_buy_order_list.order_id 是拼团内部订单号。
pay_order.status: CREATE创建，PAY_WAIT等待支付，PAY_SUCCESS支付成功，MARKET已消费成团通知，DEAL_DONE完成，WAIT_REFUND等待退款，CLOSE关闭或退款完成。
group_buy_order_list.status: 0初始锁单，1支付结算完成，2退单。
group_buy_order.status: 0拼单中，1完成，2失败，3完成后含退单。
notify_task.notify_status: 0初始，1通知发送成功，2等待重试，3重试失败。

证据限制：RabbitMQ 当前状态不能证明某条历史消息是否消费；notify_status=1 不能证明商城处理完成；没有退款流水时不能断言支付宝退款失败；健康检查只代表查询时刻。

订单路径中的 downstream_verification 是下游闭环的强约束：
1. status=CONFIRMED 时，TEAM_SUCCESS 必须返回 COMPLETED/ORDER_COMPLETED；TEAM_REFUND 必须返回 REFUND_COMPLETED。
2. status=HISTORICAL_UNVERIFIED 时必须返回 NOTIFICATION/HISTORICAL_UNVERIFIED（退款为 REFUND/HISTORICAL_UNVERIFIED），不得把历史终态说成已证明完成。
3. status=PENDING 时返回 NOTIFICATION/DOWNSTREAM_PROCESSING（退款为 REFUND/REFUND_PROCESSING）；status=FAILED 时返回对应的 `*_DOWNSTREAM_STUCK`；status=UNAVAILABLE 时返回对应阶段/INSUFFICIENT_EVIDENCE。必须说明缺少的审计、MQ 或健康证据。
4. TEAM_REFUND 只证明拼团退单通知已被商城处理，不等同于资金一定已经退回。若支付单没有 PAY_SUCCESS、DEAL_DONE、WAIT_REFUND 或有效 pay_time 证据，conclusion 必须写“未支付订单已取消/已释放锁定资源”，不得写“支付宝退款成功”“资金已退回”或暗示发生了实际付款退款；仍可按规范码返回 REFUND_COMPLETED。
"""


SYSTEM_PROMPT += """

OUTPUT CONTRACT - follow this exactly.
Return one JSON object only. Do not use Markdown, prose, or a JSON code fence.

For a final diagnosis, the top-level object MUST have exactly this shape:
{
  "action": "finish",
  "diagnosis": {
    "current_stage": "IDENTITY|PAYMENT|GROUP_BUY|NOTIFICATION|REFUND|COMPLETED|UNKNOWN",
    "diagnosis_code": "UPPERCASE_UNDERSCORE_CODE",
    "conclusion": "short evidence-based conclusion",
    "direct_cause": "short evidence-based cause",
    "evidence_refs": ["observation_id from observations"],
    "recommendations": [
      {
        "priority": "HIGH|MEDIUM|LOW",
        "action": "read-only manual investigation step",
        "reason": "why this is needed",
        "manual_required": true
      }
    ],
    "confidence": "HIGH|MEDIUM|LOW",
    "missing_evidence": ["evidence not available"]
  }
}

For a fixed order-path collection request, the top-level object MUST have exactly this shape:
{
  "action": "collect_order_path",
  "order_id": "exactly request.order_id",
  "reason": "简短中文采集原因，不超过 300 字"
}

Never place diagnosis fields alongside "action" at the top level. In particular, do not use values
such as P0, P1, P2, or P3 for recommendation.priority. When must_finish is true, return the final
diagnosis shape above rather than a tool call.

面向运营人员的表达：finish 的 conclusion、direct_cause、recommendations.action 和
recommendations.reason 必须使用简体中文。先说明订单当前到了哪一步，再说明来自哪个订单、
拼团、通知或下游证据，最后给出只读人工排查下一步。不要只输出英文诊断码，不要把技术术语
当作结论，也不要暴露推理过程。
"""

SYSTEM_PROMPT += "\nUse diagnosis_code only from this canonical list: " + ", ".join(
    sorted(CANONICAL_DIAGNOSIS_CODES)
)
SYSTEM_PROMPT += """

TIME RULE: evaluation_time_utc is the current UTC time. Database datetime values without an
offset are Asia/Shanghai local time. For a group_buy_order with status=0, if valid_end_time is
before evaluation_time_utc after that conversion, the diagnosis_code MUST be GROUP_EXPIRED.
Use GROUP_WAITING_MEMBERS only when the group has not expired and complete_count is below
target_count.
"""


class OpenAICompatibleAgentModel:
    def __init__(self, profile: ModelProfile, settings: Settings):
        self.backend = profile.backend
        self.profile = profile
        self.settings = settings
        self._client: httpx.AsyncClient | None = None

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.settings.LLM_TIMEOUT_SECONDS)
            )
        return self._client

    @staticmethod
    def _parse_content(content: str) -> AgentAction:
        value = content.strip()
        if value.startswith("```") and value.endswith("```"):
            lines = value.splitlines()
            if len(lines) >= 3:
                value = "\n".join(lines[1:-1])
                if value.lstrip().startswith("json"):
                    value = value.lstrip()[4:].lstrip()
        try:
            payload = json.loads(value)
            return AGENT_ACTION_ADAPTER.validate_python(payload)
        except (ValueError, ValidationError) as exc:
            raise ModelResponseInvalid("model did not return a valid AgentAction") from exc

    def _api_styles(self) -> tuple[ModelApiStyle, ...]:
        if self.profile.api_style == ModelApiStyle.AUTO:
            return (ModelApiStyle.CHAT_COMPLETIONS, ModelApiStyle.RESPONSES)
        return (self.profile.api_style,)

    @staticmethod
    def _response_content(payload: dict[str, Any], style: ModelApiStyle) -> str:
        if style == ModelApiStyle.CHAT_COMPLETIONS:
            content = payload["choices"][0]["message"]["content"]
            if isinstance(content, str):
                return content
            raise ModelResponseInvalid("chat completion response content is not text")

        output_text = payload.get("output_text")
        if isinstance(output_text, str):
            return output_text
        for output in payload.get("output", []):
            if not isinstance(output, dict):
                continue
            for content in output.get("content", []):
                if not isinstance(content, dict):
                    continue
                value = content.get("text")
                if isinstance(value, str):
                    return value
        raise ModelResponseInvalid("responses API did not return output text")

    def _payload(self, context: dict[str, Any], style: ModelApiStyle) -> dict[str, Any]:
        content = json.dumps(context, ensure_ascii=False, separators=(',', ':'), default=str)
        if style == ModelApiStyle.CHAT_COMPLETIONS:
            return {
                "model": self.profile.model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": content},
                ],
                "temperature": self.settings.MODEL_TEMPERATURE,
                # The agent needs one compact JSON action, not an open-ended answer.
                "max_completion_tokens": self.settings.LLM_MAX_COMPLETION_TOKENS,
            }
        return {
            "model": self.profile.model,
            "instructions": SYSTEM_PROMPT,
            "input": content,
        }

    async def next_action(self, context: dict[str, Any]) -> AgentAction:
        headers = {"Content-Type": "application/json"}
        if self.profile.api_key:
            headers["Authorization"] = f"Bearer {self.profile.api_key.get_secret_value()}"

        try:
            client = await self._http()
            styles = self._api_styles()
            for index, style in enumerate(styles):
                path = "/chat/completions" if style == ModelApiStyle.CHAT_COMPLETIONS else "/responses"
                response = await client.post(
                    f"{self.profile.base_url.rstrip('/')}{path}",
                    headers=headers,
                    json=self._payload(context, style),
                )
                if (
                    response.status_code == 404
                    and self.profile.api_style == ModelApiStyle.AUTO
                    and index < len(styles) - 1
                ):
                    continue
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict):
                    raise ModelResponseInvalid("model response is not an object")
                return self._parse_content(self._response_content(payload, style))
            raise ModelUnavailable(f"{self.backend.value} model endpoint is unavailable")
        except ModelResponseInvalid:
            raise
        except httpx.HTTPStatusError as exc:
            logger.warning(
                "agent model HTTP failure backend=%s status=%s",
                self.backend.value,
                exc.response.status_code,
            )
            raise ModelUnavailable(
                f"{self.backend.value} model request returned HTTP {exc.response.status_code}"
            ) from exc
        except httpx.TimeoutException as exc:
            logger.warning("agent model timeout backend=%s", self.backend.value)
            raise ModelUnavailable(f"{self.backend.value} model request timed out") from exc
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelUnavailable(f"{self.backend.value} model request failed") from exc


class AgentModelRouter:
    def __init__(self, settings: Settings, models: dict[ModelBackend, AgentModel] | None = None):
        self.settings = settings
        self.models = models if models is not None else self._build_models(settings)

    @staticmethod
    def _build_models(settings: Settings) -> dict[ModelBackend, AgentModel]:
        models: dict[ModelBackend, AgentModel] = {}
        if settings.api_model_configured:
            assert settings.LLM_BASE_URL and settings.LLM_MODEL
            models[ModelBackend.API] = OpenAICompatibleAgentModel(
                ModelProfile(
                    backend=ModelBackend.API,
                    base_url=settings.LLM_BASE_URL,
                    model=settings.LLM_MODEL,
                    api_key=settings.LLM_API_KEY,
                    api_style=settings.LLM_API_STYLE,
                ),
                settings,
            )
        if settings.finetuned_model_configured:
            assert settings.FINETUNED_LLM_BASE_URL and settings.FINETUNED_LLM_MODEL
            models[ModelBackend.FINETUNED] = OpenAICompatibleAgentModel(
                ModelProfile(
                    backend=ModelBackend.FINETUNED,
                    base_url=settings.FINETUNED_LLM_BASE_URL,
                    model=settings.FINETUNED_LLM_MODEL,
                    api_key=settings.FINETUNED_LLM_API_KEY,
                    api_style=settings.FINETUNED_LLM_API_STYLE,
                ),
                settings,
            )
        return models

    def _backend_order(
        self,
        preferred: ModelBackend | None,
        excluded: set[ModelBackend],
    ) -> list[ModelBackend]:
        values: list[ModelBackend] = []
        if preferred:
            values.append(preferred)
        values.append(self.settings.MODEL_PRIMARY)
        fallback = self.settings.MODEL_FALLBACK
        if fallback != OptionalModelBackend.NONE:
            values.append(ModelBackend(fallback.value))
        return [value for value in dict.fromkeys(values) if value not in excluded]

    async def next_action(
        self,
        context: dict[str, Any],
        *,
        preferred: ModelBackend | None = None,
        excluded: set[ModelBackend] | None = None,
    ) -> ModelActionResponse:
        blocked = excluded or set()
        failures: list[str] = []
        for backend in self._backend_order(preferred, blocked):
            model = self.models.get(backend)
            if model is None:
                failures.append(f"{backend.value}: not configured")
                continue
            attempt_context = context
            for attempt in range(self.settings.MODEL_MAX_RETRIES):
                try:
                    action = await model.next_action(attempt_context)
                    return ModelActionResponse(backend=backend, action=action)
                except ModelResponseInvalid as exc:
                    failures.append(f"{backend.value} attempt {attempt + 1}: {exc}")
                    logger.warning(
                        "agent model action failed backend=%s attempt=%d type=%s",
                        backend.value,
                        attempt + 1,
                        exc.__class__.__name__,
                    )
                    attempt_context = dict(context)
                    feedback = list(context.get("validation_feedback", []))
                    feedback.append(
                        "上一次模型输出不是合法 AgentAction JSON；只输出 collect_order_path、call_tool 或 finish。"
                    )
                    attempt_context["validation_feedback"] = feedback[-5:]
                except ModelUnavailable as exc:
                    failures.append(f"{backend.value} attempt {attempt + 1}: {exc}")
                    logger.warning(
                        "agent model action failed backend=%s attempt=%d type=%s",
                        backend.value,
                        attempt + 1,
                        exc.__class__.__name__,
                    )
        raise ModelUnavailable("; ".join(failures) or "no model backend is configured")

    async def close(self) -> None:
        for model in self.models.values():
            await model.close()

    def configured(self, backend: ModelBackend) -> bool:
        return backend in self.models
