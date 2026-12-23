"""Comprehensive unit & CMS-grounded tests for Stage 3 PTPEvaluator."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from backend.models.claim_schema import CanonicalClaimLine
from backend.models.rule_models import PTPRule
from backend.services.ptp_evaluator import PTPEvaluator
from backend.services.quarter_resolver import (
    MissingQuarterReleaseError,
    QuarterResolution,
    QuarterResolver,
)
from backend.services.rule_repository import RuleRepository


def _line(
    claim_id: str,
    line_id: str,
    code: str | None,
    dos: str | None = "2027-01-15",
    mod1: str | None = None,
    mod2: str | None = None,
    claim_type: str = "carrier",
) -> CanonicalClaimLine:
    return CanonicalClaimLine(
        claim_id=claim_id,
        claim_line_id=line_id,
        beneficiary_id="BENE-TEST",
        provider_id="NPI-TEST",
        date_of_service=dos,
        procedure_code=code,
        claim_type=claim_type,
        source_dataset="unit_test",
        modifier_1=mod1,
        modifier_2=mod2,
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
        snapshot_id="test_snap",
        calendar_quarter_of_dos=quarter,
        limitation_note=None,
    )


class _MockRepo:
    """Lightweight mock RuleRepository for fast, isolated unit tests."""

    def __init__(self, rules: dict[tuple[str, str, str, str], tuple[PTPRule, ...]]) -> None:
        self._rules = rules
        self.is_loaded = False

    def get_ptp_history(self, quarter: str, category: str, c1: str, c2: str) -> tuple[PTPRule, ...]:
        if quarter not in ("2026_Q4", "2027_Q1"):
            raise KeyError(f"Unknown quarter {quarter}")
        return self._rules.get((quarter, category, c1, c2), ())

    def get_applicable_ptp_rules(
        self,
        quarter: str,
        category: str,
        c1: str,
        c2: str,
        service_date: str,
        *,
        exclude_not_applicable: bool = True,
    ) -> tuple[PTPRule, ...]:
        return tuple(
            r
            for r in self.get_ptp_history(quarter, category, c1, c2)
            if r.is_effective_on(service_date, exclude_not_applicable=exclude_not_applicable)
        )


def _rule(
    c1: str,
    c2: str,
    mod_ind: str,
    eff: str = "2027-01-01",
    dele: str | None = None,
    quarter: str = "2027_Q1",
    category: str = "practitioner",
) -> PTPRule:
    q_start, q_end = ("2026-10-01", "2027-01-01") if quarter == "2026_Q4" else ("2027-01-01", "2027-04-01")
    return PTPRule(
        column_1=c1,
        column_2=c2,
        modifier_indicator=mod_ind,  # type: ignore[arg-type]
        effective_date=eff,
        deletion_date=dele,
        in_existence_prior_1996=False,
        ptp_edit_rationale="Test CMS Rationale",
        category=category,  # type: ignore[arg-type]
        quarter=quarter,
        version="vtest",
        quarter_start_inclusive=q_start,
        quarter_end_exclusive=q_end,
        source_filename="test.txt",
        source_zip="test.zip",
        source_sha256="a" * 64,
    )


def test_ordered_match_and_reversed_pair_does_not_match() -> None:
    repo = _MockRepo({("2027_Q1", "practitioner", "49592", "49591"): (_rule("49592", "49591", "0"),)})
    ev = PTPEvaluator(repo)  # type: ignore[arg-type]
    # Normal ordered pair triggers
    rep = ev.evaluate_claim(
        [_line("C1", "L1", "49592"), _line("C1", "L2", "49591")],
        _strict_res("2027-01-15", "2027_Q1"),
        "practitioner",
    )
    assert len(rep.results) == 1
    assert rep.results[0].column_1_line_id == "L1"
    assert rep.results[0].column_2_line_id == "L2"
    assert rep.overall_status == "PTP_CONFLICT"

    # Unrelated codes -> NO_MATCHING_PTP_EDIT
    rep_none = ev.evaluate_claim(
        [_line("C2", "L1", "99213"), _line("C2", "L2", "85025")],
        _strict_res("2027-01-15", "2027_Q1"),
        "practitioner",
    )
    assert rep_none.results == ()
    assert rep_none.overall_status == "NO_MATCHING_PTP_EDIT"

    # Direct single-direction check: repo only has (A, B), querying (B, A) must return empty
    assert repo.get_applicable_ptp_rules("2027_Q1", "practitioner", "49591", "49592", "2027-01-15") == ()


def test_modifier_0_cannot_be_bypassed_even_with_59() -> None:
    repo = _MockRepo({("2027_Q1", "practitioner", "49592", "49591"): (_rule("49592", "49591", "0"),)})
    ev = PTPEvaluator(repo)  # type: ignore[arg-type]
    rep = ev.evaluate_claim(
        [_line("C1", "L1", "49592"), _line("C1", "L2", "49591", mod1="59")],
        _strict_res("2027-01-15", "2027_Q1"),
        "practitioner",
    )
    r = rep.results[0]
    assert r.outcome == "PTP_CONFLICT"
    assert r.bypass_status == "MODIFIER_NOT_ALLOWED"
    assert r.modifier_indicator == "0"
    assert r.column_2_modifiers == ("59",)


def test_modifier_1_all_four_outcomes() -> None:
    repo = _MockRepo({("2027_Q1", "practitioner", "0008U", "0531U"): (_rule("0008U", "0531U", "1"),)})
    ev = PTPEvaluator(repo)  # type: ignore[arg-type]
    res = _strict_res("2027-01-10", "2027_Q1")

    # 1. No modifier -> PTP_CONFLICT / NO_APPLICABLE_MODIFIER
    r_none = ev.evaluate_claim([_line("C1", "L1", "0008U"), _line("C1", "L2", "0531U")], res, "practitioner").results[0]
    assert r_none.outcome == "PTP_CONFLICT" and r_none.bypass_status == "NO_APPLICABLE_MODIFIER"

    # 2. Unsupported modifier (e.g. '25' / 'ZZ') -> PTP_CONFLICT / INVALID_OR_UNSUPPORTED_MODIFIER
    r_bad = ev.evaluate_claim([_line("C2", "L1", "0008U"), _line("C2", "L2", "0531U", mod1="25")], res, "practitioner").results[0]
    assert r_bad.outcome == "PTP_CONFLICT" and r_bad.bypass_status == "INVALID_OR_UNSUPPORTED_MODIFIER"
    assert r_bad.matched_ncci_modifiers == ()

    # 3. Potential NCCI modifier 'XE' WITHOUT clinical validator -> NEEDS_MODIFIER_VALIDATION
    r_pot = ev.evaluate_claim([_line("C3", "L1", "0008U"), _line("C3", "L2", "0531U", mod1="XE")], res, "practitioner").results[0]
    assert r_pot.outcome == "NEEDS_MODIFIER_VALIDATION"
    assert r_pot.bypass_status == "POTENTIAL_BYPASS_UNVERIFIED"
    assert r_pot.matched_ncci_modifiers == ("XE",)

    # 4. Validated bypass WITH explicit callback -> BYPASSED_CONFLICT / VALIDATED_BYPASS
    r_ok = ev.evaluate_claim(
        [_line("C4", "L1", "0008U"), _line("C4", "L2", "0531U", mod1="XE")],
        res,
        "practitioner",
        bypass_validator=lambda rule, l1, l2, mods: "XE" in mods,
    ).results[0]
    assert r_ok.outcome == "BYPASSED_CONFLICT" and r_ok.bypass_status == "VALIDATED_BYPASS"


def test_modifier_9_excluded_by_default_and_tagged_not_applicable_when_requested() -> None:
    repo = _MockRepo({("2027_Q1", "practitioner", "88108", "88162"): (
        _rule("88108", "88162", "9", eff="1996-01-01", dele="1996-01-01"),
        _rule("88108", "88162", "9", eff="1996-01-01", dele="1996-01-01"),  # exact native dup!
    )})
    ev = PTPEvaluator(repo)  # type: ignore[arg-type]
    lines = [_line("C1", "L1", "88108", dos="1996-01-01"), _line("C1", "L2", "88162", dos="1996-01-01")]
    # Use a 2027_Q1 resolution whose dos is 1996-01-01 (mock test of mod=9 + dedup)
    res_mock = QuarterResolution("1996-01-01", "2027_Q1", "STRICT", False, "2027-01-01", "2027-04-01", "t", "1996_Q1")

    rep_default = ev.evaluate_claim(lines, res_mock, "practitioner")
    assert rep_default.results == ()

    # When include_not_applicable=True, duplicate source rows collapse to 1 NOT_APPLICABLE result!
    rep_all = ev.evaluate_claim(lines, res_mock, "practitioner", include_not_applicable=True)
    assert len(rep_all.results) == 1
    assert rep_all.results[0].outcome == "NOT_APPLICABLE"
    assert rep_all.results[0].bypass_status == "EDIT_NOT_APPLICABLE"


def test_effective_deletion_boundaries_and_multi_span_history() -> None:
    repo = _MockRepo({("2027_Q1", "practitioner", "0007U", "0328U"): (
        _rule("0007U", "0328U", "0", eff="2023-01-01", dele="2023-06-30"),
        _rule("0007U", "0328U", "1", eff="2023-07-01", dele=None),
    )})
    ev = PTPEvaluator(repo)  # type: ignore[arg-type]
    lines = [_line("C1", "L1", "0007U"), _line("C1", "L2", "0328U")]

    r_pre = ev.evaluate_claim(lines, QuarterResolution("2022-12-31", "2027_Q1", "STRICT", False, "2027-01-01", "2027-04-01", "t", "2022_Q4"), "practitioner")
    assert r_pre.results == ()

    r_old = ev.evaluate_claim(lines, QuarterResolution("2023-06-30", "2027_Q1", "STRICT", False, "2027-01-01", "2027-04-01", "t", "2023_Q2"), "practitioner")
    assert len(r_old.results) == 1 and r_old.results[0].modifier_indicator == "0"

    r_new = ev.evaluate_claim(lines, QuarterResolution("2023-07-01", "2027_Q1", "STRICT", False, "2027-01-01", "2027-04-01", "t", "2023_Q3"), "practitioner")
    assert len(r_new.results) == 1 and r_new.results[0].modifier_indicator == "1"


def test_multiple_conflicts_in_one_claim_and_line_identity() -> None:
    repo = _MockRepo({
        ("2027_Q1", "practitioner", "49592", "49591"): (_rule("49592", "49591", "0"),),
        ("2027_Q1", "practitioner", "0008U", "0531U"): (_rule("0008U", "0531U", "1"),),
    })
    ev = PTPEvaluator(repo)  # type: ignore[arg-type]
    lines = [
        _line("CLM-M", "LINE-A", "49592"),
        _line("CLM-M", "LINE-B", "49591"),
        _line("CLM-M", "LINE-C", "0008U"),
        _line("CLM-M", "LINE-D", "0531U", mod1="XS"),
        _line("CLM-M", "LINE-NULL", None),  # missing procedure code skipped safely
    ]
    rep = ev.evaluate_claim(lines, _strict_res("2027-01-15", "2027_Q1"), "practitioner")
    assert rep.evaluated_line_count == 4
    assert rep.skipped_missing_code_count == 1
    assert len(rep.results) == 2
    by_pair = {(r.column_1_code, r.column_2_code): r for r in rep.results}
    assert by_pair[("49592", "49591")].column_1_line_id == "LINE-A"
    assert by_pair[("49592", "49591")].column_2_line_id == "LINE-B"
    assert by_pair[("0008U", "0531U")].column_1_line_id == "LINE-C"
    assert by_pair[("0008U", "0531U")].column_2_line_id == "LINE-D"
    assert by_pair[("0008U", "0531U")].outcome == "NEEDS_MODIFIER_VALIDATION"
    assert rep.overall_status == "PTP_CONFLICT"

    # Results are immutable
    with pytest.raises(FrozenInstanceError):
        rep.results[0].outcome = "BYPASSED_CONFLICT"  # type: ignore[misc]


def test_simulation_rejected_by_default_and_labeled_when_allowed() -> None:
    repo = _MockRepo({("2027_Q1", "practitioner", "49592", "49591"): (_rule("49592", "49591", "0"),)})
    ev = PTPEvaluator(repo)  # type: ignore[arg-type]
    sim_res = QuarterResolution(
        date_of_service="2009-06-15",
        selected_quarter="2027_Q1",
        mode="SIMULATION",
        is_simulated=True,
        release_window_start="2027-01-01",
        release_window_end_exclusive="2027-04-01",
        snapshot_id="test_snap",
        calendar_quarter_of_dos="2009_Q2",
        limitation_note="SIMULATION ONLY",
    )
    lines = [_line("C-SIM", "L1", "49592", dos="2009-06-15"), _line("C-SIM", "L2", "49591", dos="2009-06-15")]
    with pytest.raises(ValueError, match="allow_simulation=True"):
        ev.evaluate_claim(lines, sim_res, "practitioner")

    rep = ev.evaluate_claim(lines, sim_res, "practitioner", allow_simulation=True)
    assert rep.is_simulated is True
    assert rep.resolution_mode == "SIMULATION"
    assert rep.date_of_service == "2009-06-15"
    assert len(rep.results) == 1
    assert rep.results[0].is_simulated is True
    assert rep.results[0].limitation_note == "SIMULATION ONLY"


def test_missing_quarter_raises_key_error() -> None:
    ev = PTPEvaluator(_MockRepo({}))  # type: ignore[arg-type]
    bad_res = QuarterResolution("2025-01-10", "2025_Q1", "STRICT", False, "2025-01-01", "2025-04-01", "t", "2025_Q1")
    with pytest.raises(KeyError):
        ev.evaluate_claim([_line("C1", "L1", "49592")], bad_res, "practitioner")


# --- Real CMS Dataset Integration Tests (TC-01..TC-04, TC-10, CCMI) ---

@pytest.fixture(scope="module")
def real_evaluator() -> tuple[PTPEvaluator, QuarterResolver]:
    repo = RuleRepository()
    repo.load_all()
    return PTPEvaluator(repo), QuarterResolver(repo)


@pytest.mark.licensed_data
def test_real_cms_tc01_tc02_tc03_tc04_tc10_and_ccmi(real_evaluator: tuple[PTPEvaluator, QuarterResolver]) -> None:
    ev, resolver = real_evaluator

    # TC-01: 49592 / 49591 on 2027-01-15 with mod '59' -> PTP_CONFLICT (mod ind 0)
    r1 = ev.evaluate_claim(
        [_line("SIM-TC01", "L1", "49592", dos="2027-01-15"), _line("SIM-TC01", "L2", "49591", dos="2027-01-15", mod1="59")],
        resolver.resolve("2027-01-15"),
        "practitioner",
    )
    assert len(r1.results) == 1
    assert r1.results[0].outcome == "PTP_CONFLICT"
    assert r1.results[0].bypass_status == "MODIFIER_NOT_ALLOWED"
    assert len(r1.results[0].source_sha256) == 64

    # TC-02 (Real CMS Q4 2026 -> Q1 2027 orientation reversal discovery!):
    # On 2026-12-31 (Q4 2026), CMS lists ('49591', '49592') as active (mod=0), NOT ('49592', '49591').
    # On 2027-01-01 (Q1 2027), CMS ended ('49591', '49592') on 2026-12-31 and added ('49592', '49591').
    r2 = ev.evaluate_claim(
        [_line("SIM-TC02", "L1", "49592", dos="2026-12-31"), _line("SIM-TC02", "L2", "49591", dos="2026-12-31")],
        resolver.resolve("2026-12-31"),
        "practitioner",
    )
    assert len(r2.results) == 1
    assert r2.results[0].outcome == "PTP_CONFLICT"
    assert r2.results[0].column_1_code == "49591" and r2.results[0].column_2_code == "49592"
    assert r2.results[0].column_1_line_id == "L2" and r2.results[0].column_2_line_id == "L1"
    assert r2.results[0].modifier_indicator == "0"
    # Contrast with Q1 2027 orientation above:
    assert r1.results[0].column_1_code == "49592" and r1.results[0].column_2_code == "49591"
    assert r1.results[0].column_1_line_id == "L1" and r1.results[0].column_2_line_id == "L2"

    # TC-03: 0008U / 0531U with mod 'XE' -> NEEDS_MODIFIER_VALIDATION (unverified) / BYPASSED_CONFLICT (validated)
    r3_unver = ev.evaluate_claim(
        [_line("SIM-TC03", "L1", "0008U", dos="2027-01-10"), _line("SIM-TC03", "L2", "0531U", dos="2027-01-10", mod1="XE")],
        resolver.resolve("2027-01-10"),
        "practitioner",
    )
    assert len(r3_unver.results) == 1 and r3_unver.results[0].outcome == "NEEDS_MODIFIER_VALIDATION"

    r3_ver = ev.evaluate_claim(
        [_line("SIM-TC03", "L1", "0008U", dos="2027-01-10"), _line("SIM-TC03", "L2", "0531U", dos="2027-01-10", mod1="XE")],
        resolver.resolve("2027-01-10"),
        "practitioner",
        bypass_validator=lambda rule, l1, l2, mods: "XE" in mods,
    )
    assert len(r3_ver.results) == 1 and r3_ver.results[0].outcome == "BYPASSED_CONFLICT"

    # TC-04: 0008U / 0531U without modifier -> PTP_CONFLICT
    r4 = ev.evaluate_claim(
        [_line("SIM-TC04", "L1", "0008U", dos="2027-01-10"), _line("SIM-TC04", "L2", "0531U", dos="2027-01-10")],
        resolver.resolve("2027-01-10"),
        "practitioner",
    )
    assert len(r4.results) == 1 and r4.results[0].bypass_status == "NO_APPLICABLE_MODIFIER"

    # TC-10: Hospital OPH 0054T / 69990 deleted effective 2027-01-01 (active on 2026-12-31, inactive on 2027-01-01)
    r10_q4 = ev.evaluate_claim(
        [_line("SIM-TC10A", "L1", "0054T", dos="2026-12-31", claim_type="outpatient"), _line("SIM-TC10A", "L2", "69990", dos="2026-12-31", claim_type="outpatient")],
        resolver.resolve("2026-12-31"),
        "hospital",
    )
    assert len(r10_q4.results) == 1 and r10_q4.results[0].outcome == "PTP_CONFLICT"

    r10_q1 = ev.evaluate_claim(
        [_line("SIM-TC10B", "L1", "0054T", dos="2027-01-01", claim_type="outpatient"), _line("SIM-TC10B", "L2", "69990", dos="2027-01-01", claim_type="outpatient")],
        resolver.resolve("2027-01-01"),
        "hospital",
    )
    assert r10_q1.overall_status == "NO_MATCHING_PTP_EDIT"

    # CCMI transition 33274 / 33227: Q4 2026 mod=0 (cannot bypass), Q1 2027 mod=1 (potential bypass w/ XE)
    ccmi_q4 = ev.evaluate_claim(
        [_line("CCMI-Q4", "L1", "33274", dos="2026-12-31"), _line("CCMI-Q4", "L2", "33227", dos="2026-12-31", mod1="XE")],
        resolver.resolve("2026-12-31"),
        "practitioner",
    )
    assert ccmi_q4.results[0].outcome == "PTP_CONFLICT" and ccmi_q4.results[0].modifier_indicator == "0"

    ccmi_q1 = ev.evaluate_claim(
        [_line("CCMI-Q1", "L1", "33274", dos="2027-01-01"), _line("CCMI-Q1", "L2", "33227", dos="2027-01-01", mod1="XE")],
        resolver.resolve("2027-01-01"),
        "practitioner",
    )
    assert ccmi_q1.results[0].outcome == "NEEDS_MODIFIER_VALIDATION" and ccmi_q1.results[0].modifier_indicator == "1"


@pytest.mark.licensed_data
def test_integer_adjacency_prewarm_memory_and_no_rule_alloc_for_non_matching(
    real_evaluator: tuple[PTPEvaluator, QuarterResolver],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ev, resolver = real_evaluator
    counts = ev.warm_all_adjacencies()
    assert len(counts) == 4
    assert all(edge_cnt > 1_000_000 for edge_cnt in counts.values())

    stats = ev.adjacency_memory_stats()
    assert stats["total_bytes"] > 0
    assert len(stats["tables"]) == 4

    tbl = ev._repository._get_ptp_table("2027_Q1", "practitioner")
    orig_build = tbl.build_rule
    build_calls = 0

    def _counting_build(pos: int) -> PTPRule:
        nonlocal build_calls
        build_calls += 1
        return orig_build(pos)

    monkeypatch.setattr(tbl, "build_rule", _counting_build)

    # Non-matching pair must build ZERO PTPRule objects
    rep_none = ev.evaluate_claim(
        [_line("NM", "L1", "99213", dos="2027-01-15"), _line("NM", "L2", "85025", dos="2027-01-15")],
        resolver.resolve("2027-01-15"),
        "practitioner",
    )
    assert rep_none.overall_status == "NO_MATCHING_PTP_EDIT"
    assert build_calls == 0

    # 88108/88162 on 2027-01-15: (88108->88162) has 2 native mod=9 rows (skipped, 0 builds),
    # while reversed (88162->88108) is active mod=1 (builds exactly 1 PTPRule).
    rep_pair = ev.evaluate_claim(
        [_line("M9", "L1", "88108", dos="2027-01-15"), _line("M9", "L2", "88162", dos="2027-01-15")],
        resolver.resolve("2027-01-15"),
        "practitioner",
    )
    assert len(rep_pair.results) == 1
    assert rep_pair.results[0].column_1_code == "88162" and rep_pair.results[0].column_2_code == "88108"
    assert rep_pair.results[0].modifier_indicator == "1"
    assert build_calls == 1

    # Deleted pair with no active reversal builds ZERO PTPRule objects
    hosp_tbl = ev._repository._get_ptp_table("2027_Q1", "hospital")
    orig_hosp_build = hosp_tbl.build_rule
    hosp_builds = 0

    def _counting_hosp_build(pos: int) -> PTPRule:
        nonlocal hosp_builds
        hosp_builds += 1
        return orig_hosp_build(pos)

    monkeypatch.setattr(hosp_tbl, "build_rule", _counting_hosp_build)
    rep_del = ev.evaluate_claim(
        [_line("DEL", "L1", "0054T", dos="2027-01-01", claim_type="outpatient"), _line("DEL", "L2", "69990", dos="2027-01-01", claim_type="outpatient")],
        resolver.resolve("2027-01-01"),
        "hospital",
    )
    assert rep_del.overall_status == "NO_MATCHING_PTP_EDIT"
    assert hosp_builds == 0

    # Matching single pair builds exactly ONE PTPRule object
    build_calls = 0
    rep_hit = ev.evaluate_claim(
        [_line("HIT", "L1", "49592", dos="2027-01-15"), _line("HIT", "L2", "49591", dos="2027-01-15")],
        resolver.resolve("2027-01-15"),
        "practitioner",
    )
    assert len(rep_hit.results) == 1
    assert build_calls == 1


@pytest.mark.licensed_data
def test_integer_adjacency_snapshot_invalidation(real_evaluator: tuple[PTPEvaluator, QuarterResolver]) -> None:
    ev, _resolver = real_evaluator
    ev.warm_adjacency("2027_Q1", "practitioner")
    old_snap_id = ev._repository.snapshot.snapshot_id
    assert any(k[0] == old_snap_id for k in ev._adj_cache)

    # Simulate snapshot ID replacement: stale adjacency entries must be evicted immediately
    ev._evict_if_snapshot_changed("different_snapshot_id")
    assert ev._adj_cache == {}
    assert ev._cached_snapshot_id == "different_snapshot_id"
    # Restore cached snapshot tracking cleanly for any subsequent uses of module fixture
    ev._evict_if_snapshot_changed(old_snap_id)
