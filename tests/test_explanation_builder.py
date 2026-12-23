"""Comprehensive unit tests for Stage 5 ExplanationBuilder (fast, synthetic/mock inputs)."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from backend.services.explanation_builder import ExplanationBuilder
from backend.services.mue_evaluator import MUEEvaluationResult, MUEReport
from backend.services.ptp_evaluator import ClaimPTPReport, PTPEvaluationResult

SHA_A = "a" * 64
SHA_B = "b" * 64


def _ptp_res(
    *,
    claim_id: str = "CLM-1",
    l1: str = "L1",
    l2: str = "L2",
    c1: str = "49592",
    c2: str = "49591",
    mod_ind: str = "0",
    outcome: str = "PTP_CONFLICT",
    bypass_status: str = "MODIFIER_NOT_ALLOWED",
    reason: str = "PTP_MOD_IND_0_NO_BYPASS_ALLOWED",
    c2_mods: tuple[str, ...] = (),
    matched_mods: tuple[str, ...] = (),
    quarter: str = "2027_Q1",
    mode: str = "STRICT",
    is_sim: bool = False,
    note: str | None = None,
) -> PTPEvaluationResult:
    return PTPEvaluationResult(
        claim_id=claim_id,
        column_1_line_id=l1,
        column_2_line_id=l2,
        column_1_code=c1,
        column_2_code=c2,
        rule_id=f"PTP:{quarter}:practitioner:{c1}:{c2}:2027-01-01:ACTIVE",
        modifier_indicator=mod_ind,
        date_of_service="2027-01-15" if not is_sim else "2009-06-15",
        selected_quarter=quarter,
        category="practitioner",
        outcome=outcome,  # type: ignore[arg-type]
        bypass_status=bypass_status,  # type: ignore[arg-type]
        reason_code=reason,
        column_1_modifiers=(),
        column_2_modifiers=c2_mods,
        matched_ncci_modifiers=matched_mods,
        rule_effective_date="2027-01-01",
        rule_deletion_date=None,
        rule_rationale="CPT Manual coding instruction",
        source_filename="ccipra-v330r0-f3.txt",
        source_sha256=SHA_A,
        resolution_mode=mode,
        is_simulated=is_sim,
        limitation_note=note,
    )


def _ptp_report(
    results: tuple[PTPEvaluationResult, ...],
    *,
    claim_id: str | None = "CLM-1",
    quarter: str = "2027_Q1",
    mode: str = "STRICT",
    is_sim: bool = False,
    note: str | None = None,
) -> ClaimPTPReport:
    return ClaimPTPReport(
        claim_id=claim_id,
        selected_quarter=quarter,
        date_of_service="2027-01-15" if not is_sim else "2009-06-15",
        category="practitioner",
        resolution_mode=mode,
        is_simulated=is_sim,
        evaluated_line_count=len(results),
        skipped_missing_code_count=0,
        results=results,
        limitation_note=note,
    )


def _mue_res(
    *,
    claim_id: str = "CLM-1",
    line_ids: tuple[str, ...] = ("L1",),
    code: str | None = "99486",
    reported: int | None = 5,
    agg: int | None = 5,
    mue_val: int | None = 4,
    mai: int | None = 1,
    outcome: str = "MUE_MAI1_EXCEEDED",
    reason: str = "MUE_MAI1_LINE_UNITS_EXCEEDED",
    quarter: str = "2027_Q1",
    mode: str = "STRICT",
    is_sim: bool = False,
    note: str | None = None,
) -> MUEEvaluationResult:
    mai_type = {1: "LINE_LEVEL_EDIT", 2: "ABSOLUTE_POLICY_DOS_EDIT", 3: "CLINICAL_BENCHMARK_DOS_EDIT"}.get(mai or 0, "NONE")
    mai_label = {1: "1 Line Edit", 2: "2 Date of Service Edit: Policy", 3: "3 Date of Service Edit: Clinical"}.get(mai or 0)
    return MUEEvaluationResult(
        claim_id=claim_id,
        claim_ids=(claim_id,),
        claim_line_ids=line_ids,
        beneficiary_id="BENE-1",
        provider_id="NPI-1",
        procedure_code=code,
        reported_units=reported,
        aggregated_units=agg,
        mue_value=mue_val,
        mai_code=mai,
        mai_label=mai_label,
        mai_adjudication_type=mai_type,  # type: ignore[arg-type]
        date_of_service="2027-01-15" if not is_sim else "2009-06-15",
        selected_quarter=quarter,
        category="practitioner",
        rule_id=f"MUE:{quarter}:practitioner:{code}:MAI{mai}" if mue_val is not None else None,
        outcome=outcome,  # type: ignore[arg-type]
        reason_code=reason,
        rationale="CMS Policy" if mue_val is not None else None,
        source_filename="MCR_MUE_PractitionerServices_Eff_01-01-2027_R1.csv" if mue_val is not None else None,
        source_sha256=SHA_B if mue_val is not None else None,
        aggregation_scope_note="SINGLE_CLAIM_SCOPE",
        resolution_mode=mode,
        is_simulated=is_sim,
        limitation_note=note,
    )


def _mue_report(
    results: tuple[MUEEvaluationResult, ...],
    *,
    quarter: str = "2027_Q1",
    mode: str = "STRICT",
    is_sim: bool = False,
    note: str | None = None,
) -> MUEReport:
    return MUEReport(
        selected_quarter=quarter,
        category="practitioner",
        aggregation_scope="SINGLE_CLAIM",
        resolution_mode=mode,
        is_simulated=is_sim,
        evaluated_line_count=len(results),
        results=results,
        limitation_note=note,
    )


@pytest.fixture
def builder() -> ExplanationBuilder:
    return ExplanationBuilder()


def test_ptp_explanations_for_all_outcomes(builder: ExplanationBuilder) -> None:
    ptp = _ptp_report((
        _ptp_res(l1="L1", l2="L2", c1="49592", c2="49591", mod_ind="0", outcome="PTP_CONFLICT", bypass_status="MODIFIER_NOT_ALLOWED", c2_mods=("59",)),
        _ptp_res(l1="L3", l2="L4", c1="0008U", c2="0531U", mod_ind="1", outcome="NEEDS_MODIFIER_VALIDATION", bypass_status="POTENTIAL_BYPASS_UNVERIFIED", reason="PTP_MOD_IND_1_NEEDS_DOCUMENTATION_VALIDATION", c2_mods=("XE",), matched_mods=("XE",)),
        _ptp_res(l1="L5", l2="L6", c1="33274", c2="33227", mod_ind="1", outcome="BYPASSED_CONFLICT", bypass_status="VALIDATED_BYPASS", reason="PTP_MOD_IND_1_VALIDATED_BYPASS", c2_mods=("XS",), matched_mods=("XS",)),
        _ptp_res(l1="L7", l2="L8", c1="88108", c2="88162", mod_ind="9", outcome="NOT_APPLICABLE", bypass_status="EDIT_NOT_APPLICABLE", reason="PTP_MOD_IND_9_NOT_APPLICABLE"),
    ))
    rep = builder.build(ptp_report=ptp)
    assert rep.overall_status == "MIXED_OUTCOMES"
    assert rep.summary.ptp_conflicts == 1
    assert rep.summary.ptp_bypasses == 1
    assert rep.summary.ptp_unresolved == 1
    assert rep.summary.total_non_violating == 1

    by_pair = {e.procedure_codes: e for e in rep.explanations}
    assert "modifier indicator is 0" in by_pair[("49592", "49591")].human_readable_explanation
    assert "requires modifier validation" in by_pair[("0008U", "0531U")].human_readable_explanation
    assert "validated bypass" not in by_pair[("0008U", "0531U")].human_readable_explanation.lower() or "neither a confirmed violation nor a validated bypass" in by_pair[("0008U", "0531U")].human_readable_explanation
    assert "bypassed following successful validation" in by_pair[("33274", "33227")].human_readable_explanation
    assert "not applicable" in by_pair[("88108", "88162")].human_readable_explanation
    assert by_pair[("49592", "49591")].provenance["source_sha256"] == SHA_A
    assert by_pair[("49592", "49591")].selected_quarter == "2027_Q1"


def test_mue_mai1_mai2_mai3_and_missing_data_explanations(builder: ExplanationBuilder) -> None:
    mue = _mue_report((
        _mue_res(line_ids=("L1",), code="99486", reported=5, agg=5, mue_val=4, mai=1, outcome="MUE_MAI1_EXCEEDED", reason="MUE_MAI1_LINE_UNITS_EXCEEDED"),
        _mue_res(line_ids=("L2", "L3"), code="0001U", reported=None, agg=2, mue_val=1, mai=2, outcome="MUE_MAI2_EXCEEDED", reason="MUE_MAI2_DOS_POLICY_EXCEEDED_NON_BYPASSABLE"),
        _mue_res(line_ids=("L4", "L5"), code="0002M", reported=None, agg=2, mue_val=1, mai=3, outcome="MUE_MAI3_EXCEEDED", reason="MUE_MAI3_DOS_CLINICAL_EXCEEDED_APPEALABLE"),
        _mue_res(line_ids=("L6",), code="85025", reported=None, agg=None, mue_val=1, mai=2, outcome="MISSING_UNITS", reason="MUE_MISSING_REPORTED_UNITS"),
        _mue_res(line_ids=("L7",), code="80053", reported=2, agg=None, mue_val=1, mai=3, outcome="MISSING_GROUPING_INFO", reason="MUE_DOS_MISSING_GROUPING_KEY"),
        _mue_res(line_ids=("L8",), code="ZZZZZ", reported=1, agg=None, mue_val=None, mai=None, outcome="NO_APPLICABLE_MUE_RULE", reason="MUE_RULE_NOT_FOUND_IN_RELEASE"),
    ))
    rep = builder.build(mue_report=mue)
    assert rep.summary.mue_mai1_violations == 1
    assert rep.summary.mue_mai2_violations == 1
    assert rep.summary.mue_mai3_violations == 1
    assert rep.summary.mue_unresolved == 2
    assert rep.summary.total_conflicts == 3
    assert rep.summary.total_non_violating == 1
    assert rep.overall_status == "MIXED_OUTCOMES"

    by_code = {e.procedure_codes[0]: e for e in rep.explanations}
    assert "individual claim line" in by_code["99486"].human_readable_explanation
    assert "MAI 2" in by_code["0001U"].human_readable_explanation and "not routinely bypassable" in by_code["0001U"].human_readable_explanation
    assert "MAI 3" in by_code["0002M"].human_readable_explanation and "appealable" in by_code["0002M"].human_readable_explanation
    assert by_code["0002M"].affected_line_ids == ("L4", "L5")
    assert "units of service were missing" in by_code["85025"].human_readable_explanation
    assert "grouping information" in by_code["80053"].human_readable_explanation
    assert "No public CMS MUE rule" in by_code["ZZZZZ"].human_readable_explanation
    assert by_code["99486"].provenance["source_sha256"] == SHA_B


def test_combined_ptp_and_mue_report_and_deduplication(builder: ExplanationBuilder) -> None:
    dup_ptp = _ptp_res(l1="L1", l2="L2", c1="49592", c2="49591", mod_ind="0")
    ptp = _ptp_report((dup_ptp, dup_ptp))  # duplicate should collapse to 1
    mue = _mue_report((_mue_res(line_ids=("L3",), code="99486", reported=4, agg=4, mue_val=4, mai=1, outcome="MUE_NOT_EXCEEDED", reason="MUE_MAI1_WITHIN_LINE_LIMIT"),))
    rep = builder.build(ptp_report=ptp, mue_report=mue)
    assert rep.total_edits == 2
    assert rep.summary.ptp_conflicts == 1
    assert rep.summary.total_non_violating == 1
    assert rep.overall_status == "EDITS_DETECTED"
    assert isinstance(rep.to_dict(), dict)

    # Immutable dataclasses
    with pytest.raises(FrozenInstanceError):
        rep.overall_status = "NO_DETECTED_EDITS"  # type: ignore[misc]


def test_unresolved_only_never_called_clean(builder: ExplanationBuilder) -> None:
    ptp = _ptp_report((_ptp_res(mod_ind="1", outcome="NEEDS_MODIFIER_VALIDATION", bypass_status="POTENTIAL_BYPASS_UNVERIFIED", reason="PTP_MOD_IND_1_NEEDS_DOCUMENTATION_VALIDATION", matched_mods=("59",)),))
    rep = builder.build(ptp_report=ptp)
    assert rep.overall_status == "UNRESOLVED_EVALUATIONS"
    assert rep.total_conflicts == 0
    assert rep.total_unresolved == 1


def test_bypassed_only_and_empty_reports(builder: ExplanationBuilder) -> None:
    bypassed = builder.build(
        ptp_report=_ptp_report((_ptp_res(mod_ind="1", outcome="BYPASSED_CONFLICT", bypass_status="VALIDATED_BYPASS", reason="PTP_MOD_IND_1_VALIDATED_BYPASS", matched_mods=("XE",)),))
    )
    assert bypassed.overall_status == "BYPASSED_EDITS_ONLY"

    empty = builder.build(ptp_report=_ptp_report(()), mue_report=_mue_report(()))
    assert empty.total_edits == 0
    assert empty.overall_status == "NO_DETECTED_EDITS"


def test_simulation_warning_and_cross_report_guards(builder: ExplanationBuilder) -> None:
    sim_ptp = _ptp_report(
        (_ptp_res(mode="SIMULATION", is_sim=True, note="SIMULATION ONLY"),),
        mode="SIMULATION",
        is_sim=True,
        note="SIMULATION ONLY",
    )
    rep = builder.build(ptp_report=sim_ptp)
    assert rep.is_simulated is True
    assert rep.summary.simulation_only_count == 1
    assert "SIMULATION ONLY" in rep.explanations[0].human_readable_explanation
    assert "NOT historically accurate" in rep.explanations[0].human_readable_explanation

    # Reject mismatched quarters
    with pytest.raises(ValueError, match="different quarters"):
        builder.build(
            ptp_report=_ptp_report((), quarter="2026_Q4"),
            mue_report=_mue_report((), quarter="2027_Q1"),
        )

    # Reject mixing STRICT and SIMULATION
    with pytest.raises(ValueError, match="STRICT and SIMULATION"):
        builder.build(
            ptp_report=_ptp_report((), mode="STRICT", is_sim=False),
            mue_report=_mue_report((), mode="SIMULATION", is_sim=True),
        )

    # Reject mixing different claim IDs
    with pytest.raises(ValueError, match="Cannot combine PTP report"):
        builder.build(
            ptp_report=_ptp_report((), claim_id="CLM-A"),
            mue_report=_mue_report((_mue_res(claim_id="CLM-B"),)),
        )

    # Reject neither report provided
    with pytest.raises(ValueError, match="At least one"):
        builder.build()


def test_sparse_mode_skips_only_non_violating_and_preserves_counts(builder: ExplanationBuilder) -> None:
    ptp_rep = _ptp_report(
        (
            _ptp_res(outcome="PTP_CONFLICT", bypass_status="MODIFIER_NOT_ALLOWED"),
            _ptp_res(c1="0008U", c2="0531U", mod_ind="1", outcome="NEEDS_MODIFIER_VALIDATION", bypass_status="POTENTIAL_BYPASS_UNVERIFIED", reason="PTP_MOD_IND_1_NEEDS_DOCUMENTATION_VALIDATION", matched_mods=("XE",)),
            _ptp_res(c1="11111", c2="22222", mod_ind="1", outcome="BYPASSED_CONFLICT", bypass_status="VALIDATED_BYPASS", reason="PTP_MOD_IND_1_VALIDATED_BYPASS", matched_mods=("XS",)),
            _ptp_res(c1="88108", c2="88162", mod_ind="9", outcome="NOT_APPLICABLE", bypass_status="EDIT_NOT_APPLICABLE", reason="PTP_MOD_IND_9_NOT_APPLICABLE"),
        )
    )
    mue_rep = _mue_report(
        (
            _mue_res(line_ids=("L1",), code="99486", outcome="MUE_MAI1_EXCEEDED", mai=1, reported=5, agg=5, mue_val=4),
            _mue_res(line_ids=("L2",), code="99486", outcome="MUE_NOT_EXCEEDED", mai=1, reported=1, agg=1, mue_val=4),
            _mue_res(line_ids=("L3",), code="NOPE1", outcome="NO_APPLICABLE_MUE_RULE", mai=None, reported=1, agg=None, mue_val=None),
            _mue_res(line_ids=("L4",), code="0001U", outcome="MISSING_UNITS", mai=2, reported=None, agg=None, mue_val=1),
        )
    )

    verbose = builder.build(ptp_report=ptp_rep, mue_report=mue_rep)  # default include_non_violating=True
    sparse = builder.build(ptp_report=ptp_rep, mue_report=mue_rep, include_non_violating=False)

    assert len(verbose.explanations) == 8
    assert len(sparse.explanations) == 5  # keeps conflict, mod-val, bypass, MAI1, MISSING_UNITS
    assert sparse.summary == verbose.summary
    assert sparse.overall_status == verbose.overall_status
    assert sparse.summary.total_edits == 8
    assert sparse.summary.total_non_violating == 3
    assert all(e.provenance["source_sha256"] for e in sparse.explanations)
