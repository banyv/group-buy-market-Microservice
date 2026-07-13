import json
import logging
from typing import Any

import httpx
from pydantic import ValidationError

from s_pay_agent.core import Settings
from s_pay_agent.schema import DiagnosisResult, IdentifierCandidates

logger = logging.getLogger(__name__)


def render_diagnosis_template(result: DiagnosisResult) -> str:
    lines = [
        f"诊断结论：{result.conclusion}",
        f"当前阶段：{result.current_stage.value}",
        f"直接原因：{result.direct_cause}",
    ]
    if result.evidence:
        lines.append("证据：")
        lines.extend(
            f"- {item.record}.{item.field}={item.value}：{item.meaning}"
            for item in result.evidence
        )
    if result.recommendations:
        lines.append("建议：")
        lines.extend(f"- {item.action}（{item.reason}）" for item in result.recommendations)
    if result.missing_evidence:
        lines.append("缺失证据：" + "；".join(result.missing_evidence))
    if result.downstream_verification:
        verification = result.downstream_verification
        detail = f"；{verification.detail}" if verification.detail else ""
        event_type = verification.event_type or "未识别通知类型"
        lines.append(f"下游验证：{verification.status.value}（{event_type}{detail}）")
    if result.shadow_comparison:
        comparison = result.shadow_comparison
        if comparison.matches_model:
            lines.append("模型与规则基准：一致")
        else:
            lines.append(
                "模型与规则基准：不一致，需人工复核"
                f"（规则={comparison.reference_diagnosis_code}/{comparison.reference_current_stage.value}）"
            )
    if result.execution_summary:
        summary = result.execution_summary
        items = []
        if summary.model_backend:
            items.append(f"模型={summary.model_backend}")
        if summary.first_plan_action:
            items.append(f"首个计划={summary.first_plan_action}")
        if summary.first_plan_reason:
            items.append(f"原因={summary.first_plan_reason}")
        if summary.order_path_state:
            items.append(f"订单链={summary.order_path_state}")
        if items:
            lines.append("执行摘要：" + "；".join(items))
    if result.candidate_orders:
        lines.append("候选订单：")
        lines.extend(
            f"- {item.order_id}，状态 {item.status}，商品 {item.product_name or '未知'}"
            for item in result.candidate_orders
        )
    lines.append(f"置信度：{result.confidence.value}")
    return "\n".join(lines)


class OpenAICompatibleLLM:
    """Optional language layer. It never receives a tool or a write capability."""

    def __init__(self, app_settings: Settings):
        self.settings = app_settings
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

    async def _complete(self, messages: list[dict[str, str]], temperature: float) -> str | None:
        if not self.settings.llm_configured:
            return None
        assert self.settings.LLM_BASE_URL
        assert self.settings.LLM_API_KEY
        assert self.settings.LLM_MODEL

        try:
            client = await self._http()
            response = await client.post(
                f"{self.settings.LLM_BASE_URL.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.settings.LLM_API_KEY.get_secret_value()}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.settings.LLM_MODEL,
                    "messages": messages,
                    "temperature": temperature,
                    "max_completion_tokens": self.settings.LLM_MAX_COMPLETION_TOKENS,
                },
            )
            response.raise_for_status()
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
            return content.strip() if isinstance(content, str) else None
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            logger.warning("optional LLM call failed: %s", exc.__class__.__name__)
            return None

    async def extract_identifiers(self, message: str) -> IdentifierCandidates | None:
        content = await self._complete(
            [
                {
                    "role": "system",
                    "content": (
                        "从运维问题中提取业务标识。只输出 JSON，键只能是 "
                        "order_id、out_trade_no、team_id、user_id；没有的键填 null。"
                        "不要解释，不要推测不存在的值。"
                    ),
                },
                {"role": "user", "content": message},
            ],
            temperature=0,
        )
        if not content:
            return None
        if content.startswith("```"):
            content = content.strip("`")
            if content.startswith("json"):
                content = content[4:].lstrip()
        try:
            payload = json.loads(content)
            if not isinstance(payload, dict):
                return None
            return IdentifierCandidates.model_validate(payload)
        except (ValueError, ValidationError):
            return None

    @staticmethod
    def _redacted_payload(result: DiagnosisResult) -> dict[str, Any]:
        payload = result.model_dump(mode="json", exclude={"rendered_message", "request_id"})
        payload["resolved_identity"] = {
            key: "***" if value else None
            for key, value in payload.get("resolved_identity", {}).items()
        }
        for evidence in payload.get("evidence", []):
            field = str(evidence.get("field", "")).lower()
            if "id" in field or "trade_no" in field:
                evidence["value"] = "***"
        payload["candidate_orders"] = []
        return payload

    async def explain(self, result: DiagnosisResult) -> str:
        fallback = render_diagnosis_template(result)
        if not self.settings.llm_configured:
            return fallback

        content = await self._complete(
            [
                {
                    "role": "system",
                    "content": (
                        "你是拼团交易运维助手。把给定的确定性诊断结果解释成简洁中文。"
                        "不得改变 diagnosis_code、不得添加证据、不得声称执行了任何操作。"
                        "固定包含诊断结论、直接原因、证据、建议、置信度。"
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        self._redacted_payload(result), ensure_ascii=False, separators=(",", ":")
                    ),
                },
            ],
            temperature=0.2,
        )
        return content or fallback
