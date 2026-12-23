"""Unified explanation builder converting PTP & MUE reports into traceable explanations.

Stage 5 component ONLY:
- Strictly interprets structured outputs from Stage 3 (ClaimPTPReport) and
  Stage 4 (MUEReport).
- NEVER independently evaluates PTP or MUE rules.
- NEVER alters evaluator outcomes (e.g., never promotes NEEDS_MODIFIER_VALIDATION
  to a bypass, never turns missing-data outcomes into confirmed violations).
- Preserves source provenance, SHA-256 checksums, quarterly versions, affected
  line identifiers, and simulation disclaimers verbatim.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal

from backend.services.mue_evaluator import MUEEvaluationResult, MUEReport
from backend.services.ptp_evaluator import ClaimPTPReport, PTPEvaluationResult

EditType = Literal["PTP", "MUE"]

OverallClaimStatus = Literal[
    "NO_DETECTED_EDITS",
    "EDITS_DETECTED",
    "BYPASSED_EDITS_ONLY",
    "UNRESOLVED_EVALUATIONS",
    "MIXED_OUTCOMES",
]

_MUE_VIOLATION_OUTCOMES = frozenset({"MUE_MAI1_EXCEEDED", "MUE_MAI2_EXCEEDED", "MUE_MAI3_EXCEEDED"})
_MUE_UNRESOLVED_OUTCOMES = frozenset({"MISSING_UNITS", "MISSING_GROUPING_INFO", "UNSUPPORTED_OR_UNRESOLVED"})
_MUE_NON_VIOLATING_OUTCOMES = frozenset({"MUE_NOT_EXCEEDED", "NO_APPLICABLE_MUE_RULE"})


@dataclass(frozen=True, slots=True)
class EditExplanation:
    """Structured, immutable explanation for a single PTP or MUE evaluation result."""

    edit_type: EditType
    claim_id: str | None
    rule_id: str | None
    affected_line_ids: tuple[str, ...]
    procedure_codes: tuple[str, ...]
    date_of_service: str | None
    selected_quarter: str
    category: str
    outcome: str
    reason_code: str
    human_readable_explanation: str
    rule_parameters: dict[str, Any]
    provenance: dict[str, Any]
    simulation_metadata: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ExplanationSummary:
    """Claim-level counts across PTP and MUE explanation entries."""

    total_edits: int
    total_conflicts: int
    total_bypassed: int
    total_unresolved: int
    total_non_violating: int
    ptp_conflicts: int
    ptp_bypasses: int
    ptp_unresolved: int
    mue_mai1_violations: int
    mue_mai2_violations: int
    mue_mai3_violations: int
    mue_unresolved: int
    simulation_only_count: int


@dataclass(frozen=True, slots=True)
class ClaimExplanationReport:
    """Unified, immutable claim-level explanation report combining PTP & MUE outputs."""

    claim_id: str | None
    date_of_service: str | None
    selected_quarter: str
    resolution_mode: str
    is_simulated: bool
    summary: ExplanationSummary
    total_edits: int
    total_conflicts: int
    total_bypassed: int
    total_unresolved: int
    explanations: tuple[EditExplanation, ...]
    overall_status: OverallClaimStatus
    limitation_note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize the report to plain JSON-compatible dictionaries."""
        return asdict(self)


def _sim_suffix(is_simulated: bool, note: str | None) -> str:
    if not is_simulated:
        return ""
    detail = f" ({note})" if note else ""
    return f" [SIMULATION ONLY — NOT historically accurate CMS adjudication.{detail}]"


