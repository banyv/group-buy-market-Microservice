from fastapi.testclient import TestClient

from s_pay_agent.service.service import app


def test_health_check() -> None:
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_invoke_placeholder_agent() -> None:
    client = TestClient(app)

    response = client.post("/invoke", json={"message": "订单为什么没有退款成功？"})

    assert response.status_code == 200
    assert response.json()["type"] == "ai"
    assert "暂时不会调用 Java 接口" in response.json()["content"]

