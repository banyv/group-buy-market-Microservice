import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, AsyncIterator

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.responses import FileResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles

from s_pay_agent.agent_runtime import (
    AgentToolRegistry,
    DiagnosisGuard,
    HttpToolExecutor,
    LocalToolDispatcher,
    ModelDrivenDiagnosisService,
)
from s_pay_agent.agent_runtime.tool_registry import (
    GroupBuyOrderItemsArguments,
    ConsumeAuditArguments,
    PayOrderArguments,
    PayOrdersByUserArguments,
    QueueHealthArguments,
    ServiceHealthArguments,
    TeamArguments,
)
from s_pay_agent.agents import DEFAULT_AGENT, get_agent, get_all_agent_info
from s_pay_agent.agents.order_ops_agent import order_ops_agent
from s_pay_agent.core import Environment, ModelBackend, OptionalModelBackend, settings
from s_pay_agent.diagnosis import DiagnosisService, RoutedDiagnosisService
from s_pay_agent.llm import AgentModelRouter, OpenAICompatibleLLM
from s_pay_agent.schema import (
    ChatMessage,
    DependencyStatus,
    DiagnosisRequest,
    DiagnosisResult,
    ReadinessResponse,
    ServiceMetadata,
    ToolObservation,
    UserInput,
)
from s_pay_agent.tools import LiveDiagnosticTools

logging.basicConfig(level=settings.LOG_LEVEL.value)
logger = logging.getLogger(__name__)
WEB_DIR = Path(__file__).resolve().parents[1] / "web"

live_tools = LiveDiagnosticTools(settings)
language_model = OpenAICompatibleLLM(settings)
legacy_diagnosis_service = DiagnosisService(live_tools, settings, language_model)
tool_registry = AgentToolRegistry()
local_tool_dispatcher = LocalToolDispatcher(live_tools, tool_registry)
internal_tool_secret = (
    settings.INTERNAL_TOOL_SECRET.get_secret_value()
    if settings.INTERNAL_TOOL_SECRET
    else secrets.token_urlsafe(32)
)
http_tool_executor = HttpToolExecutor(
    tool_registry,
    settings.INTERNAL_TOOL_BASE_URL,
    internal_tool_secret,
    settings.TOOL_TIMEOUT_SECONDS,
)
model_router = AgentModelRouter(settings)
model_driven_diagnosis_service = ModelDrivenDiagnosisService(
    model_router,
    http_tool_executor,
    tool_registry,
    DiagnosisGuard(tool_registry, settings),
    settings,
)
diagnosis_service = RoutedDiagnosisService(
    model_driven_diagnosis_service,
    legacy_diagnosis_service,
    settings,
)
order_ops_agent.configure(diagnosis_service)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings.validate_for_startup()
    await live_tools.start()
    try:
        yield
    finally:
        await diagnosis_service.close()
        await live_tools.close()


app = FastAPI(title=settings.SERVICE_NAME, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.middleware("http")
async def add_console_security_headers(request: Request, call_next) -> Response:
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        frame_ancestors = " ".join(settings.ui_frame_ancestors)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "base-uri 'none'; "
            "connect-src 'self'; "
            "font-src 'self'; "
            "form-action 'self'; "
            "frame-ancestors " + frame_ancestors + "; "
            "img-src 'self' data:; "
            "object-src 'none'; "
            "script-src 'self'; "
            "style-src 'self'"
        )
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-cache"
    return response


def verify_bearer(
    http_auth: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(HTTPBearer(description="S_PAY_AGENT_AUTH_SECRET.", auto_error=False)),
    ],
) -> None:
    expected = settings.AUTH_SECRET.get_secret_value() if settings.AUTH_SECRET else None
    if not expected and settings.ENVIRONMENT != Environment.PRODUCTION:
        return
    if (
        not expected
        or not http_auth
        or not secrets.compare_digest(http_auth.credentials, expected)
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="unauthorized")


def verify_operator(operator_id: str | None) -> str:
    if settings.ENVIRONMENT == Environment.PRODUCTION and not operator_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="X-Operator-Id is required in production",
        )
    return operator_id or "local-development"


@app.get("/", include_in_schema=False)
async def web_console() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html", media_type="text/html")


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok", "service": settings.SERVICE_NAME}


@app.get("/ready", dependencies=[Depends(verify_bearer)])
async def readiness() -> ReadinessResponse:
    base = await live_tools.readiness()
    dependencies = list(base.dependencies)
    primary = settings.MODEL_PRIMARY
    dependencies.append(
        DependencyStatus(
            name=f"model-{primary.value}",
            status="up" if model_router.configured(primary) else "not_configured",
            detail="configured; checked on invocation" if model_router.configured(primary) else None,
        )
    )
    fallback = settings.MODEL_FALLBACK
    if fallback != OptionalModelBackend.NONE:
        fallback_backend = ModelBackend(fallback.value)
        dependencies.append(
            DependencyStatus(
                name=f"model-{fallback_backend.value}",
                status="up"
                if model_router.configured(fallback_backend)
                else "not_configured",
                detail="configured; checked on invocation"
                if model_router.configured(fallback_backend)
                else None,
            )
        )
    dependencies.append(
        DependencyStatus(
            name="internal-tool-http",
            status="up",
            detail="protected POST transport configured",
        )
    )
    return ReadinessResponse(
        status="ready" if all(item.status == "up" for item in dependencies) else "degraded",
        dependencies=dependencies,
    )