def _format_ptp_text(r: PTPEvaluationResult) -> str:
    c1, c2 = r.column_1_code, r.column_2_code
    q = r.selected_quarter
    mi = r.modifier_indicator
    sim = _sim_suffix(r.is_simulated, r.limitation_note)

    if r.outcome == "PTP_CONFLICT":
        if r.bypass_status == "MODIFIER_NOT_ALLOWED":
            mods_note = (
                f" Submitted modifiers ({', '.join(r.column_2_modifiers)}) cannot override this edit."
                if r.column_2_modifiers
                else ""
            )
            return (
                f"Procedure {c1} and procedure {c2} triggered a CMS PTP edit for release {q} "
                f"({r.category}). The applicable modifier indicator is 0, so this edit does not "
                f"permit a modifier-based bypass.{mods_note}{sim}"
            )
        if r.bypass_status == "NO_APPLICABLE_MODIFIER":
            return (
                f"Procedure {c1} and procedure {c2} triggered a CMS PTP edit for release {q} "
                f"({r.category}). Modifier indicator is 1 (bypass allowed with an appropriate "
                f"NCCI-associated modifier), but no modifier was reported on the claim lines.{sim}"
            )
        if r.bypass_status == "INVALID_OR_UNSUPPORTED_MODIFIER":
            if r.matched_ncci_modifiers:
                return (
                    f"Procedure {c1} and procedure {c2} triggered a CMS PTP edit for release {q} "
                    f"({r.category}). Although NCCI-associated modifier(s) "
                    f"({', '.join(r.matched_ncci_modifiers)}) were present, the bypass validator "
                    f"rejected the override.{sim}"
                )
            reported = ", ".join(r.column_2_modifiers or r.column_1_modifiers) or "none"
            return (
                f"Procedure {c1} and procedure {c2} triggered a CMS PTP edit for release {q} "
                f"({r.category}). Modifier indicator is 1, but reported modifier(s) ({reported}) "
                f"are not supported NCCI-associated bypass modifiers.{sim}"
            )
        return (
            f"Procedure {c1} and procedure {c2} triggered a CMS PTP edit for release {q} "
            f"({r.category}, modifier indicator {mi}).{sim}"
        )

    if r.outcome == "NEEDS_MODIFIER_VALIDATION":
        mods = ", ".join(r.matched_ncci_modifiers) or "unspecified"
        return (
            f"Procedure {c1} and procedure {c2} matched a CMS PTP edit for release {q} "
            f"({r.category}, modifier indicator 1). NCCI-associated modifier(s) ({mods}) were "
            f"present, but clinical validity was not established. This result requires modifier "
            f"validation and is neither a confirmed violation nor a validated bypass.{sim}"
        )

    if r.outcome == "BYPASSED_CONFLICT":
        mods = ", ".join(r.matched_ncci_modifiers) or "unspecified"
        return (
            f"The CMS PTP edit for {c1} and {c2} (release {q}, modifier indicator 1) was "
            f"bypassed following successful validation of NCCI-associated modifier(s) ({mods}) "
            f"by the supplied bypass validator.{sim}"
        )

    if r.outcome == "NOT_APPLICABLE":
        return (
            f"CMS PTP pair {c1} and {c2} in release {q} carries modifier indicator 9 "
            f"(not applicable) and is not enforced as a PTP conflict.{sim}"
        )

    return (
        f"No applicable CMS PTP edit matched {c1} and {c2} in release {q} ({r.category}).{sim}"
    )


