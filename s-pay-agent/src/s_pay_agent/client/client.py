import httpx

from s_pay_agent.schema import ChatMessage, UserInput


class SPayAgentClient:
    """Small HTTP client for calling the sidecar Agent service."""

    def __init__(self, base_url: str = "http://127.0.0.1:8808", auth_secret: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.auth_secret = auth_secret

    async def invoke(self, message: str, agent_id: str = "order_ops_agent") -> ChatMessage:
        headers = {}
        if self.auth_secret:
            headers["Authorization"] = f"Bearer {self.auth_secret}"

        async with httpx.AsyncClient(base_url=self.base_url, headers=headers) as client:
            response = await client.post(f"/{agent_id}/invoke", json=UserInput(message=message).model_dump())
            response.raise_for_status()
            return ChatMessage.model_validate(response.json())

