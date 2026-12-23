"""Unified claim-processing pipeline connecting Stage 1-5 components.

Stage 6 orchestrator ONLY:
- Reuses Stage 1 RuleRepository, Stage 2 QuarterResolver, Stage 3 PTPEvaluator,
  Stage 4 MUEEvaluator, and Stage 5 ExplanationBuilder without reimplementing
  their logic.
- Validates claim context before evaluation and never invents missing fields.
- Applies strict DOS-based quarter resolution by default; simulation requires
  an explicit simulation_quarter argument and propagates SIMULATION metadata
  through every output layer.
- Runs both PTP and MUE for 'practitioner' and 'hospital'; runs MUE only for
  'dme' (CMS does not publish DME PTP edit tables).
- Supports deterministic independent batch processing without reloading rules
  or losing valid results when an individual claim fails validation.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Any, Literal, Sequence

from backend.models.claim_schema import CanonicalClaimLine
from backend.models.rule_models import MUESetting, VALID_MUE_SETTINGS
from backend.services.explanation_builder import ClaimExplanationReport, ExplanationBuilder
from backend.services.mue_evaluator import MUEEvaluator, MUEReport
from backend.services.ptp_evaluator import BypassValidator, ClaimPTPReport, PTPEvaluator
from backend.services.quarter_resolver import (
    QuarterResolution,
    QuarterResolutionError,
    QuarterResolver,
)
from backend.services.rule_repository import RuleRepository

ProcessingStatus = Literal[
    "NO_DETECTED_EDITS",
    "EDITS_DETECTED",
    "BYPASSED_EDITS_ONLY",
    "UNRESOLVED_EVALUATIONS",
    "MIXED_OUTCOMES",
    "INVALID_CLAIM_INPUT",
]


@dataclass(frozen=True, slots=True)
class ClaimProcessingResult:
    """Consolidated immutable result for one processed claim."""

    claim_id: str | None
    date_of_service: str | None
    selected_quarter: str | None
    resolution_mode: str | None
    category: MUESetting
    input_line_count: int
    processing_status: ProcessingStatus
    validation_issues: tuple[str, ...]
    ptp_report: ClaimPTPReport | None
    mue_report: MUEReport | None
    explanation_report: ClaimExplanationReport | None
    summary_counts: dict[str, int]
    is_simulated: bool
    limitation_note: str | None = None
    elapsed_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """Serialize the complete result into plain JSON-compatible dictionaries."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class BatchProcessingResult:
    """Deterministic batch-processing output preserving per-claim order and failures."""

    category: MUESetting
    total_claims: int
    total_input_lines: int
    evaluated_count: int
    invalid_or_failed_count: int
    selected_quarters: tuple[str, ...]
    is_simulated: bool
    elapsed_ms: float
    results: tuple[ClaimProcessingResult, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _invalid_result(
    *,
    claim_id: str | None,
    dos: str | None,
    category: MUESetting,
    input_line_count: int,
    issues: list[str],
    resolution: QuarterResolution | None = None,
    elapsed_ms: float = 0.0,
) -> ClaimProcessingResult:
    return ClaimProcessingResult(
        claim_id=claim_id,
        date_of_service=dos,
        selected_quarter=resolution.selected_quarter if resolution else None,
        resolution_mode=resolution.mode if resolution else None,
        category=category,
        input_line_count=input_line_count,
        processing_status="INVALID_CLAIM_INPUT",
        validation_issues=tuple(issues),
        ptp_report=None,
        mue_report=None,
        explanation_report=None,
        summary_counts={},
        is_simulated=resolution.is_simulated if resolution else False,
        limitation_note=resolution.limitation_note if resolution else None,
        elapsed_ms=elapsed_ms,
    )


class ClaimProcessingPipeline:
    """End-to-end orchestrator reusing injected Stage 1-5 services."""

    def __init__(
        self,
        repository: RuleRepository,
        quarter_resolver: QuarterResolver,
        ptp_evaluator: PTPEvaluator,
        mue_evaluator: MUEEvaluator,
        explanation_builder: ExplanationBuilder,
    ) -> None:
        self.repository = repository
        self.quarter_resolver = quarter_resolver
        self.ptp_evaluator = ptp_evaluator
        self.mue_evaluator = mue_evaluator
        self.explanation_builder = explanation_builder

    def _validate_claim_context(
        self,
        claim_lines: Sequence[CanonicalClaimLine],
    ) -> tuple[str | None, str | None, list[str]]:
        """Validate claim-level identity, line-ID uniqueness, and DOS consistency."""
        issues: list[str] = []
        if not claim_lines:
            return None, None, ["Claim contains no claim lines."]

        claim_ids: set[str] = set()
        dos_values: set[str] = set()
        seen_line_ids: set[str] = set()
        missing_cid = 0
        missing_dos = 0
        dup_line_ids: list[str] = []

        for ln in claim_lines:
            cid = ln.claim_id.strip() if isinstance(ln.claim_id, str) else ""
            if not cid:
                missing_cid += 1
            else:
                claim_ids.add(cid)

            lid = ln.claim_line_id.strip() if isinstance(ln.claim_line_id, str) else ""
            if not lid:
                issues.append("One or more claim lines have a missing or empty claim_line_id.")
            elif lid in seen_line_ids:
                dup_line_ids.append(lid)
            else:
                seen_line_ids.add(lid)

            dos = ln.date_of_service.strip() if isinstance(ln.date_of_service, str) else ""
            if not dos:
                missing_dos += 1
            else:
                dos_values.add(dos)

        if missing_cid:
            issues.append(f"{missing_cid} claim line(s) are missing a required claim_id.")
        if len(claim_ids) > 1:
            issues.append(
                f"Inconsistent claim_id values within a single claim: {sorted(claim_ids)}."
            )
        if dup_line_ids:
            issues.append(
                f"Duplicate claim_line_id values within claim: {sorted(set(dup_line_ids))}."
            )
        if missing_dos:
            issues.append(f"{missing_dos} claim line(s) are missing a required date_of_service.")
        if len(dos_values) > 1:
            issues.append(
                f"Inconsistent date_of_service values within claim: {sorted(dos_values)}."
            )

        resolved_cid = next(iter(claim_ids), None) if len(claim_ids) == 1 else None
        resolved_dos = next(iter(dos_values), None) if len(dos_values) == 1 else None
        return resolved_cid, resolved_dos, issues

    def process_claim(
        self,
        claim_lines: Sequence[CanonicalClaimLine],
        category: MUESetting,
        *,
        simulation_quarter: str | None = None,
        include_not_applicable: bool = False,
        include_non_violating: bool = True,
        bypass_validator: BypassValidator | None = None,
    ) -> ClaimProcessingResult:
        """Process one claim end-to-end using Stage 2 -> Stage 3/4 -> Stage 5."""
        t0 = time.perf_counter()

        if category not in VALID_MUE_SETTINGS:
            raise ValueError(
                f"Invalid category: {category!r} (expected one of {sorted(VALID_MUE_SETTINGS)})"
            )

        claim_id, dos, issues = self._validate_claim_context(claim_lines)
        if issues:
            return _invalid_result(
                claim_id=claim_id,
                dos=dos,
                category=category,
                input_line_count=len(claim_lines),
                issues=issues,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            )

        # Stage 2: Resolve quarter strictly by DOS unless explicit simulation_quarter is supplied
        allow_sim = simulation_quarter is not None
        try:
            if allow_sim:
                resolution = self.quarter_resolver.resolve_simulation(dos, simulation_quarter)  # type: ignore[arg-type]
            else:
                resolution = self.quarter_resolver.resolve(dos)  # type: ignore[arg-type]
        except (QuarterResolutionError, ValueError, TypeError) as exc:
            return _invalid_result(
                claim_id=claim_id,
                dos=dos,
                category=category,
                input_line_count=len(claim_lines),
                issues=[str(exc)],
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            )

        # Stage 3: PTP evaluation (CMS publishes PTP for practitioner & hospital, NOT DME)
        ptp_report: ClaimPTPReport | None = None
        if category in ("practitioner", "hospital"):
            ptp_report = self.ptp_evaluator.evaluate_claim(
                claim_lines,
                resolution,
                category,
                allow_simulation=allow_sim,
                include_not_applicable=include_not_applicable,
                bypass_validator=bypass_validator,
            )

        # Stage 4: MUE evaluation (single-claim scope — never aggregates across unrelated claims!)
        mue_report = self.mue_evaluator.evaluate(
            claim_lines,
            resolution,
            category,
            aggregation_scope="SINGLE_CLAIM",
            allow_simulation=allow_sim,
            include_non_violating=include_non_violating,
        )

        # Cross-evaluator consistency assertion (both must share exact resolution metadata)
        if ptp_report is not None:
            if (
                ptp_report.selected_quarter != mue_report.selected_quarter
                or ptp_report.resolution_mode != mue_report.resolution_mode
                or ptp_report.is_simulated != mue_report.is_simulated
            ):
                raise RuntimeError(
                    "Inconsistent resolution metadata between PTP and MUE evaluator outputs."
                )

        # Stage 5: Unified explanation report
        explanation_report = self.explanation_builder.build(
            ptp_report=ptp_report,
            mue_report=mue_report,
            include_non_violating=include_non_violating,
        )
        s = explanation_report.summary
        summary_counts = {
            "total_edits": s.total_edits,
            "total_conflicts": s.total_conflicts,
            "total_bypassed": s.total_bypassed,
            "total_unresolved": s.total_unresolved,
            "total_non_violating": s.total_non_violating,
            "ptp_conflicts": s.ptp_conflicts,
            "ptp_bypasses": s.ptp_bypasses,
            "ptp_unresolved": s.ptp_unresolved,
            "mue_mai1_violations": s.mue_mai1_violations,
            "mue_mai2_violations": s.mue_mai2_violations,
            "mue_mai3_violations": s.mue_mai3_violations,
            "mue_unresolved": s.mue_unresolved,
            "simulation_only_count": s.simulation_only_count,
        }

        return ClaimProcessingResult(
            claim_id=claim_id,
            date_of_service=dos,
            selected_quarter=resolution.selected_quarter,
            resolution_mode=resolution.mode,
            category=category,
            input_line_count=len(claim_lines),
            processing_status=explanation_report.overall_status,
            validation_issues=(),
            ptp_report=ptp_report,
            mue_report=mue_report,
            explanation_report=explanation_report,
            summary_counts=summary_counts,
            is_simulated=resolution.is_simulated,
            limitation_note=resolution.limitation_note,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )

    def process_batch(
        self,
        claims: Sequence[Sequence[CanonicalClaimLine]],
        category: MUESetting,
        *,
        simulation_quarter: str | None = None,
        include_not_applicable: bool = False,
        include_non_violating: bool = True,
        bypass_validator: BypassValidator | None = None,
    ) -> BatchProcessingResult:
        """Process multiple claims independently in deterministic input order.

        Does NOT aggregate MAI 2/3 units across separate claims and never lets
        one failed claim discard the results of other claims in the batch.
        """
        if category not in VALID_MUE_SETTINGS:
            raise ValueError(
                f"Invalid category: {category!r} (expected one of {sorted(VALID_MUE_SETTINGS)})"
            )

        t0 = time.perf_counter()
        results: list[ClaimProcessingResult] = []
        total_lines = 0
        invalid_count = 0
        quarters_seen: list[str] = []

        for claim_lines in claims:
            total_lines += len(claim_lines)
            try:
                res = self.process_claim(
                    claim_lines,
                    category,
                    simulation_quarter=simulation_quarter,
                    include_not_applicable=include_not_applicable,
                    include_non_violating=include_non_violating,
                    bypass_validator=bypass_validator,
                )
            except Exception as exc:  # isolate unexpected per-claim failures
                first_cid = next((ln.claim_id for ln in claim_lines if ln.claim_id), None)
                first_dos = next((ln.date_of_service for ln in claim_lines if ln.date_of_service), None)
                res = _invalid_result(
                    claim_id=first_cid,
                    dos=first_dos,
                    category=category,
                    input_line_count=len(claim_lines),
                    issues=[f"Unexpected processing error ({type(exc).__name__}): {exc}"],
                )

            if res.processing_status == "INVALID_CLAIM_INPUT":
                invalid_count += 1
            if res.selected_quarter and res.selected_quarter not in quarters_seen:
                quarters_seen.append(res.selected_quarter)
            results.append(res)

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return BatchProcessingResult(
            category=category,
            total_claims=len(claims),
            total_input_lines=total_lines,
            evaluated_count=len(results) - invalid_count,
            invalid_or_failed_count=invalid_count,
            selected_quarters=tuple(quarters_seen),
            is_simulated=simulation_quarter is not None,
            elapsed_ms=elapsed_ms,
            results=tuple(results),
        )