def _format_mue_text(r: MUEEvaluationResult) -> str:
    code = r.procedure_code or "UNKNOWN"
    q = r.selected_quarter
    sim = _sim_suffix(r.is_simulated, r.limitation_note)

    if r.outcome == "MUE_MAI1_EXCEEDED":
        return (
            f"Reported units ({r.reported_units}) for procedure {code} on this individual claim line "
            f"exceeded the CMS MAI 1 line-level MUE limit of {r.mue_value} (release {q}, "
            f"{r.category}).{sim}"
        )
    if r.outcome == "MUE_MAI2_EXCEEDED":
        return (
            f"Aggregated units ({r.aggregated_units}) for procedure {code} exceeded the CMS "
            f"MAI 2 absolute date-of-service policy MUE limit of {r.mue_value} (release {q}, "
            f"{r.category}) across {len(r.claim_line_ids)} line(s). MAI 2 edits are policy limits "
            f"and are not routinely bypassable.{sim}"
        )
    if r.outcome == "MUE_MAI3_EXCEEDED":
        return (
            f"Aggregated units ({r.aggregated_units}) for procedure {code} exceeded the CMS "
            f"MAI 3 date-of-service clinical MUE benchmark of {r.mue_value} (release {q}, "
            f"{r.category}) across {len(r.claim_line_ids)} line(s). MAI 3 edits are clinical "
            f"benchmarks and may be appealable with supporting documentation.{sim}"
        )
    if r.outcome == "MUE_NOT_EXCEEDED":
        units_used = r.aggregated_units if r.aggregated_units is not None else r.reported_units
        mai_part = f"MAI {r.mai_code}" if r.mai_code is not None else "MUE"
        return (
            f"Units ({units_used}) for procedure {code} did not exceed the CMS {mai_part} "
            f"limit of {r.mue_value} (release {q}, {r.category}).{sim}"
        )
    if r.outcome == "MISSING_UNITS":
        return (
            f"The MUE check for procedure {code} (release {q}, {r.category}, limit {r.mue_value}) "
            f"could not be conclusively evaluated because reported units of service were missing.{sim}"
        )
    if r.outcome == "MISSING_GROUPING_INFO":
        return (
            f"The MAI {r.mai_code} date-of-service MUE check for procedure {code} (release {q}, "
            f"{r.category}) could not be conclusively evaluated because required grouping "
            f"information (beneficiary, provider, or DOS) was unavailable.{sim}"
        )
    if r.outcome == "NO_APPLICABLE_MUE_RULE":
        return (
            f"No public CMS MUE rule was found for procedure {code} in release {q} ({r.category}). "
            f"The code may have no MUE, may be deleted in this release, or may carry a confidential "
            f"CMS MUE value.{sim}"
        )
    return (
        f"The MUE check for procedure {code} (release {q}, {r.category}) could not be "
        f"conclusively evaluated (reason: {r.reason_code}).{sim}"
    )


def _explain_ptp(r: PTPEvaluationResult) -> EditExplanation:
    return EditExplanation(
        edit_type="PTP",
        claim_id=r.claim_id,
        rule_id=r.rule_id,
        affected_line_ids=(r.column_1_line_id, r.column_2_line_id),
        procedure_codes=(r.column_1_code, r.column_2_code),
        date_of_service=r.date_of_service,
        selected_quarter=r.selected_quarter,
        category=r.category,
        outcome=r.outcome,
        reason_code=r.reason_code,
        human_readable_explanation=_format_ptp_text(r),
        rule_parameters={
            "modifier_indicator": r.modifier_indicator,
            "bypass_status": r.bypass_status,
            "column_1_modifiers": list(r.column_1_modifiers),
            "column_2_modifiers": list(r.column_2_modifiers),
            "matched_ncci_modifiers": list(r.matched_ncci_modifiers),
        },
        provenance={
            "source_filename": r.source_filename,
            "source_sha256": r.source_sha256,
            "rule_rationale": r.rule_rationale,
            "effective_date": r.rule_effective_date,
            "deletion_date": r.rule_deletion_date,
        },
        simulation_metadata={
            "resolution_mode": r.resolution_mode,
            "is_simulated": r.is_simulated,
            "limitation_note": r.limitation_note,
        },
    )


def _explain_mue(r: MUEEvaluationResult) -> EditExplanation:
    return EditExplanation(
        edit_type="MUE",
        claim_id=r.claim_id,
        rule_id=r.rule_id,
        affected_line_ids=r.claim_line_ids,
        procedure_codes=(r.procedure_code,) if r.procedure_code else (),
        date_of_service=r.date_of_service,
        selected_quarter=r.selected_quarter,
        category=r.category,
        outcome=r.outcome,
        reason_code=r.reason_code,
        human_readable_explanation=_format_mue_text(r),
        rule_parameters={
            "mue_value": r.mue_value,
            "mai_code": r.mai_code,
            "mai_label": r.mai_label,
            "mai_adjudication_type": r.mai_adjudication_type,
            "reported_units": r.reported_units,
            "aggregated_units": r.aggregated_units,
            "beneficiary_id": r.beneficiary_id,
            "provider_id": r.provider_id,
        },
        provenance={
            "source_filename": r.source_filename,
            "source_sha256": r.source_sha256,
            "rule_rationale": r.rationale,
            "aggregation_scope_note": r.aggregation_scope_note,
        },
        simulation_metadata={
            "resolution_mode": r.resolution_mode,
            "is_simulated": r.is_simulated,
            "limitation_note": r.limitation_note,
        },
    )


