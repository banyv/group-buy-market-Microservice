import logging
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from s_pay_agent.agents import DEFAULT_AGENT, get_agent, get_all_agent_info
from s_pay_agent.core import settings
from s_pay_agent.schema import ChatMessage, ServiceMetadata, UserInput

logging.basicConfig(level=settings.LOG_LEVEL.value)
logger = logging.getLogger(__name__)

app = FastAPI(title=settings.SERVICE_NAME)


def verify_bearer(
    http_auth: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(HTTPBearer(description="Optional S_PAY_AGENT_AUTH_SECRET.", auto_error=False)),
    ],
) -> None:
    if not settings.AUTH_SECRET:
        return
    if not http_auth or http_auth.credentials != settings.AUTH_SECRET.get_secret_value():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok", "service": settings.SERVICE_NAME}


@app.get("/info", dependencies=[Depends(verify_bearer)])
async def info() -> ServiceMetadata:
    return ServiceMetadata(
        service_name=settings.SERVICE_NAME,
        agents=get_all_agent_info(),
        default_agent=DEFAULT_AGENT,
    )


@app.post("/{agent_id}/invoke", dependencies=[Depends(verify_bearer)])
@app.post("/invoke", dependencies=[Depends(verify_bearer)])
async def invoke(user_input: UserInput, agent_id: str = DEFAULT_AGENT) -> ChatMessage:
    try:
        agent = get_agent(agent_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    try:
        return await agent.invoke(user_input)
    except Exception as exc:
        logger.exception("agent invocation failed")
        raise HTTPException(status_code=500, detail="agent invocation failed") from exc

