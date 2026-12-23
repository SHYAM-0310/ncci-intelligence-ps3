"""Comprehensive unit & CMS-grounded tests for Stage 4 MUEEvaluator."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from backend.models.claim_schema import CanonicalClaimLine
from backend.models.rule_models import MUERule
from backend.services.mue_evaluator import MUEEvaluator
from backend.services.quarter_resolver import QuarterResolution, QuarterResolver
from backend.services.rule_repository import RuleRepository


def _line(
    claim_id: str,
    line_id: str,
    code: str | None,
    units: int | None = 1,
    bene: str = "BENE-1",
    prov: str | None = "NPI-1",
    dos: str | None = "2027-01-15",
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
        units=units,
    )


def _mue_rule(
    code: str,
    val: int,
    mai: int,
    quarter: str = "2027_Q1",
    category: str = "practitioner",
) -> MUERule:
    labels = {
        1: "1 Line Edit",
        2: "2 Date of Service Edit: Policy",
        3: "3 Date of Service Edit: Clinical",
    }
    q_start, q_end = (
        ("2026-10-01", "2027-01-01") if quarter == "2026_Q4" else ("2027-01-01", "2027-04-01")
    )
    return MUERule(
        procedure_code=code,
        mue_value=val,
        mai_code=mai,
        mai_label=labels[mai],
        rationale="Test CMS Rationale",
        category=category,  # type: ignore[arg-type]
        quarter=quarter,
        effective_date=q_start,
        quarter_end_exclusive=q_end,
        source_filename=f"MCR_MUE_{category}_{quarter}.csv",
        source_sha256="b" * 64,
    )


def _strict_res(dos: str, quarter: str) -> QuarterResolution:
    windows = {
        "2026_Q4": ("2026-10-01", "2027-01-01"),
        "2027_Q1": ("2027-01-01", "2027-04-01"),
    }
    start, end = windows[quarter]
    return QuarterResolution(
        date_of_service=dos,
        selected_quarter=quarter,
        mode="STRICT",
        is_simulated=False,
        release_window_start=start,
        release_window_end_exclusive=end,
        snapshot_id="mock_snap",
        calendar_quarter_of_dos=quarter,
    )


class _MockMUERepo:
    def __init__(self, rules: dict[tuple[str, str, str], MUERule]) -> None:
        self._rules = rules

    def get_mue_rule(self, quarter: str, category: str, procedure_code: str) -> MUERule | None:
        if quarter not in ("2026_Q4", "2027_Q1"):
            raise KeyError(f"Unknown quarter {quarter}")
        return self._rules.get((quarter, category, procedure_code.upper()))


@pytest.fixture
def mock_ev() -> MUEEvaluator:
    rules = {
        ("2027_Q1", "practitioner", "99486"): _mue_rule("99486", 4, 1, "2027_Q1", "practitioner"),
        ("2027_Q1", "practitioner", "0001U"): _mue_rule("0001U", 1, 2, "2027_Q1", "practitioner"),
        ("2027_Q1", "practitioner", "0002M"): _mue_rule("0002M", 1, 3, "2027_Q1", "practitioner"),
        ("2027_Q1", "hospital", "99486"): _mue_rule("99486", 3, 1, "2027_Q1", "hospital"),
        ("2026_Q4", "dme", "L6034"): _mue_rule("L6034", 2, 2, "2026_Q4", "dme"),
        ("2027_Q1", "dme", "L6034"): _mue_rule("L6034", 5, 3, "2027_Q1", "dme"),
        ("2026_Q4", "practitioner", "0007M"): _mue_rule("0007M", 1, 2, "2026_Q4", "practitioner"),
    }
    return MUEEvaluator(_MockMUERepo(rules))  # type: ignore[arg-type]


def test_category_lookup_isolation_and_no_matching_rule(mock_ev: MUEEvaluator) -> None:
    res = _strict_res("2027-01-15", "2027_Q1")
    # 99486 has MUE 4 in practitioner, MUE 3 in hospital
    r_pra = mock_ev.evaluate([_line("C1", "L1", "99486", units=4)], res, "practitioner").results[0]
    r_oph = mock_ev.evaluate([_line("C1", "L1", "99486", units=4)], res, "hospital").results[0]
    assert r_pra.outcome == "MUE_NOT_EXCEEDED" and r_pra.mue_value == 4
    assert r_oph.outcome == "MUE_MAI1_EXCEEDED" and r_oph.mue_value == 3

    # Missing code -> NO_APPLICABLE_MUE_RULE
    r_miss = mock_ev.evaluate([_line("C1", "L1", "ZZZZZ", units=2)], res, "practitioner").results[0]
    assert r_miss.outcome == "NO_APPLICABLE_MUE_RULE" and r_miss.mue_value is None


def test_mai1_within_above_and_independent_line_evaluation(mock_ev: MUEEvaluator) -> None:
    res = _strict_res("2027-01-15", "2027_Q1")
    # Two lines of 3 each (DOS sum = 6 > 4, but each line <= 4 -> BOTH pass!)
    rep = mock_ev.evaluate(
        [_line("C1", "L1", "99486", units=3), _line("C1", "L2", "99486", units=3)],
        res,
        "practitioner",
    )
    assert len(rep.results) == 2
    assert all(r.outcome == "MUE_NOT_EXCEEDED" for r in rep.results)
    assert all(r.mai_adjudication_type == "LINE_LEVEL_EDIT" for r in rep.results)
    assert rep.exceeded_count == 0

    # One line of 5 exceeds MUE 4; second line of 2 passes
    rep2 = mock_ev.evaluate(
        [_line("C2", "L1", "99486", units=5), _line("C2", "L2", "99486", units=2)],
        res,
        "practitioner",
    )
    assert rep2.results[0].outcome == "MUE_MAI1_EXCEEDED"
    assert rep2.results[1].outcome == "MUE_NOT_EXCEEDED"
    assert rep2.exceeded_count == 1


def test_mai2_dos_aggregation_and_strict_grouping_isolation(mock_ev: MUEEvaluator) -> None:
    res = _strict_res("2027-01-15", "2027_Q1")

    # Same bene, provider, DOS, code -> aggregated 1 + 1 = 2 > 1 -> MUE_MAI2_EXCEEDED
    rep_hit = mock_ev.evaluate(
        [_line("C1", "L1", "0001U", units=1), _line("C1", "L2", "0001U", units=1)],
        res,
        "practitioner",
    )
    assert len(rep_hit.results) == 1
    r = rep_hit.results[0]
    assert r.outcome == "MUE_MAI2_EXCEEDED"
    assert r.mai_adjudication_type == "ABSOLUTE_POLICY_DOS_EDIT"
    assert r.aggregated_units == 2
    assert r.claim_line_ids == ("L1", "L2")
    assert "SINGLE_CLAIM_SCOPE" in (r.aggregation_scope_note or "")

    # Different providers -> must NOT aggregate!
    rep_prov = mock_ev.evaluate(
        [_line("C2", "L1", "0001U", units=1, prov="NPI-A"), _line("C2", "L2", "0001U", units=1, prov="NPI-B")],
        res,
        "practitioner",
    )
    assert len(rep_prov.results) == 2
    assert all(x.outcome == "MUE_NOT_EXCEEDED" for x in rep_prov.results)

    # Different beneficiaries -> must NOT aggregate!
    rep_bene = mock_ev.evaluate(
        [_line("C3", "L1", "0001U", units=1, bene="B1"), _line("C3", "L2", "0001U", units=1, bene="B2")],
        res,
        "practitioner",
        aggregation_scope="MULTI_CLAIM_BATCH",
    )
    assert len(rep_bene.results) == 2
    assert all(x.outcome == "MUE_NOT_EXCEEDED" for x in rep_bene.results)
    assert "MULTI_CLAIM_BATCH_SCOPE" in (rep_bene.results[0].aggregation_scope_note or "")

    # Different DOS (under simulation mode so line DOS mismatch guard doesn't block) -> must NOT aggregate!
    sim_res = QuarterResolution("2027-01-15", "2027_Q1", "SIMULATION", True, "2027-01-01", "2027-04-01", "s", "2027_Q1", "SIM")
    rep_dos = mock_ev.evaluate(
        [_line("C4", "L1", "0001U", units=1, dos="2027-01-15"), _line("C4", "L2", "0001U", units=1, dos="2027-01-16")],
        sim_res,
        "practitioner",
        allow_simulation=True,
    )
    assert len(rep_dos.results) == 2
    assert all(x.outcome == "MUE_NOT_EXCEEDED" for x in rep_dos.results)


def test_mai3_clinical_edit_distinct_from_mai2(mock_ev: MUEEvaluator) -> None:
    res = _strict_res("2027-01-15", "2027_Q1")
    rep = mock_ev.evaluate(
        [
            _line("C1", "L1", "0001U", units=1),
            _line("C1", "L2", "0001U", units=1),
            _line("C1", "L3", "0002M", units=1),
            _line("C1", "L4", "0002M", units=1),
        ],
        res,
        "practitioner",
    )
    by_code = {r.procedure_code: r for r in rep.results}
    r2 = by_code["0001U"]
    r3 = by_code["0002M"]
    assert r2.outcome == "MUE_MAI2_EXCEEDED"
    assert r3.outcome == "MUE_MAI3_EXCEEDED"
    assert r2.mai_adjudication_type == "ABSOLUTE_POLICY_DOS_EDIT"
    assert r3.mai_adjudication_type == "CLINICAL_BENCHMARK_DOS_EDIT"
    assert "NON_BYPASSABLE" in r2.reason_code
    assert "APPEALABLE" in r3.reason_code
    assert r3.claim_line_ids == ("L3", "L4")


def test_missing_units_and_missing_grouping_fields(mock_ev: MUEEvaluator) -> None:
    res = _strict_res("2027-01-15", "2027_Q1")
    # Missing units -> MISSING_UNITS (never treated as 1!)
    r_nu = mock_ev.evaluate(
        [_line("C1", "L1", "0001U", units=None), _line("C1", "L2", "0001U", units=None)],
        res,
        "practitioner",
    )
    assert all(r.outcome == "MISSING_UNITS" for r in r_nu.results)

    # Missing provider on MAI 2 -> MISSING_GROUPING_INFO
    r_np = mock_ev.evaluate([_line("C2", "L1", "0001U", units=2, prov=None)], res, "practitioner").results[0]
    assert r_np.outcome == "MISSING_GROUPING_INFO"

    # Missing beneficiary on MAI 3 -> MISSING_GROUPING_INFO
    r_nb = mock_ev.evaluate([_line("C3", "L1", "0002M", units=2, bene="")], res, "practitioner").results[0]
    assert r_nb.outcome == "MISSING_GROUPING_INFO"

    # Missing DOS on MAI 2 -> MISSING_GROUPING_INFO
    r_nd = mock_ev.evaluate([_line("C4", "L1", "0001U", units=2, dos=None)], res, "practitioner").results[0]
    assert r_nd.outcome == "MISSING_GROUPING_INFO"

    # Missing procedure code -> UNSUPPORTED_OR_UNRESOLVED
    r_nc = mock_ev.evaluate([_line("C5", "L1", None, units=1)], res, "practitioner").results[0]
    assert r_nc.outcome == "UNSUPPORTED_OR_UNRESOLVED"


def test_quarterly_isolation_dme_changes_and_deleted_code(mock_ev: MUEEvaluator) -> None:
    # DME L6034: Q4 2026 (MUE 2, MAI 2) -> Q1 2027 (MUE 5, MAI 3)
    r_q4 = mock_ev.evaluate(
        [_line("D1", "L1", "L6034", units=3, dos="2026-12-31", claim_type="dme")],
        _strict_res("2026-12-31", "2026_Q4"),
        "dme",
    ).results[0]
    assert r_q4.outcome == "MUE_MAI2_EXCEEDED" and r_q4.mue_value == 2

    r_q1 = mock_ev.evaluate(
        [_line("D2", "L1", "L6034", units=3, dos="2027-01-01", claim_type="dme")],
        _strict_res("2027-01-01", "2027_Q1"),
        "dme",
    ).results[0]
    assert r_q1.outcome == "MUE_NOT_EXCEEDED" and r_q1.mue_value == 5

    # Practitioner 0007M deleted in Q1 2027
    d_q4 = mock_ev.evaluate(
        [_line("P1", "L1", "0007M", units=2, dos="2026-12-31")],
        _strict_res("2026-12-31", "2026_Q4"),
        "practitioner",
    ).results[0]
    d_q1 = mock_ev.evaluate(
        [_line("P2", "L1", "0007M", units=2, dos="2027-01-01")],
        _strict_res("2027-01-01", "2027_Q1"),
        "practitioner",
    ).results[0]
    assert d_q4.outcome == "MUE_MAI2_EXCEEDED"
    assert d_q1.outcome == "NO_APPLICABLE_MUE_RULE"


def test_simulation_guard_provenance_and_immutability(mock_ev: MUEEvaluator) -> None:
    sim_res = QuarterResolution(
        "2009-06-15", "2027_Q1", "SIMULATION", True, "2027-01-01", "2027-04-01", "s", "2009_Q2", "SIMULATION ONLY"
    )
    with pytest.raises(ValueError, match="allow_simulation=True"):
        mock_ev.evaluate([_line("C1", "L1", "99486", units=5, dos="2009-06-15")], sim_res, "practitioner")

    rep = mock_ev.evaluate(
        [_line("C1", "L1", "99486", units=5, dos="2009-06-15")],
        sim_res,
        "practitioner",
        allow_simulation=True,
    )
    r = rep.results[0]
    assert r.is_simulated is True
    assert r.resolution_mode == "SIMULATION"
    assert r.limitation_note == "SIMULATION ONLY"
    assert r.source_filename == "MCR_MUE_practitioner_2027_Q1.csv"
    assert len(r.source_sha256 or "") == 64
    with pytest.raises(FrozenInstanceError):
        r.outcome = "MUE_NOT_EXCEEDED"  # type: ignore[misc]


def test_missing_quarter_raises_key_error(mock_ev: MUEEvaluator) -> None:
    bad_res = QuarterResolution("2025-01-10", "2025_Q1", "STRICT", False, "2025-01-01", "2025-04-01", "s", "2025_Q1")
    with pytest.raises(KeyError):
        mock_ev.evaluate([_line("C1", "L1", "99486", units=1)], bad_res, "practitioner")


# --- Real CMS Dataset Integration Test (TC-05..TC-10) ---

@pytest.fixture(scope="module")
def real_mue_env() -> tuple[MUEEvaluator, QuarterResolver]:
    repo = RuleRepository()
    repo.load_all()
    return MUEEvaluator(repo), QuarterResolver(repo)


@pytest.mark.licensed_data
def test_real_cms_tc05_to_tc10_mue_scenarios(real_mue_env: tuple[MUEEvaluator, QuarterResolver]) -> None:
    ev, resolver = real_mue_env

    # TC-05: 99486 units=4 <= 4 (MAI 1)
    r5 = ev.evaluate([_line("SIM-TC05", "L1", "99486", units=4, dos="2027-01-15")], resolver.resolve("2027-01-15"), "practitioner").results[0]
    assert r5.outcome == "MUE_NOT_EXCEEDED" and r5.mai_code == 1 and len(r5.source_sha256 or "") == 64

    # TC-06: Two lines of 3 each (99486, MAI 1) -> BOTH PASS
    r6 = ev.evaluate(
        [_line("SIM-TC06", "L1", "99486", units=3, dos="2027-01-15"), _line("SIM-TC06", "L2", "99486", units=3, dos="2027-01-15")],
        resolver.resolve("2027-01-15"),
        "practitioner",
    )
    assert all(x.outcome == "MUE_NOT_EXCEEDED" for x in r6.results)

    # TC-07: Two lines of 1 each (0001U, MAI 2, MUE 1) -> MUE_MAI2_EXCEEDED
    r7 = ev.evaluate(
        [_line("SIM-TC07", "L1", "0001U", units=1, dos="2027-01-15"), _line("SIM-TC07", "L2", "0001U", units=1, dos="2027-01-15")],
        resolver.resolve("2027-01-15"),
        "practitioner",
    ).results[0]
    assert r7.outcome == "MUE_MAI2_EXCEEDED" and r7.aggregated_units == 2

    # TC-08: Two lines of 1 each (0002M, MAI 3, MUE 1) -> MUE_MAI3_EXCEEDED
    r8 = ev.evaluate(
        [_line("SIM-TC08", "L1", "0002M", units=1, dos="2027-01-15"), _line("SIM-TC08", "L2", "0002M", units=1, dos="2027-01-15")],
        resolver.resolve("2027-01-15"),
        "practitioner",
    ).results[0]
    assert r8.outcome == "MUE_MAI3_EXCEEDED" and r8.aggregated_units == 2

    # TC-09: DME L6034 boundary (2026-12-31 -> EXCEEDS 3>2 MAI 2; 2027-01-01 -> PASS 3<=5 MAI 3)
    r9a = ev.evaluate([_line("SIM-TC09A", "L1", "L6034", units=3, dos="2026-12-31", claim_type="dme")], resolver.resolve("2026-12-31"), "dme").results[0]
    r9b = ev.evaluate([_line("SIM-TC09B", "L1", "L6034", units=3, dos="2027-01-01", claim_type="dme")], resolver.resolve("2027-01-01"), "dme").results[0]
    assert r9a.outcome == "MUE_MAI2_EXCEEDED" and r9b.outcome == "MUE_NOT_EXCEEDED"

    # TC-10: Practitioner 0007M deleted effective 2027-01-01
    r10a = ev.evaluate([_line("SIM-TC10A", "L1", "0007M", units=2, dos="2026-12-31")], resolver.resolve("2026-12-31"), "practitioner").results[0]
    r10b = ev.evaluate([_line("SIM-TC10B", "L1", "0007M", units=2, dos="2027-01-01")], resolver.resolve("2027-01-01"), "practitioner").results[0]
    assert r10a.outcome == "MUE_MAI2_EXCEEDED" and r10b.outcome == "NO_APPLICABLE_MUE_RULE"


@pytest.mark.licensed_data
def test_mue_cache_hits_category_quarter_isolation_and_snapshot_invalidation(
    real_mue_env: tuple[MUEEvaluator, QuarterResolver],
) -> None:
    ev, resolver = real_mue_env
    ev.clear_cache()

    res_q1 = resolver.resolve("2027-01-15")
    res_q4 = resolver.resolve("2026-12-31")

    # First call per (quarter, category) caches the direct immutable table reference
    ev.evaluate([_line("C1", "L1", "99486", units=4, dos="2027-01-15")], res_q1, "practitioner")
    ev.evaluate([_line("C2", "L1", "99486", units=3, dos="2027-01-15")], res_q1, "practitioner")
    ev.evaluate([_line("C3", "L1", "99486", units=3, dos="2027-01-15")], res_q1, "hospital")
    ev.evaluate([_line("C4", "L1", "L6034", units=2, dos="2026-12-31", claim_type="dme")], res_q4, "dme")

    stats = ev.cache_stats()
    assert stats["cached_tables"] == 3
    assert stats["misses"] == 3
    assert stats["hits"] == 1

    # Simulated snapshot change deterministically evicts cached table references
    old_snap = stats["snapshot_id"]
    ev._evict_if_snapshot_changed("reloaded_snap_999")
    assert ev.cache_stats()["cached_tables"] == 0
    assert ev.cache_stats()["snapshot_id"] == "reloaded_snap_999"
    ev._evict_if_snapshot_changed(old_snap)  # type: ignore[arg-type]


def test_mue_fallback_cache_hits_and_missing_code_isolation(mock_ev: MUEEvaluator) -> None:
    mock_ev.clear_cache()
    res = _strict_res("2027-01-15", "2027_Q1")

    # First lookup misses cache, second hits; missing code cached safely per (quarter, category)
    r1 = mock_ev.evaluate([_line("C1", "L1", "99486", units=2)], res, "practitioner").results[0]
    r2 = mock_ev.evaluate([_line("C2", "L1", "99486", units=5)], res, "practitioner").results[0]
    r3 = mock_ev.evaluate([_line("C3", "L1", "NOPE1", units=1)], res, "practitioner").results[0]
    r4 = mock_ev.evaluate([_line("C4", "L1", "NOPE1", units=1)], res, "practitioner").results[0]
    assert r1.outcome == "MUE_NOT_EXCEEDED"
    assert r2.outcome == "MUE_MAI1_EXCEEDED"
    assert r3.outcome == "NO_APPLICABLE_MUE_RULE"
    assert r4.outcome == "NO_APPLICABLE_MUE_RULE"

    st = mock_ev.cache_stats()
    assert st["misses"] == 2
    assert st["hits"] == 2
    assert st["fallback_entries"] == 2
