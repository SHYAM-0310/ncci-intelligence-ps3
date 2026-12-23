"""Comprehensive unit tests for Stage 2 QuarterResolver (strict & simulation modes)."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date, datetime

import pytest

from backend.models.rule_models import RuleVersionSnapshot, TableMetadata
from backend.services.quarter_resolver import (
    MissingQuarterReleaseError,
    QuarterResolver,
    UnsupportedServiceDateError,
)


def _make_snapshot(
    windows: dict[str, tuple[str, str]] | None = None,
    include_ptp_quarters: tuple[str, ...] = ("2026_Q4", "2027_Q1"),
    include_mue_quarters: tuple[str, ...] = ("2026_Q4", "2027_Q1"),
) -> RuleVersionSnapshot:
    """Build a lightweight mock RuleVersionSnapshot without touching datasets on disk."""
    if windows is None:
        windows = {
            "2026_Q4": ("2026-10-01", "2027-01-01"),
            "2027_Q1": ("2027-01-01", "2027-04-01"),
        }

    def _meta(rule_type: str, q: str, cat: str) -> TableMetadata:
        return TableMetadata(
            rule_type=rule_type,  # type: ignore[arg-type]
            quarter=q,
            category=cat,
            version="vtest" if rule_type == "ptp" else None,
            row_count=1,
            active_row_count=1,
            deleted_row_count=0,
            duplicate_exact_row_count=0,
            parquet_path=f"mock/{rule_type}/{q}/{cat}.parquet",
            parquet_sha256="0" * 64,
            completeness_status="complete",
        )

    ptp_meta = {(q, "practitioner"): _meta("ptp", q, "practitioner") for q in include_ptp_quarters}
    mue_meta = {(q, "practitioner"): _meta("mue", q, "practitioner") for q in include_mue_quarters}
    return RuleVersionSnapshot(
        snapshot_id="mock_snap_001",
        loaded_at_utc="2026-12-23T00:00:00+00:00",
        quarter_windows=windows,
        ptp_metadata=ptp_meta,
        mue_metadata=mue_meta,
        unavailable_historical_eras=("2008_Q1..2010_Q4 (not publicly published on CMS archive pages)",),
    )


@pytest.fixture
def resolver() -> QuarterResolver:
    return QuarterResolver(_make_snapshot())


def test_oct_1_2026_resolves_to_2026_q4(resolver: QuarterResolver) -> None:
    res = resolver.resolve("2026-10-01")
    assert res.selected_quarter == "2026_Q4"
    assert res.date_of_service == "2026-10-01"
    assert res.mode == "STRICT"
    assert res.is_simulated is False
    assert res.release_window_start == "2026-10-01"
    assert res.release_window_end_exclusive == "2027-01-01"
    assert res.calendar_quarter_of_dos == "2026_Q4"
    assert res.limitation_note is None


def test_dec_31_2026_resolves_to_2026_q4(resolver: QuarterResolver) -> None:
    res = resolver.resolve(date(2026, 12, 31))
    assert res.selected_quarter == "2026_Q4"
    assert res.date_of_service == "2026-12-31"
    assert res.mode == "STRICT"
    assert res.is_simulated is False


def test_jan_1_2027_resolves_to_2027_q1(resolver: QuarterResolver) -> None:
    res = resolver.resolve("2027-01-01")
    assert res.selected_quarter == "2027_Q1"
    assert res.date_of_service == "2027-01-01"
    assert res.mode == "STRICT"
    assert res.is_simulated is False
    assert res.release_window_start == "2027-01-01"
    assert res.release_window_end_exclusive == "2027-04-01"


def test_mar_31_2027_resolves_to_2027_q1(resolver: QuarterResolver) -> None:
    res = resolver.resolve(date(2027, 3, 31))
    assert res.selected_quarter == "2027_Q1"
    assert res.date_of_service == "2027-03-31"
    assert res.mode == "STRICT"
    assert res.is_simulated is False


def test_quarter_transition_boundaries_are_isolated(resolver: QuarterResolver) -> None:
    q4_last = resolver.resolve("2026-12-31")
    q1_first = resolver.resolve("2027-01-01")
    assert q4_last.selected_quarter == "2026_Q4"
    assert q1_first.selected_quarter == "2027_Q1"
    assert q4_last.selected_quarter != q1_first.selected_quarter
    # Result objects must be immutable
    with pytest.raises(FrozenInstanceError):
        q4_last.selected_quarter = "2027_Q1"  # type: ignore[misc]


@pytest.mark.parametrize(
    "bad_str",
    ["", "2026/10/01", "10-01-2026", "2026-1-1", "2026-02-30", "2026-13-01", "not-a-date", "2026-10-01T00:00:00"],
)
def test_invalid_date_strings_rejected(resolver: QuarterResolver, bad_str: str) -> None:
    with pytest.raises(ValueError):
        resolver.resolve(bad_str)


@pytest.mark.parametrize("bad_val", [None, 20261001, 1.5, True, datetime(2026, 10, 1, 12, 0), []])
def test_invalid_date_types_rejected(resolver: QuarterResolver, bad_val: object) -> None:
    with pytest.raises(TypeError):
        resolver.resolve(bad_val)  # type: ignore[arg-type]


def test_unsupported_dates_before_available_windows_rejected(resolver: QuarterResolver) -> None:
    with pytest.raises(UnsupportedServiceDateError, match="2026-09-30"):
        resolver.resolve("2026-09-30")


def test_unsupported_dates_after_available_windows_rejected(resolver: QuarterResolver) -> None:
    with pytest.raises(UnsupportedServiceDateError, match="2027-04-01"):
        resolver.resolve("2027-04-01")


@pytest.mark.parametrize("hist_dos", ["2008-01-01", "2009-06-15", "2010-12-31"])
def test_historical_2008_to_2010_dos_rejected_with_explanation(
    resolver: QuarterResolver, hist_dos: str
) -> None:
    with pytest.raises(UnsupportedServiceDateError) as exc_info:
        resolver.resolve(hist_dos)
    msg = str(exc_info.value)
    assert hist_dos in msg
    assert "2008_Q1..2010_Q4" in msg
    assert "never falls back" in msg


def test_missing_quarterly_release_rejected_in_strict_and_simulation() -> None:
    # Configured window exists for 2027_Q1, but PTP metadata is missing!
    partial_snap = _make_snapshot(
        include_ptp_quarters=("2026_Q4",),
        include_mue_quarters=("2026_Q4", "2027_Q1"),
    )
    res = QuarterResolver(partial_snap)
    with pytest.raises(MissingQuarterReleaseError, match="2027_Q1"):
        res.resolve("2027-01-15")
    with pytest.raises(MissingQuarterReleaseError, match="2027_Q1"):
        res.resolve_simulation("2009-06-15", simulation_quarter="2027_Q1")
    with pytest.raises(MissingQuarterReleaseError, match="2025_Q1"):
        res.resolve_simulation("2009-06-15", simulation_quarter="2025_Q1")


def test_explicit_simulation_selection_preserves_dos_and_flags_simulated(
    resolver: QuarterResolver,
) -> None:
    res = resolver.resolve_simulation("2009-06-15", simulation_quarter="2027_Q1")
    assert res.mode == "SIMULATION"
    assert res.is_simulated is True
    assert res.date_of_service == "2009-06-15"
    assert res.calendar_quarter_of_dos == "2009_Q2"
    assert res.selected_quarter == "2027_Q1"
    assert res.release_window_start == "2027-01-01"
    assert res.release_window_end_exclusive == "2027-04-01"
    assert res.limitation_note is not None
    assert "NOT historically accurate" in res.limitation_note


def test_simulation_requires_explicit_quarter(resolver: QuarterResolver) -> None:
    with pytest.raises(ValueError, match="simulation_quarter"):
        resolver.resolve_simulation("2009-06-15", simulation_quarter="")
    with pytest.raises(ValueError, match="simulation_quarter"):
        resolver.resolve_simulation("2009-06-15", simulation_quarter="   ")
    with pytest.raises(ValueError, match="simulation_quarter"):
        resolver.resolve_simulation("2009-06-15", simulation_quarter=None)  # type: ignore[arg-type]


def test_simulation_in_window_dos_still_tagged_simulation(resolver: QuarterResolver) -> None:
    res = resolver.resolve_simulation("2027-01-15", simulation_quarter="2027_Q1")
    assert res.mode == "SIMULATION"
    assert res.is_simulated is True
    assert res.date_of_service == "2027-01-15"
    assert res.selected_quarter == "2027_Q1"
    assert res.limitation_note is not None and "SIMULATION" in res.limitation_note


def test_cache_hits_mode_isolation_eviction_and_snapshot_invalidation() -> None:
    from concurrent.futures import ThreadPoolExecutor

    class _SwappableSource:
        def __init__(self, snap: RuleVersionSnapshot) -> None:
            self.snapshot = snap

    snap1 = _make_snapshot()
    src = _SwappableSource(snap1)
    qr = QuarterResolver(src, cache_maxsize=2)  # type: ignore[arg-type]

    # Repeated STRICT lookup hits cache
    r1 = qr.resolve("2027-01-15")
    r2 = qr.resolve("2027-01-15")
    assert r1 is r2
    assert qr.cache_stats()["misses"] == 1
    assert qr.cache_stats()["hits"] == 1
    assert qr.cache_stats()["size"] == 1

    # SIMULATION mode for same DOS MUST NOT reuse STRICT cache entry
    r_sim = qr.resolve_simulation("2027-01-15", "2027_Q1")
    assert r_sim.is_simulated is True and r_sim.mode == "SIMULATION"
    assert qr.cache_stats()["misses"] == 2
    assert qr.cache_stats()["size"] == 2

    # Errors (historical / invalid) are NEVER cached
    with pytest.raises(UnsupportedServiceDateError):
        qr.resolve("2009-06-15")
    with pytest.raises(ValueError):
        qr.resolve("2027/01/15")
    assert qr.cache_stats()["size"] == 2

    # Bounded FIFO eviction keeps size <= cache_maxsize
    qr.resolve("2026-10-15")
    assert qr.cache_stats()["size"] == 2

    # Snapshot replacement deterministically invalidates cached entries
    snap2 = RuleVersionSnapshot(
        snapshot_id="mock_snap_002",
        loaded_at_utc="2026-12-23T00:00:00+00:00",
        quarter_windows=snap1.quarter_windows,
        ptp_metadata=snap1.ptp_metadata,
        mue_metadata=snap1.mue_metadata,
        unavailable_historical_eras=snap1.unavailable_historical_eras,
    )
    src.snapshot = snap2
    r_new = qr.resolve("2027-01-15")
    assert r_new.snapshot_id == "mock_snap_002"
    assert qr.cache_stats()["snapshot_id"] == "mock_snap_002"
    assert qr.cache_stats()["size"] == 1

    # Concurrent multi-threaded reads/writes remain thread-safe
    def _worker(i: int) -> str:
        d = "2026-11-15" if i % 2 == 0 else "2027-02-15"
        return qr.resolve(d).selected_quarter

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_worker, range(200)))
    assert all(q == ("2026_Q4" if i % 2 == 0 else "2027_Q1") for i, q in enumerate(results))