def _compute_overall_status(conflicts: int, bypassed: int, unresolved: int) -> OverallClaimStatus:
    active_categories = (conflicts > 0) + (bypassed > 0) + (unresolved > 0)
    if active_categories >= 2:
        return "MIXED_OUTCOMES"
    if conflicts > 0:
        return "EDITS_DETECTED"
    if unresolved > 0:
        return "UNRESOLVED_EVALUATIONS"
    if bypassed > 0:
        return "BYPASSED_EDITS_ONLY"
    return "NO_DETECTED_EDITS"


class ExplanationBuilder:
    """Builds unified, auditable claim-level explanations from PTP & MUE reports."""

    def build(
        self,
        ptp_report: ClaimPTPReport | None = None,
        mue_report: MUEReport | None = None,
        *,
        include_non_violating: bool = True,
    ) -> ClaimExplanationReport:
        if ptp_report is None and mue_report is None:
            raise ValueError("At least one of ptp_report or mue_report must be provided")

        # Validate consistency when combining both reports
        if ptp_report is not None and mue_report is not None:
            if ptp_report.selected_quarter != mue_report.selected_quarter:
                raise ValueError(
                    f"Cannot combine PTP ({ptp_report.selected_quarter}) and MUE "
                    f"({mue_report.selected_quarter}) reports from different quarters."
                )
            if ptp_report.resolution_mode != mue_report.resolution_mode or (
                ptp_report.is_simulated != mue_report.is_simulated
            ):
                raise ValueError(
                    "Cannot combine STRICT and SIMULATION evaluation reports into one claim explanation."
                )
            mue_claim_ids = {
                cid for r in mue_report.results for cid in r.claim_ids if cid
            }
            if ptp_report.claim_id and mue_claim_ids and (
                len(mue_claim_ids) > 1 or ptp_report.claim_id not in mue_claim_ids
            ):
                raise ValueError(
                    f"Cannot combine PTP report for claim {ptp_report.claim_id!r} with MUE "
                    f"report covering claim(s) {sorted(mue_claim_ids)}."
                )

        selected_quarter = (
            ptp_report.selected_quarter if ptp_report is not None else mue_report.selected_quarter  # type: ignore[union-attr]
        )
        resolution_mode = (
            ptp_report.resolution_mode if ptp_report is not None else mue_report.resolution_mode  # type: ignore[union-attr]
        )
        is_simulated = (
            ptp_report.is_simulated if ptp_report is not None else mue_report.is_simulated  # type: ignore[union-attr]
        )
        limitation_note = (
            ptp_report.limitation_note
            if (ptp_report is not None and ptp_report.limitation_note is not None)
            else (mue_report.limitation_note if mue_report is not None else None)
        )

        # Determine claim_id & DOS without inventing missing identifiers
        claim_id: str | None = ptp_report.claim_id if ptp_report is not None else None
        dos: str | None = ptp_report.date_of_service if ptp_report is not None else None
        if mue_report is not None:
            mue_cids = {cid for r in mue_report.results for cid in r.claim_ids if cid}
            if claim_id is None and len(mue_cids) == 1:
                claim_id = next(iter(mue_cids))
            mue_dos = {r.date_of_service for r in mue_report.results if r.date_of_service}
            if dos is None and len(mue_dos) == 1:
                dos = next(iter(mue_dos))

        # Convert and deduplicate exact duplicate explanation records
        explanations: list[EditExplanation] = []
        seen_keys: set[tuple[Any, ...]] = set()
        skipped_non_violating = (
            getattr(mue_report, "skipped_non_violating_count", 0)
            if mue_report is not None
            else 0
        )

        def _append_unique(exp: EditExplanation) -> None:
            key = (
                exp.edit_type,
                exp.rule_id,
                exp.affected_line_ids,
                exp.procedure_codes,
                exp.outcome,
                exp.reason_code,
            )
            if key not in seen_keys:
                seen_keys.add(key)
                explanations.append(exp)

        if ptp_report is not None:
            for pr in ptp_report.results:
                if not include_non_violating and pr.outcome in ("NOT_APPLICABLE", "NO_MATCHING_PTP_EDIT"):
                    skipped_non_violating += 1
                    continue
                _append_unique(_explain_ptp(pr))

        if mue_report is not None:
            for mr in mue_report.results:
                if not include_non_violating and mr.outcome in _MUE_NON_VIOLATING_OUTCOMES:
                    skipped_non_violating += 1
                    continue
                _append_unique(_explain_mue(mr))

        # Compute exact summary counts (including skipped non-violating evaluations)
        ptp_conflicts = 0
        ptp_bypasses = 0
        ptp_unresolved = 0
        mue_mai1 = 0
        mue_mai2 = 0
        mue_mai3 = 0
        mue_unresolved = 0
        non_violating = skipped_non_violating
        sim_count = skipped_non_violating if is_simulated else 0

        for exp in explanations:
            if exp.simulation_metadata.get("is_simulated"):
                sim_count += 1
            if exp.edit_type == "PTP":
                if exp.outcome == "PTP_CONFLICT":
                    ptp_conflicts += 1
                elif exp.outcome == "BYPASSED_CONFLICT":
                    ptp_bypasses += 1
                elif exp.outcome == "NEEDS_MODIFIER_VALIDATION":
                    ptp_unresolved += 1
                else:
                    non_violating += 1
            else:
                if exp.outcome == "MUE_MAI1_EXCEEDED":
                    mue_mai1 += 1
                elif exp.outcome == "MUE_MAI2_EXCEEDED":
                    mue_mai2 += 1
                elif exp.outcome == "MUE_MAI3_EXCEEDED":
                    mue_mai3 += 1
                elif exp.outcome in _MUE_UNRESOLVED_OUTCOMES:
                    mue_unresolved += 1
                elif exp.outcome in _MUE_NON_VIOLATING_OUTCOMES:
                    non_violating += 1
                else:
                    mue_unresolved += 1

        total_conflicts = ptp_conflicts + mue_mai1 + mue_mai2 + mue_mai3
        total_unresolved = ptp_unresolved + mue_unresolved
        total_edits = len(explanations) + skipped_non_violating

        summary = ExplanationSummary(
            total_edits=total_edits,
            total_conflicts=total_conflicts,
            total_bypassed=ptp_bypasses,
            total_unresolved=total_unresolved,
            total_non_violating=non_violating,
            ptp_conflicts=ptp_conflicts,
            ptp_bypasses=ptp_bypasses,
            ptp_unresolved=ptp_unresolved,
            mue_mai1_violations=mue_mai1,
            mue_mai2_violations=mue_mai2,
            mue_mai3_violations=mue_mai3,
            mue_unresolved=mue_unresolved,
            simulation_only_count=sim_count,
        )

        return ClaimExplanationReport(
            claim_id=claim_id,
            date_of_service=dos,
            selected_quarter=selected_quarter,
            resolution_mode=resolution_mode,
            is_simulated=is_simulated,
            summary=summary,
            total_edits=summary.total_edits,
            total_conflicts=summary.total_conflicts,
            total_bypassed=summary.total_bypassed,
            total_unresolved=summary.total_unresolved,
            explanations=tuple(explanations),
            overall_status=_compute_overall_status(total_conflicts, ptp_bypasses, total_unresolved),
            limitation_note=limitation_note,
        )