@app.get("/info", dependencies=[Depends(verify_bearer)])
async def info() -> ServiceMetadata:
    return ServiceMetadata(
        service_name=settings.SERVICE_NAME,
        agents=get_all_agent_info(),
        default_agent=DEFAULT_AGENT,
    )


def verify_internal_tool(
    provided_secret: Annotated[str | None, Header(alias="X-Internal-Tool-Secret")] = None,
) -> None:
    if not provided_secret or not secrets.compare_digest(provided_secret, internal_tool_secret):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="unauthorized")


@app.post(
    "/internal/tools/query-pay-order",
    response_model=ToolObservation,
    dependencies=[Depends(verify_internal_tool)],
    include_in_schema=False,
)
async def internal_query_pay_order(request: PayOrderArguments) -> ToolObservation:
    return await local_tool_dispatcher.execute("query_pay_order", request.model_dump())


@app.post(
    "/internal/tools/query-pay-orders-by-user",
    response_model=ToolObservation,
    dependencies=[Depends(verify_internal_tool)],
    include_in_schema=False,
)
async def internal_query_pay_orders_by_user(
    request: PayOrdersByUserArguments,
) -> ToolObservation:
    return await local_tool_dispatcher.execute(
        "query_pay_orders_by_user", request.model_dump()
    )


@app.post(
    "/internal/tools/query-group-buy-order-items",
    response_model=ToolObservation,
    dependencies=[Depends(verify_internal_tool)],
    include_in_schema=False,
)
async def internal_query_group_buy_order_items(
    request: GroupBuyOrderItemsArguments,
) -> ToolObservation:
    return await local_tool_dispatcher.execute(
        "query_group_buy_order_items", request.model_dump(exclude_none=True)
    )


@app.post(
    "/internal/tools/query-group-buy-order",
    response_model=ToolObservation,
    dependencies=[Depends(verify_internal_tool)],
    include_in_schema=False,
)
async def internal_query_group_buy_order(request: TeamArguments) -> ToolObservation:
    return await local_tool_dispatcher.execute("query_group_buy_order", request.model_dump())


@app.post(
    "/internal/tools/query-notify-tasks",
    response_model=ToolObservation,
    dependencies=[Depends(verify_internal_tool)],
    include_in_schema=False,
)
async def internal_query_notify_tasks(request: TeamArguments) -> ToolObservation:
    return await local_tool_dispatcher.execute("query_notify_tasks", request.model_dump())


@app.post(
    "/internal/tools/query-consume-audit",
    response_model=ToolObservation,
    dependencies=[Depends(verify_internal_tool)],
    include_in_schema=False,
)
async def internal_query_consume_audit(request: ConsumeAuditArguments) -> ToolObservation:
    return await local_tool_dispatcher.execute(
        "query_consume_audit", request.model_dump()
    )


@app.post(
    "/internal/tools/query-queue-health",
    response_model=ToolObservation,
    dependencies=[Depends(verify_internal_tool)],
    include_in_schema=False,
)
async def internal_query_queue_health(request: QueueHealthArguments) -> ToolObservation:
    return await local_tool_dispatcher.execute("query_queue_health", request.model_dump())


@app.post(
    "/internal/tools/query-service-health",
    response_model=ToolObservation,
    dependencies=[Depends(verify_internal_tool)],
    include_in_schema=False,
)
async def internal_query_service_health(request: ServiceHealthArguments) -> ToolObservation:
    return await local_tool_dispatcher.execute("query_service_health", request.model_dump())


@app.post("/diagnose", dependencies=[Depends(verify_bearer)])
async def diagnose(
    request: DiagnosisRequest,
    operator_id: Annotated[str | None, Header(alias="X-Operator-Id")] = None,
) -> DiagnosisResult:
    operator = verify_operator(operator_id)
    started_at = time.monotonic()
    try:
        result = await order_ops_agent.diagnose(request)
    except Exception as exc:
        logger.exception("diagnosis invocation failed operator=%s", operator)
        raise HTTPException(status_code=500, detail="diagnosis invocation failed") from exc
    logger.info(
        "diagnosis completed operator=%s request_id=%s code=%s elapsed_ms=%d",
        operator,
        result.request_id,
        result.diagnosis_code,
        int((time.monotonic() - started_at) * 1000),
    )
    return result


@app.post("/{agent_id}/invoke", dependencies=[Depends(verify_bearer)])
@app.post("/invoke", dependencies=[Depends(verify_bearer)])
async def invoke(
    user_input: UserInput,
    agent_id: str = DEFAULT_AGENT,
    operator_id: Annotated[str | None, Header(alias="X-Operator-Id")] = None,
) -> ChatMessage:
    operator = verify_operator(operator_id)
    try:
        agent = get_agent(agent_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    started_at = time.monotonic()
    try:
        result = await agent.diagnose(
            DiagnosisRequest(message=user_input.message, user_id=user_input.user_id)
        )
        response = ChatMessage(type="ai", content=result.rendered_message)
    except Exception as exc:
        logger.exception("agent invocation failed operator=%s agent=%s", operator, agent_id)
        raise HTTPException(status_code=500, detail="agent invocation failed") from exc
    logger.info(
        "agent invocation completed operator=%s agent=%s request_id=%s code=%s elapsed_ms=%d",
        operator,
        agent_id,
        result.request_id,
        result.diagnosis_code,
        int((time.monotonic() - started_at) * 1000),
    )
    return response
