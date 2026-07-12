import httpx

from s_pay_agent.schema import ChatMessage, DiagnosisRequest, DiagnosisResult, UserInput


class SPayAgentClient:
    """Small HTTP client for calling the sidecar Agent service."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8808",
        auth_secret: str | None = None,
        operator_id: str | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.auth_secret = auth_secret
        self.operator_id = operator_id

    def _headers(self) -> dict[str, str]:
        headers = {}
        if self.auth_secret:
            headers["Authorization"] = f"Bearer {self.auth_secret}"
        if self.operator_id:
            headers["X-Operator-Id"] = self.operator_id
        return headers

    async def invoke(self, message: str, agent_id: str = "order_ops_agent") -> ChatMessage:
        async with httpx.AsyncClient(base_url=self.base_url, headers=self._headers()) as client:
            response = await client.post(f"/{agent_id}/invoke", json=UserInput(message=message).model_dump())
            response.raise_for_status()
            return ChatMessage.model_validate(response.json())

    async def diagnose(self, request: DiagnosisRequest) -> DiagnosisResult:
        async with httpx.AsyncClient(base_url=self.base_url, headers=self._headers()) as client:
            response = await client.post("/diagnose", json=request.model_dump(mode="json"))
            response.raise_for_status()
            return DiagnosisResult.model_validate(response.json())
