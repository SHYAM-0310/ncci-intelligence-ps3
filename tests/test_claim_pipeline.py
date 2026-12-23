"""Comprehensive unit & CMS-grounded end-to-end tests for Stage 6 ClaimProcessingPipeline."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from backend.models.claim_schema import CanonicalClaimLine
from backend.models.rule_models import MUERule, PTPRule, RuleVersionSnapshot, TableMetadata
from backend.services.claim_pipeline import ClaimProcessingPipeline
from backend.services.explanation_builder import ExplanationBuilder
from backend.services.mue_evaluator import MUEEvaluator
from backend.services.ptp_evaluator import PTPEvaluator
from backend.services.quarter_resolver import QuarterResolver
from backend.services.rule_repository import RuleRepository


def _line(
    claim_id: str,
    line_id: str,
    code: str | None,
    *,
    units: int | None = 1,
    dos: str | None = "2027-01-15",
    mod1: str | None = None,
    bene: str = "BENE-1",
    prov: str | None = "NPI-1",
    claim_type: str = "carrier",
) -> CanonicalClaimLine:
    return CanonicalClaimLine(
        claim_id=claim_id,
        claim_line_id=line_id,
        beneficiary_id=bene,
        provider_id=prov,
        date_of_service=dos,
        procedure_code=code,
        claim_type=claim_type,
        source_dataset="unit_test",
        modifier_1=mod1,
        units=units,
    )


class _MockPipelineRepo:
    """Lightweight mock RuleRepository covering PTP + MUE across Q4 2026 & Q1 2027."""

    def __init__(self) -> None:
        self.is_loaded = False
        self.lookup_calls = 0

        def _tmeta(rt: str, q: str, cat: str) -> TableMetadata:
            return TableMetadata(rt, q, cat, "vtest" if rt == "ptp" else None, 1, 1, 0, 0, "m", "0" * 64, "complete")  # type: ignore[arg-type]

        self.snapshot = RuleVersionSnapshot(
            snapshot_id="mock_pipe_snap",
            loaded_at_utc="2026-12-23T00:00:00+00:00",
            quarter_windows={"2026_Q4": ("2026-10-01", "2027-01-01"), "2027_Q1": ("2027-01-01", "2027-04-01")},
            ptp_metadata={
                (q, c): _tmeta("ptp", q, c) for q in ("2026_Q4", "2027_Q1") for c in ("practitioner", "hospital")
            },
            mue_metadata={
                (q, c): _tmeta("mue", q, c) for q in ("2026_Q4", "2027_Q1") for c in ("practitioner", "hospital", "dme")
            },
        )
        self._ptp = {
            ("2027_Q1", "practitioner", "49592", "49591"): (self._mk_ptp("49592", "49591", "0", "2027_Q1", "practitioner", "2027-01-01", None),),
            ("2026_Q4", "practitioner", "49591", "49592"): (self._mk_ptp("49591", "49592", "0", "2026_Q4", "practitioner", "2023-01-01", None),),
            ("2027_Q1", "practitioner", "0008U", "0531U"): (self._mk_ptp("0008U", "0531U", "1", "2027_Q1", "practitioner", "2027-01-01", None),),
            ("2027_Q1", "hospital", "49592", "49591"): (self._mk_ptp("49592", "49591", "0", "2027_Q1", "hospital", "2027-01-01", None),),
        }
        self._mue = {
            ("2027_Q1", "practitioner", "99486"): self._mk_mue("99486", 4, 1, "2027_Q1", "practitioner"),
            ("2027_Q1", "practitioner", "0001U"): self._mk_mue("0001U", 1, 2, "2027_Q1", "practitioner"),
            ("2027_Q1", "practitioner", "0002M"): self._mk_mue("0002M", 1, 3, "2027_Q1", "practitioner"),
            ("2027_Q1", "hospital", "99486"): self._mk_mue("99486", 3, 1, "2027_Q1", "hospital"),
            ("2026_Q4", "dme", "L6034"): self._mk_mue("L6034", 2, 2, "2026_Q4", "dme"),
            ("2027_Q1", "dme", "L6034"): self._mk_mue("L6034", 5, 3, "2027_Q1", "dme"),
        }

    @staticmethod
    def _mk_ptp(c1: str, c2: str, m: str, q: str, cat: str, eff: str, dele: str | None) -> PTPRule:
        qs, qe = ("2026-10-01", "2027-01-01") if q == "2026_Q4" else ("2027-01-01", "2027-04-01")
        return PTPRule(c1, c2, m, eff, dele, False, "CMS rationale", cat, q, "vtest", qs, qe, "ptp.txt", "ptp.zip", "a" * 64)  # type: ignore[arg-type]

    @staticmethod
    def _mk_mue(code: str, val: int, mai: int, q: str, cat: str) -> MUERule:
        qs, qe = ("2026-10-01", "2027-01-01") if q == "2026_Q4" else ("2027-01-01", "2027-04-01")
        lbl = {1: "1 Line Edit", 2: "2 Date of Service Edit: Policy", 3: "3 Date of Service Edit: Clinical"}[mai]
        return MUERule(code, val, mai, lbl, "CMS policy", cat, q, qs, qe, "mue.csv", "b" * 64)  # type: ignore[arg-type]

    def get_ptp_history(self, q: str, cat: str, c1: str, c2: str) -> tuple[PTPRule, ...]:
        self.lookup_calls += 1
        return self._ptp.get((q, cat, c1, c2), ())

    def get_applicable_ptp_rules(self, q: str, cat: str, c1: str, c2: str, dos: str, *, exclude_not_applicable: bool = True) -> tuple[PTPRule, ...]:
        return tuple(r for r in self.get_ptp_history(q, cat, c1, c2) if r.is_effective_on(dos, exclude_not_applicable=exclude_not_applicable))

    def get_mue_rule(self, q: str, cat: str, code: str) -> MUERule | None:
        self.lookup_calls += 1
        return self._mue.get((q, cat, code))


@pytest.fixture
def pipeline_env() -> tuple[ClaimProcessingPipeline, _MockPipelineRepo]:
    repo = _MockPipelineRepo()
    pipe = ClaimProcessingPipeline(
        repository=repo,  # type: ignore[arg-type]
        quarter_resolver=QuarterResolver(repo),  # type: ignore[arg-type]
        ptp_evaluator=PTPEvaluator(repo),  # type: ignore[arg-type]
        mue_evaluator=MUEEvaluator(repo),  # type: ignore[arg-type]
        explanation_builder=ExplanationBuilder(),
    )
    return pipe, repo


def test_combined_ptp_and_mue_claim_and_json_serialization(pipeline_env: tuple[ClaimProcessingPipeline, _MockPipelineRepo]) -> None:
    pipe, _ = pipeline_env
    lines = [
        _line("C1", "L1", "49592", units=1),
        _line("C1", "L2", "49591", units=1, mod1="59"),
        _line("C1", "L3", "99486", units=5),
    ]
    res = pipe.process_claim(lines, "practitioner")
    assert res.processing_status == "EDITS_DETECTED"
    assert res.selected_quarter == "2027_Q1"
    assert res.resolution_mode == "STRICT"
    assert res.is_simulated is False
    assert res.summary_counts["ptp_conflicts"] == 1
    assert res.summary_counts["mue_mai1_violations"] == 1
    assert res.summary_counts["total_conflicts"] == 2
    assert res.summary_counts["total_non_violating"] == 2  # 49592 & 49591 have no mock MUE entry
    assert res.explanation_report is not None and len(res.explanation_report.explanations) == 4
    assert isinstance(res.to_dict(), dict)
    with pytest.raises(FrozenInstanceError):
        res.processing_status = "NO_DETECTED_EDITS"  # type: ignore[misc]


def test_q4_to_q1_transition_and_dme_mue_only(pipeline_env: tuple[ClaimProcessingPipeline, _MockPipelineRepo]) -> None:
    pipe, _ = pipeline_env
    # Practitioner orientation reversal across Q4 2026 -> Q1 2027
    q4 = pipe.process_claim([_line("C-Q4", "L1", "49592", dos="2026-12-31"), _line("C-Q4", "L2", "49591", dos="2026-12-31")], "practitioner")
    q1 = pipe.process_claim([_line("C-Q1", "L1", "49592", dos="2027-01-01"), _line("C-Q1", "L2", "49591", dos="2027-01-01")], "practitioner")
    assert q4.selected_quarter == "2026_Q4" and q4.ptp_report.results[0].column_1_code == "49591"  # type: ignore[union-attr]
    assert q1.selected_quarter == "2027_Q1" and q1.ptp_report.results[0].column_1_code == "49592"  # type: ignore[union-attr]

    # DME runs MUE only (ptp_report is None!)
    dme_q4 = pipe.process_claim([_line("D-Q4", "L1", "L6034", units=3, dos="2026-12-31", claim_type="dme")], "dme")
    dme_q1 = pipe.process_claim([_line("D-Q1", "L1", "L6034", units=3, dos="2027-01-01", claim_type="dme")], "dme")
    assert dme_q4.ptp_report is None and dme_q4.processing_status == "EDITS_DETECTED"
    assert dme_q1.ptp_report is None and dme_q1.processing_status == "NO_DETECTED_EDITS"

    # Hospital category uses hospital MUE limit (3 instead of 4)
    hosp = pipe.process_claim([_line("H1", "L1", "99486", units=4, claim_type="outpatient")], "hospital")
    assert hosp.summary_counts["mue_mai1_violations"] == 1


def test_historical_dos_rejected_and_explicit_simulation_labeled(pipeline_env: tuple[ClaimProcessingPipeline, _MockPipelineRepo]) -> None:
    pipe, _ = pipeline_env
    lines = [_line("C-HIST", "L1", "49592", dos="2009-06-15"), _line("C-HIST", "L2", "49591", dos="2009-06-15")]
    strict = pipe.process_claim(lines, "practitioner")
    assert strict.processing_status == "INVALID_CLAIM_INPUT"
    assert "2008_Q1..2010_Q4" in strict.validation_issues[0]

    sim = pipe.process_claim(lines, "practitioner", simulation_quarter="2027_Q1")
    assert sim.is_simulated is True
    assert sim.resolution_mode == "SIMULATION"
    assert sim.date_of_service == "2009-06-15"
    assert sim.selected_quarter == "2027_Q1"
    assert sim.summary_counts["ptp_conflicts"] == 1
    assert sim.summary_counts["simulation_only_count"] >= 1


def test_validation_guards_and_unresolved_propagation(pipeline_env: tuple[ClaimProcessingPipeline, _MockPipelineRepo]) -> None:
    pipe, _ = pipeline_env
    assert pipe.process_claim([], "practitioner").processing_status == "INVALID_CLAIM_INPUT"
    assert pipe.process_claim([_line("", "L1", "99486")], "practitioner").processing_status == "INVALID_CLAIM_INPUT"
    assert pipe.process_claim([_line("A", "L1", "99486"), _line("B", "L2", "99486")], "practitioner").processing_status == "INVALID_CLAIM_INPUT"
    assert pipe.process_claim([_line("A", "L1", "99486", dos="2027-01-10"), _line("A", "L2", "99486", dos="2027-01-11")], "practitioner").processing_status == "INVALID_CLAIM_INPUT"
    assert pipe.process_claim([_line("A", "L1", "99486"), _line("A", "L1", "85025")], "practitioner").processing_status == "INVALID_CLAIM_INPUT"

    # Missing units & missing procedure code -> UNRESOLVED_EVALUATIONS (never marked clean!)
    unres = pipe.process_claim([_line("U1", "L1", "99486", units=None), _line("U1", "L2", None, units=1)], "practitioner")
    assert unres.processing_status == "UNRESOLVED_EVALUATIONS"
    assert unres.summary_counts["mue_unresolved"] == 2

    # Unverified NCCI bypass -> UNRESOLVED_EVALUATIONS; validated bypass -> BYPASSED_EDITS_ONLY
    pot = pipe.process_claim([_line("P1", "L1", "0008U"), _line("P1", "L2", "0531U", mod1="XE")], "practitioner")
    assert pot.processing_status == "UNRESOLVED_EVALUATIONS"
    byp = pipe.process_claim(
        [_line("P2", "L1", "0008U"), _line("P2", "L2", "0531U", mod1="XE")],
        "practitioner",
        bypass_validator=lambda rule, l1, l2, mods: "XE" in mods,
    )
    assert byp.processing_status == "BYPASSED_EDITS_ONLY"


def test_mai1_mai2_mai3_preserved_in_pipeline(pipeline_env: tuple[ClaimProcessingPipeline, _MockPipelineRepo]) -> None:
    pipe, _ = pipeline_env
    lines = [
        _line("M1", "L1", "99486", units=5),
        _line("M1", "L2", "0001U", units=1),
        _line("M1", "L3", "0001U", units=1),
        _line("M1", "L4", "0002M", units=1),
        _line("M1", "L5", "0002M", units=1),
    ]
    res = pipe.process_claim(lines, "practitioner")
    assert res.summary_counts["mue_mai1_violations"] == 1
    assert res.summary_counts["mue_mai2_violations"] == 1
    assert res.summary_counts["mue_mai3_violations"] == 1
    assert res.summary_counts["total_conflicts"] == 3


def test_batch_ordering_failure_isolation_no_cross_claim_aggregation(
    pipeline_env: tuple[ClaimProcessingPipeline, _MockPipelineRepo],
) -> None:
    pipe, repo = pipeline_env
    # Two separate claims for same bene/prov/DOS with 0001U (units=1 each, MUE=1) MUST NOT aggregate across claims!
    claims = [
        [_line("B1", "L1", "0001U", units=1, bene="SAME", prov="SAME", dos="2027-01-15")],
        [],  # invalid empty claim — must NOT discard B1 or B2!
        [_line("B2", "L1", "0001U", units=1, bene="SAME", prov="SAME", dos="2027-01-15")],
    ]
    batch = pipe.process_batch(claims, "practitioner")
    assert batch.total_claims == 3
    assert batch.evaluated_count == 2
    assert batch.invalid_or_failed_count == 1
    assert [r.claim_id for r in batch.results] == ["B1", None, "B2"]
    assert batch.results[0].processing_status == "NO_DETECTED_EDITS"
    assert batch.results[1].processing_status == "INVALID_CLAIM_INPUT"
    assert batch.results[2].processing_status == "NO_DETECTED_EDITS"
    assert repo.lookup_calls > 0


# --- Real CMS End-to-End Integration Test (TC-01..TC-10) ---

@pytest.fixture(scope="module")
def real_pipeline() -> ClaimProcessingPipeline:
    repo = RuleRepository()
    repo.load_all()
    return ClaimProcessingPipeline(
        repository=repo,
        quarter_resolver=QuarterResolver(repo),
        ptp_evaluator=PTPEvaluator(repo),
        mue_evaluator=MUEEvaluator(repo),
        explanation_builder=ExplanationBuilder(),
    )


@pytest.mark.licensed_data
def test_real_cms_end_to_end_tc01_to_tc10(real_pipeline: ClaimProcessingPipeline) -> None:
    # TC-01: PTP 49592/49591 mod 0
    r1 = real_pipeline.process_claim(
        [_line("SIM-TC01", "L1", "49592", dos="2027-01-15"), _line("SIM-TC01", "L2", "49591", dos="2027-01-15", mod1="59")],
        "practitioner",
    )
    assert r1.summary_counts["ptp_conflicts"] == 1

    # TC-06: MAI 1 two lines of 3 each (99486, MUE 4) -> NO_DETECTED_EDITS
    r6 = real_pipeline.process_claim(
        [_line("SIM-TC06", "L1", "99486", units=3, dos="2027-01-15"), _line("SIM-TC06", "L2", "99486", units=3, dos="2027-01-15")],
        "practitioner",
    )
    assert r6.processing_status == "NO_DETECTED_EDITS"

    # TC-07 & TC-08: MAI 2 & MAI 3 DOS violations
    r7 = real_pipeline.process_claim(
        [_line("SIM-TC07", "L1", "0001U", units=1, dos="2027-01-15"), _line("SIM-TC07", "L2", "0001U", units=1, dos="2027-01-15")],
        "practitioner",
    )
    assert r7.summary_counts["mue_mai2_violations"] == 1

    r8 = real_pipeline.process_claim(
        [_line("SIM-TC08", "L1", "0002M", units=1, dos="2027-01-15"), _line("SIM-TC08", "L2", "0002M", units=1, dos="2027-01-15")],
        "practitioner",
    )
    assert r8.summary_counts["mue_mai3_violations"] == 1

    # TC-09: DME L6034 boundary Q4 2026 -> Q1 2027
    r9a = real_pipeline.process_claim([_line("SIM-TC09A", "L1", "L6034", units=3, dos="2026-12-31", claim_type="dme")], "dme")
    r9b = real_pipeline.process_claim([_line("SIM-TC09B", "L1", "L6034", units=3, dos="2027-01-01", claim_type="dme")], "dme")
    assert r9a.summary_counts["mue_mai2_violations"] == 1
    assert r9b.processing_status == "NO_DETECTED_EDITS"

    # TC-10: Hospital OPH 0054T/69990 deleted effective 2027-01-01
    r10a = real_pipeline.process_claim(
        [_line("SIM-TC10A", "L1", "0054T", dos="2026-12-31", claim_type="outpatient"), _line("SIM-TC10A", "L2", "69990", dos="2026-12-31", claim_type="outpatient")],
        "hospital",
    )
    r10b = real_pipeline.process_claim(
        [_line("SIM-TC10B", "L1", "0054T", dos="2027-01-01", claim_type="outpatient"), _line("SIM-TC10B", "L2", "69990", dos="2027-01-01", claim_type="outpatient")],
        "hospital",
    )
    assert r10a.summary_counts["ptp_conflicts"] == 1
    assert r10b.summary_counts["ptp_conflicts"] == 0


@pytest.mark.licensed_data
def test_sparse_mode_parity_and_early_skip_in_pipeline(real_pipeline: ClaimProcessingPipeline) -> None:
    claims = [
        [_line("SP-1", "L1", "49592", dos="2027-01-15"), _line("SP-1", "L2", "49591", dos="2027-01-15"), _line("SP-1", "L3", "99486", units=2, dos="2027-01-15")],
        [_line("SP-2", "L1", "99486", units=2, dos="2027-01-15"), _line("SP-2", "L2", "NOPE9", units=1, dos="2027-01-15")],
        [_line("SP-3", "L1", "0008U", dos="2027-01-15"), _line("SP-3", "L2", "0531U", mod1="XE", dos="2027-01-15"), _line("SP-3", "L3", "99486", units=5, dos="2027-01-15")],
    ]

    v_batch = real_pipeline.process_batch(claims, "practitioner")  # default verbose
    s_batch = real_pipeline.process_batch(claims, "practitioner", include_non_violating=False)

    assert [r.claim_id for r in v_batch.results] == [r.claim_id for r in s_batch.results]
    for vr, sr in zip(v_batch.results, s_batch.results):
        assert sr.processing_status == vr.processing_status
        assert sr.summary_counts == vr.summary_counts
        assert sr.explanation_report is not None and vr.explanation_report is not None
        assert len(sr.explanation_report.explanations) <= len(vr.explanation_report.explanations)

    # Clean claim SP-2 emits ZERO explanation/MUE result objects in sparse mode while keeping exact counts
    assert s_batch.results[1].mue_report is not None
    assert len(s_batch.results[1].mue_report.results) == 0
    assert s_batch.results[1].mue_report.skipped_non_violating_count == 2
    assert len(s_batch.results[1].explanation_report.explanations) == 0  # type: ignore[union-attr]
    assert s_batch.results[1].summary_counts["total_non_violating"] == 2
    assert s_batch.results[1].summary_counts["total_edits"] == 2
