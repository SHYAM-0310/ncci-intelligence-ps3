"""Unit & dataset-integration tests for Stage 1 rule models and RuleRepository."""

from __future__ import annotations

import pyarrow as pa
import pytest

from backend.models.rule_models import MUERule, PTPRule
from backend.services.rule_repository import (
    CANONICAL_PTP_SCHEMA,
    CODE_ID_BITS,
    DEL_ACTIVE_SENTINEL,
    EFF_UNKNOWN_SENTINEL,
    MAX_CODE_ID,
    RuleRepository,
    format_yyyymmdd,
    is_span_effective_int,
    normalize_arrow_table_schema,
    pack_pair_key,
    parse_date_to_yyyymmdd,
    unpack_pair_key,
)


@pytest.fixture(scope="module")
def repo() -> RuleRepository:
    r = RuleRepository()
    r.load_all()
    return r


EXPECTED_PTP_COUNTS = {
    ("2026_Q4", "practitioner"): (2_637_645, 1_732_820, 904_825),
    ("2026_Q4", "hospital"): (1_868_882, 1_406_699, 462_183),
    ("2027_Q1", "practitioner"): (2_641_856, 1_727_946, 913_910),
    ("2027_Q1", "hospital"): (1_871_935, 1_401_233, 470_702),
}

EXPECTED_MUE_COUNTS = {
    ("2026_Q4", "practitioner"): 15_212,
    ("2026_Q4", "hospital"): 15_162,
    ("2026_Q4", "dme"): 3_109,
    ("2027_Q1", "practitioner"): 15_275,
    ("2027_Q1", "hospital"): 15_225,
    ("2027_Q1", "dme"): 3_154,
}


@pytest.mark.licensed_data
def test_all_10_tables_loaded_and_snapshot_totals(repo: RuleRepository) -> None:
    snap = repo.snapshot
    assert snap.loaded_quarters == ("2026_Q4", "2027_Q1")
    assert len(snap.ptp_metadata) == 4
    assert len(snap.mue_metadata) == 6
    assert snap.total_ptp_rows == 9_020_318
    assert snap.total_mue_rows == 67_137
    assert "2008_Q1..2010_Q4" in snap.unavailable_historical_eras[0]


@pytest.mark.parametrize("key,expected", list(EXPECTED_PTP_COUNTS.items()))
@pytest.mark.licensed_data
def test_ptp_row_counts_and_unique_active_pairs(
    repo: RuleRepository, key: tuple[str, str], expected: tuple[int, int, int]
) -> None:
    quarter, category = key
    total, active, deleted = expected
    stats = repo.get_ptp_table_stats(quarter, category)
    assert stats["row_count"] == total
    assert stats["active_row_count"] == active
    assert stats["deleted_row_count"] == deleted
    assert stats["unique_pairs_active"] == active
    assert stats["duplicate_exact_row_count"] == 1
    assert stats["completeness_status"] == "complete"


@pytest.mark.parametrize("key,expected_rows", list(EXPECTED_MUE_COUNTS.items()))
@pytest.mark.licensed_data
def test_mue_row_counts_and_no_duplicates(
    repo: RuleRepository, key: tuple[str, str], expected_rows: int
) -> None:
    quarter, category = key
    stats = repo.get_mue_table_stats(quarter, category)
    assert stats["row_count"] == expected_rows
    assert stats["duplicate_exact_row_count"] == 0
    assert stats["completeness_status"] == "complete"


@pytest.mark.parametrize("key", list(EXPECTED_PTP_COUNTS.keys()))
@pytest.mark.licensed_data
def test_native_exact_duplicate_ptp_row_preserved(repo: RuleRepository, key: tuple[str, str]) -> None:
    quarter, category = key
    hist = repo.get_ptp_history(quarter, category, "88108", "88162")
    assert len(hist) == 2
    assert all(r.effective_date == "1996-01-01" for r in hist)
    assert all(r.deletion_date == "1996-01-01" for r in hist)
    assert all(r.modifier_indicator == "9" for r in hist)
    # Excluded by default when exclude_not_applicable=True
    assert repo.get_applicable_ptp_rules(quarter, category, "88108", "88162", "1996-01-01") == ()
    # Retained when exclude_not_applicable=False
    assert len(repo.get_applicable_ptp_rules(quarter, category, "88108", "88162", "1996-01-01", exclude_not_applicable=False)) == 2


