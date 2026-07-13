import asyncio
import logging
from typing import Protocol

from s_pay_agent.agent_runtime import ModelDrivenDiagnosisService
from s_pay_agent.core import DiagnosisMode, Settings
from s_pay_agent.diagnosis.engine import DiagnosisService
from s_pay_agent.llm import render_diagnosis_template
from s_pay_agent.schema import (
    CurrentStage,
    DiagnosisRequest,
    DiagnosisResult,
    DownstreamVerificationStatus,
    ShadowComparison,
)

logger = logging.getLogger(__name__)


class DiagnosisProvider(Protocol):
    async def diagnose(self, request: DiagnosisRequest) -> DiagnosisResult: ...

    async def close(self) -> None: ...


class RoutedDiagnosisService:
    def __init__(
        self,
        model_driven: ModelDrivenDiagnosisService,
        legacy: DiagnosisService,
        settings: Settings,
    ):
        self.model_driven = model_driven
        self.legacy = legacy
        self.settings = settings
        self._shadow_tasks: set[asyncio.Task[None]] = set()

    async def diagnose(self, request: DiagnosisRequest) -> DiagnosisResult:
        if self.settings.DIAGNOSIS_MODE == DiagnosisMode.LEGACY:
            return await self.legacy.diagnose(request)

        result = await self.model_driven.diagnose(request)
        if result.order_path is not None:
            result.downstream_verification = result.order_path.downstream_verification
        if self.settings.DIAGNOSIS_MODE == DiagnosisMode.SHADOW:
            await self._compare_legacy(request, result)
        # Downstream verification and the shadow reference are appended here,
        # after the model service creates its base result. Re-render so /invoke
        # and the structured API describe the same final outcome.
        result.rendered_message = render_diagnosis_template(result)
        return result

    async def _compare_legacy(
        self, request: DiagnosisRequest, model_result: DiagnosisResult
    ) -> None:
        try:
            reference = getattr(self.legacy, "diagnose_reference", None)
            legacy_result = (
                await reference(request) if reference is not None else await self.legacy.diagnose(request)
            )
            reference_code, reference_stage = self._normalized_reference(
                legacy_result, model_result
            )
            same_code = model_result.diagnosis_code == reference_code
            same_stage = model_result.current_stage == reference_stage
            result_matches = same_code and same_stage
            mismatch_reason = None
            if not result_matches:
                differences: list[str] = []
                if not same_code:
                    differences.append("diagnosis_code differs")
                if not same_stage:
                    differences.append("current_stage differs")
                mismatch_reason = ", ".join(differences)
            model_result.shadow_comparison = ShadowComparison(
                reference_diagnosis_code=reference_code,
                reference_current_stage=reference_stage,
                matches_model=result_matches,
                mismatch_reason=mismatch_reason,
            )
            logger.info(
                "shadow diagnosis comparison request_id=%s model_code=%s legacy_code=%s equal=%s",
                model_result.request_id,
                model_result.diagnosis_code,
                legacy_result.diagnosis_code,
                result_matches,
            )
        except Exception:
            logger.exception("shadow legacy diagnosis failed request_id=%s", model_result.request_id)

    @staticmethod
    def _normalized_reference(
        legacy_result: DiagnosisResult,
        model_result: DiagnosisResult,
    ) -> tuple[str, CurrentStage]:
        """Apply the same downstream-evidence semantics before shadow comparison."""
        verification = (
            model_result.order_path.downstream_verification
            if model_result.order_path is not None
            else None
        )
        if verification is None or verification.status in {
            DownstreamVerificationStatus.CONFIRMED,
            DownstreamVerificationStatus.NOT_APPLICABLE,
        }:
            return legacy_result.diagnosis_code, legacy_result.current_stage

        stage = (
            CurrentStage.REFUND
            if verification.event_type == "TEAM_REFUND"
            else CurrentStage.NOTIFICATION
        )
        if verification.status == DownstreamVerificationStatus.HISTORICAL_UNVERIFIED:
            return "HISTORICAL_UNVERIFIED", stage
        if verification.status == DownstreamVerificationStatus.UNAVAILABLE:
            return "INSUFFICIENT_EVIDENCE", stage
        if verification.status == DownstreamVerificationStatus.FAILED:
            return (
                "REFUND_DOWNSTREAM_STUCK"
                if verification.event_type == "TEAM_REFUND"
                else "DOWNSTREAM_CONSUME_STUCK",
                stage,
            )
        return (
            "REFUND_PROCESSING"
            if verification.event_type == "TEAM_REFUND"
            else "DOWNSTREAM_PROCESSING",
            stage,
        )

    async def close(self) -> None:
        if self._shadow_tasks:
            await asyncio.gather(*self._shadow_tasks, return_exceptions=True)
        await self.model_driven.close()
        await self.legacy.close()
