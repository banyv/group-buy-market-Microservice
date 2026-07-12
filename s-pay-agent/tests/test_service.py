from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from pydantic import SecretStr
from fastapi.testclient import TestClient

from s_pay_agent.core import DiagnosisMode, settings
from s_pay_agent.schema import DiagnosisRequest, ToolObservation, ToolObservationStatus
from s_pay_agent.service import service as service_module
from s_pay_agent.service.service import app


@pytest.fixture
def model_driven_without_models():
    original_mode = settings.DIAGNOSIS_MODE
    original_models = service_module.model_router.models
    original_prefetch = settings.ORDER_CHAIN_PREFETCH_ENABLED
    settings.DIAGNOSIS_MODE = DiagnosisMode.MODEL_DRIVEN
    settings.ORDER_CHAIN_PREFETCH_ENABLED = False
    service_module.model_router.models = {}
    try:
        yield
    finally:
        settings.DIAGNOSIS_MODE = original_mode
        settings.ORDER_CHAIN_PREFETCH_ENABLED = original_prefetch
        service_module.model_router.models = original_models


def test_health_check() -> None:
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_web_console_and_static_assets_are_served_with_security_headers() -> None:
    client = TestClient(app)

    response = client.get("/")

    assert response.status_code == 200
    assert "拼团交易诊断" in response.text
    assert '<details id="precise-conditions" class="precise-conditions">' in response.text
    assert '<details id="precise-conditions" class="precise-conditions" open>' not in response.text
    assert "精确查询条件（可选）" in response.text
    for field_id in ("order-id", "out-trade-no", "team-id", "user-id"):
        assert f'id="{field_id}"' in response.text
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'self' http://127.0.0.1:*" in response.headers[
        "content-security-policy"
    ]

    script_response = client.get("/static/app.js")
    assert script_response.status_code == 200
    assert "javascript" in script_response.headers["content-type"]
    assert "innerHTML" not in script_response.text
    assert "preciseConditions.open = false" in script_response.text
    assert "message: elements.message.value.trim()" in script_response.text

    assert client.get("/static/not-found.js").status_code == 404


def test_web_console_shell_stays_public_when_api_auth_is_enabled() -> None:
    original = settings.AUTH_SECRET
    settings.AUTH_SECRET = SecretStr("test-secret")
    try:
        client = TestClient(app)
        assert client.get("/").status_code == 200
        assert client.get("/ready").status_code == 401
    finally:
        settings.AUTH_SECRET = original


def test_invoke_keeps_text_response_contract(model_driven_without_models) -> None:
    client = TestClient(app)

    response = client.post("/invoke", json={"message": "订单为什么没有退款成功？"})

    assert response.status_code == 200
    assert response.json()["type"] == "ai"
    assert "诊断模型暂时不可用" in response.json()["content"]


def test_diagnose_returns_structured_partial_when_models_are_unavailable(
    model_driven_without_models,
) -> None:
    client = TestClient(app)

    response = client.post(
        "/diagnose", json={"order_id": "ORDER-NOT-FOUND-XYZ-999999"}
    )

    assert response.status_code == 200
    assert response.json()["diagnosis_code"] == "MODEL_UNAVAILABLE"
    assert response.json()["outcome"] == "PARTIAL"
    assert response.json()["request_id"]
    assert response.json()["rendered_message"]


def test_diagnose_accepts_natural_language_without_precise_identifiers(
    model_driven_without_models,
) -> None:
    client = TestClient(app)

    response = client.post(
        "/diagnose",
        json={"message": "帮我查一下订单 O-10001，已经付款为什么没成团？"},
    )

    assert response.status_code == 200
    assert response.json()["diagnosis_code"] == "MODEL_UNAVAILABLE"


def test_diagnosis_request_promotes_an_explicit_chinese_order_label() -> None:
    request = DiagnosisRequest(message="订单772623200023什么情况了")

    assert request.order_id == "772623200023"


def test_internal_tool_routes_require_the_dedicated_secret(monkeypatch) -> None:
    observation = ToolObservation(
        observation_id="obs-route001",
        tool="query_pay_order",
        arguments={"order_id": "O-1"},
        status=ToolObservationStatus.NOT_FOUND,
        observed_at=datetime.now(timezone.utc),
        elapsed_ms=1,
    )
    monkeypatch.setattr(
        service_module.local_tool_dispatcher,
        "execute",
        AsyncMock(return_value=observation),
    )
    client = TestClient(app)

    assert client.post(
        "/internal/tools/query-pay-order", json={"order_id": "O-1"}
    ).status_code == 401
    assert client.post(
        "/internal/tools/query-pay-order",
        json={"order_id": "O-1"},
        headers={"Authorization": "Bearer any-public-token"},
    ).status_code == 401

    response = client.post(
        "/internal/tools/query-pay-order",
        json={"order_id": "O-1"},
        headers={"X-Internal-Tool-Secret": service_module.internal_tool_secret},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "not_found"
    assert "/internal/tools/query-pay-order" not in client.get("/openapi.json").text


def test_diagnose_rejects_empty_request() -> None:
    client = TestClient(app)

    response = client.post("/diagnose", json={})

    assert response.status_code == 422


def test_configured_bearer_secret_is_enforced() -> None:
    original = settings.AUTH_SECRET
    settings.AUTH_SECRET = SecretStr("test-secret")
    try:
        client = TestClient(app)
        assert client.get("/info").status_code == 401
        response = client.get("/info", headers={"Authorization": "Bearer test-secret"})
        assert response.status_code == 200
    finally:
        settings.AUTH_SECRET = original