@pytest.mark.licensed_data
def test_historical_multi_span_ptp_records_retained(repo: RuleRepository) -> None:
    hist = repo.get_ptp_history("2027_Q1", "practitioner", "0007U", "0328U")
    assert len(hist) == 2
    by_eff = {r.effective_date: r for r in hist}
    assert by_eff["2023-01-01"].deletion_date == "2023-06-30"
    assert by_eff["2023-01-01"].modifier_indicator == "0"
    assert by_eff["2023-07-01"].deletion_date is None
    assert by_eff["2023-07-01"].modifier_indicator == "1"

    # Effective / deletion date filtering
    early = repo.get_applicable_ptp_rules("2027_Q1", "practitioner", "0007U", "0328U", "2023-06-30")
    assert len(early) == 1 and early[0].modifier_indicator == "0"
    later = repo.get_applicable_ptp_rules("2027_Q1", "practitioner", "0007U", "0328U", "2023-07-01")
    assert len(later) == 1 and later[0].modifier_indicator == "1"
    pre = repo.get_applicable_ptp_rules("2027_Q1", "practitioner", "0007U", "0328U", "2022-12-31")
    assert pre == ()


@pytest.mark.licensed_data
def test_quarterly_version_isolation_and_ccmi_transition(repo: RuleRepository) -> None:
    # ('49592', '49591'): NOT in Q4 2026 active, ADDED in Q1 2027 with modifier_indicator='0'
    assert repo.get_active_ptp_rule("2026_Q4", "practitioner", "49592", "49591") is None
    q1_49592 = repo.get_active_ptp_rule("2027_Q1", "practitioner", "49592", "49591")
    assert q1_49592 is not None and q1_49592.modifier_indicator == "0"

    # ('0008U', '0531U'): modifier_indicator='1' in Q1 2027
    q1_0008u = repo.get_active_ptp_rule("2027_Q1", "practitioner", "0008U", "0531U")
    assert q1_0008u is not None and q1_0008u.modifier_indicator == "1"

    # ('33274', '33227'): CCMI transition 0 (Q4 2026) -> 1 (Q1 2027)
    q4_ccmi = repo.get_active_ptp_rule("2026_Q4", "practitioner", "33274", "33227")
    q1_ccmi = repo.get_active_ptp_rule("2027_Q1", "practitioner", "33274", "33227")
    assert q4_ccmi is not None and q4_ccmi.modifier_indicator == "0"
    assert q1_ccmi is not None and q1_ccmi.modifier_indicator == "1"

    # Unknown quarter must raise KeyError (never silently fall back!)
    with pytest.raises(KeyError):
        repo.get_active_ptp_rule("2009_Q1", "practitioner", "33274", "33227")
    with pytest.raises(KeyError):
        repo.get_mue_rule("2009_Q1", "practitioner", "99486")


@pytest.mark.licensed_data
def test_mue_values_mai_codes_and_quarter_changes(repo: RuleRepository) -> None:
    r_mai1 = repo.get_mue_rule("2027_Q1", "practitioner", "99486")
    assert r_mai1 is not None and r_mai1.mue_value == 4 and r_mai1.mai_code == 1

    r_mai2 = repo.get_mue_rule("2027_Q1", "practitioner", "0001U")
    assert r_mai2 is not None and r_mai2.mue_value == 1 and r_mai2.mai_code == 2

    r_mai3 = repo.get_mue_rule("2027_Q1", "practitioner", "0002M")
    assert r_mai3 is not None and r_mai3.mue_value == 1 and r_mai3.mai_code == 3

    # DME L6034 transition: Q4 2026 (2, MAI 2) -> Q1 2027 (5, MAI 3)
    dme_q4 = repo.get_mue_rule("2026_Q4", "dme", "L6034")
    dme_q1 = repo.get_mue_rule("2027_Q1", "dme", "L6034")
    assert dme_q4 is not None and dme_q4.mue_value == 2 and dme_q4.mai_code == 2
    assert dme_q1 is not None and dme_q1.mue_value == 5 and dme_q1.mai_code == 3
    assert dme_q4.is_effective_in_quarter("2026-12-31") is True
    assert dme_q4.is_effective_in_quarter("2027-01-01") is False
    assert dme_q1.is_effective_in_quarter("2027-01-01") is True

    # Practitioner 0007M deleted effective Q1 2027
    assert repo.get_mue_rule("2026_Q4", "practitioner", "0007M") is not None
    assert repo.get_mue_rule("2027_Q1", "practitioner", "0007M") is None


