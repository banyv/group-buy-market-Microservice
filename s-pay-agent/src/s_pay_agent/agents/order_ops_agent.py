from s_pay_agent.diagnosis import DiagnosisProvider
from s_pay_agent.schema import ChatMessage, DiagnosisRequest, DiagnosisResult, UserInput


class OrderOpsAgent:
    """Read-only group-buying transaction diagnosis agent."""

    key = "order_ops_agent"
    description = "拼团交易全链路故障诊断 Agent，只读排查支付、拼团、通知和退款状态。"

    def __init__(self, diagnosis_service: DiagnosisProvider | None = None):
        self._diagnosis_service = diagnosis_service

    def configure(self, diagnosis_service: DiagnosisProvider) -> None:
        self._diagnosis_service = diagnosis_service

    async def diagnose(self, request: DiagnosisRequest) -> DiagnosisResult:
        if self._diagnosis_service is None:
            raise RuntimeError("order_ops_agent is not configured")
        return await self._diagnosis_service.diagnose(request)

    async def invoke(self, user_input: UserInput) -> ChatMessage:
        result = await self.diagnose(
            DiagnosisRequest(message=user_input.message, user_id=user_input.user_id)
        )
        return ChatMessage(type="ai", content=result.rendered_message)


order_ops_agent = OrderOpsAgent()
