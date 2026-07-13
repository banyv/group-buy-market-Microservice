import asyncio
from datetime import datetime, timezone

from s_pay_agent.core import DiagnosisMode, Environment, Settings
from s_pay_agent.diagnosis.routed_service import RoutedDiagnosisService
from s_pay_agent.schema import (
    Confidence,
    CurrentStage,
    DiagnosisOutcome,
    DiagnosisRequest,
    DiagnosisResult,
    DownstreamVerification,
    DownstreamVerificationStatus,
    OrderPathStatus,
)


class FixedProvider:
    def __init__(self, result: DiagnosisResult):
        self.result = result

    async def diagnose(self, request: DiagnosisRequest) -> DiagnosisResult:
        return self.result

    async def close(self) -> None:
        return None


def result(code: str, stage: CurrentStage) -> DiagnosisResult:
    return DiagnosisResult(
        request_id="request-1",
        diagnosed_at=datetime.now(timezone.utc),
        outcome=DiagnosisOutcome.DIAGNOSED,
        current_stage=stage,
        diagnosis_code=code,
        conclusion="diagnosis",
        direct_cause="cause",
        confidence=Confidence.HIGH,
    )


def test_shadow_mode_returns_the_legacy_reference_comparison() -> None:
    settings = Settings(
        _env_file=None,
        ENVIRONMENT=Environment.TEST,
        DIAGNOSIS_MODE=DiagnosisMode.SHADOW,
    )
    service = RoutedDiagnosisService(
        FixedProvider(result("NOTIFY_RETRYING", CurrentStage.NOTIFICATION)),  # type: ignore[arg-type]
        FixedProvider(result("NOTIFY_RETRYING", CurrentStage.NOTIFICATION)),  # type: ignore[arg-type]
        settings,
    )

    response = asyncio.run(service.diagnose(DiagnosisRequest(order_id="O-10001")))

    assert response.shadow_comparison is not None
    assert response.shadow_comparison.reference_diagnosis_code == "NOTIFY_RETRYING"
    assert response.shadow_comparison.matches_model is True


def test_shadow_mode_marks_stage_difference_for_review() -> None:
    settings = Settings(
        _env_file=None,
        ENVIRONMENT=Environment.TEST,
        DIAGNOSIS_MODE=DiagnosisMode.SHADOW,
    )
    service = RoutedDiagnosisService(
        FixedProvider(result("ORDER_COMPLETED", CurrentStage.COMPLETED)),  # type: ignore[arg-type]
        FixedProvider(result("ORDER_COMPLETED", CurrentStage.NOTIFICATION)),  # type: ignore[arg-type]
        settings,
    )

    response = asyncio.run(service.diagnose(DiagnosisRequest(order_id="O-10002")))

    assert response.shadow_comparison is not None
    assert response.shadow_comparison.matches_model is False
    assert response.shadow_comparison.mismatch_reason == "current_stage differs"
    assert "模型与规则基准：不一致，需人工复核" in response.rendered_message


def test_shadow_normalizes_historical_downstream_evidence_before_comparison() -> None:
    settings = Settings(
        _env_file=None,
        ENVIRONMENT=Environment.TEST,
        DIAGNOSIS_MODE=DiagnosisMode.SHADOW,
    )
    model_result = result("HISTORICAL_UNVERIFIED", CurrentStage.NOTIFICATION)
    model_result.order_path = OrderPathStatus(
        state="partial",
        downstream_verification=DownstreamVerification(
            status=DownstreamVerificationStatus.HISTORICAL_UNVERIFIED,
            event_type="TEAM_SUCCESS",
        ),
    )
    service = RoutedDiagnosisService(
        FixedProvider(model_result),  # type: ignore[arg-type]
        FixedProvider(result("ORDER_COMPLETED", CurrentStage.COMPLETED)),  # type: ignore[arg-type]
        settings,
    )

    response = asyncio.run(service.diagnose(DiagnosisRequest(order_id="O-10003")))

    assert response.shadow_comparison is not None
    assert response.shadow_comparison.reference_diagnosis_code == "HISTORICAL_UNVERIFIED"
    assert response.shadow_comparison.reference_current_stage == CurrentStage.NOTIFICATION
    assert response.shadow_comparison.matches_model is True