@pytest.mark.licensed_data
def test_provenance_retained_on_rules(repo: RuleRepository) -> None:
    ptp_rule = repo.get_active_ptp_rule("2027_Q1", "hospital", "49592", "49591")
    assert ptp_rule is not None
    assert ptp_rule.source_zip.startswith("ccioph-v330r0-")
    assert ptp_rule.source_filename.lower().endswith(".txt")
    assert len(ptp_rule.source_sha256) == 64
    assert ptp_rule.ptp_edit_rationale != ""
    assert ptp_rule.rule_provenance == "cms_official_ama_licensed"

    mue_rule = repo.get_mue_rule("2027_Q1", "practitioner", "99486")
    assert mue_rule is not None
    assert mue_rule.source_filename == "MCR_MUE_PractitionerServices_Eff_01-01-2027_R1.csv"
    assert len(mue_rule.source_sha256) == 64
    assert mue_rule.rationale != ""
    assert mue_rule.rule_provenance == "cms_official_public"


def test_arrow_schema_normalization_handles_large_string_and_null_types() -> None:
    raw = pa.table({
        "column_1": pa.array(["49592"], type=pa.large_string()),
        "column_2": pa.array(["49591"], type=pa.string()),
        "in_existence_prior_1996": pa.array([False], type=pa.bool_()),
        "effective_date": pa.array(["2027-01-01"], type=pa.large_string()),
        "deletion_date": pa.array([None], type=pa.null()),
        "modifier_indicator": pa.array(["0"], type=pa.large_string()),
    })
    normalized = normalize_arrow_table_schema(raw, CANONICAL_PTP_SCHEMA)
    assert normalized.schema == CANONICAL_PTP_SCHEMA
    assert normalized.column("deletion_date")[0].as_py() is None
    assert normalized.column("column_1")[0].as_py() == "49592"
    assert normalized.column("source_sha256")[0].as_py() is None


def test_model_validation_rejects_invalid_values() -> None:
    with pytest.raises(ValueError, match="modifier_indicator"):
        PTPRule(
            column_1="11111", column_2="22222", modifier_indicator="2",  # type: ignore[arg-type]
            effective_date="2027-01-01", deletion_date=None, in_existence_prior_1996=False,
            ptp_edit_rationale="test", category="practitioner", quarter="2027_Q1",
            version="v330r0", quarter_start_inclusive="2027-01-01", quarter_end_exclusive="2027-04-01",
            source_filename="x.txt", source_zip="x.zip", source_sha256="a" * 64,
        )

    with pytest.raises(ValueError, match="mai_code"):
        MUERule(
            procedure_code="99486", mue_value=4, mai_code=4, mai_label="invalid",
            rationale="test", category="practitioner", quarter="2027_Q1",
            effective_date="2027-01-01", quarter_end_exclusive="2027-04-01",
            source_filename="x.csv", source_sha256="b" * 64,
        )


def test_packed_key_collision_safety_direction_and_bounds() -> None:
    assert CODE_ID_BITS == 20
    assert MAX_CODE_ID == (1 << 20) - 1

    # Directionality preserved: (a, b) != (b, a)
    assert pack_pair_key(1, 2) != pack_pair_key(2, 1)
    assert unpack_pair_key(pack_pair_key(0, 0)) == (0, 0)
    assert unpack_pair_key(pack_pair_key(13_410, 1)) == (13_410, 1)
    assert unpack_pair_key(pack_pair_key(MAX_CODE_ID, MAX_CODE_ID)) == (MAX_CODE_ID, MAX_CODE_ID)

    # Bounds checks reject negative or overflowing IDs
    with pytest.raises(OverflowError):
        pack_pair_key(-1, 0)
    with pytest.raises(OverflowError):
        pack_pair_key(0, MAX_CODE_ID + 1)
    with pytest.raises(OverflowError):
        pack_pair_key(MAX_CODE_ID + 1, 0)
    with pytest.raises(OverflowError):
        unpack_pair_key(-1)
    with pytest.raises(OverflowError):
        unpack_pair_key((MAX_CODE_ID << CODE_ID_BITS | MAX_CODE_ID) + 1)


def test_integer_date_helpers_and_inclusive_boundaries() -> None:
    assert parse_date_to_yyyymmdd(None, sentinel=EFF_UNKNOWN_SENTINEL, field_name="eff") == 0
    assert parse_date_to_yyyymmdd(None, sentinel=DEL_ACTIVE_SENTINEL, field_name="del") == 99_991_231
    assert parse_date_to_yyyymmdd("2026-12-31", sentinel=DEL_ACTIVE_SENTINEL, field_name="del") == 20261231
    assert format_yyyymmdd(0, sentinel=EFF_UNKNOWN_SENTINEL) is None
    assert format_yyyymmdd(99_991_231, sentinel=DEL_ACTIVE_SENTINEL) is None
    assert format_yyyymmdd(20270101, sentinel=DEL_ACTIVE_SENTINEL) == "2027-01-01"

    # Inclusive eff & del bounds
    assert is_span_effective_int(20230101, 20230630, 0, 20221231) is False
    assert is_span_effective_int(20230101, 20230630, 0, 20230101) is True
    assert is_span_effective_int(20230101, 20230630, 0, 20230630) is True
    assert is_span_effective_int(20230101, 20230630, 0, 20230701) is False
    # Modifier indicator 9 excluded only when requested
    assert is_span_effective_int(19960101, 19960101, 9, 19960101, exclude_not_applicable=True) is False
    assert is_span_effective_int(19960101, 19960101, 9, 19960101, exclude_not_applicable=False) is True

    # Invalid calendar date rejected strictly
    with pytest.raises(ValueError):
        parse_date_to_yyyymmdd("2026-02-30", sentinel=-1, field_name="service_date")
    with pytest.raises(ValueError):
        parse_date_to_yyyymmdd("2026/01/01", sentinel=-1, field_name="service_date")


@pytest.mark.licensed_data
def test_compact_index_views_reversed_pairs_and_deleted_rules(repo: RuleRepository) -> None:
    tbl = repo._get_ptp_table("2027_Q1", "practitioner")
    # Capacity headroom verified against real global code count
    assert len(tbl.id_to_code) <= MAX_CODE_ID + 1
    assert len(tbl.id_to_code) == len(tbl.code_to_id)

    # Reversed orientation never falsely matches: ('49592', '49591') active, ('49591', '49592') deleted
    assert ("49592", "49591") in tbl.active_index
    assert ("49591", "49592") not in tbl.active_index
    assert ("49591", "49592") in tbl.history_index
    rev_hist = repo.get_ptp_history("2027_Q1", "practitioner", "49591", "49592")
    assert len(rev_hist) == 1 and rev_hist[0].deletion_date == "2026-12-31"
    assert repo.get_applicable_ptp_rules("2027_Q1", "practitioner", "49591", "49592", "2026-12-31") == rev_hist
    assert repo.get_applicable_ptp_rules("2027_Q1", "practitioner", "49591", "49592", "2027-01-01") == ()

    # Compatibility contract of history_index & active_index views
    entry = tbl.history_index.get(("88108", "88162"))
    assert isinstance(entry, tuple) and len(entry) == 2
    assert tbl.active_index.get(("49592", "49591")) == tbl.active_index[("49592", "49591")]
    assert tbl.active_index.get(("NO_SUCH", "PAIR")) is None
    with pytest.raises(KeyError):
        _ = tbl.active_index[("NO_SUCH", "PAIR")]
    with pytest.raises(KeyError):
        _ = tbl.history_index[("NO_SUCH", "PAIR")]

    # Memory stats reported accurately and vastly smaller than raw Arrow table
    mem = repo.get_ptp_memory_stats("2027_Q1", "practitioner")
    assert mem["total_bytes"] < 150 * 1024 * 1024  # < 150 MB vs ~942 MB raw Arrow


@pytest.mark.licensed_data
def test_lazy_ptp_rule_materialization_skips_excluded_spans(repo: RuleRepository, monkeypatch: pytest.MonkeyPatch) -> None:
    tbl = repo._get_ptp_table("2027_Q1", "practitioner")
    orig_build = tbl.build_rule
    calls = 0

    def _counting_build(pos: int) -> PTPRule:
        nonlocal calls
        calls += 1
        return orig_build(pos)

    monkeypatch.setattr(tbl, "build_rule", _counting_build)

    # Pair ('88108', '88162') has 2 native mod=9 rows; excluded before build_rule() is ever called!
    assert repo.get_applicable_ptp_rules("2027_Q1", "practitioner", "88108", "88162", "1996-01-01") == ()
    assert calls == 0

    # Pair ('0007U', '0328U') has 2 spans; querying 2023-06-30 materializes ONLY the 1 matching span
    res = repo.get_applicable_ptp_rules("2027_Q1", "practitioner", "0007U", "0328U", "2023-06-30")
    assert len(res) == 1 and res[0].modifier_indicator == "0"
    assert calls == 1
