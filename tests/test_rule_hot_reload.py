"""Concurrency & safety tests for Stage 7 RuleHotReloadManager."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.models.claim_schema import CanonicalClaimLine
from backend.models.rule_models import MUERule, PTPRule, RuleVersionSnapshot, TableMetadata
from backend.services.rule_hot_reload import RuleHotReloadManager


def _line(
    claim_id: str,
    line_id: str,
    code: str,
    *,
    units: int = 1,
    dos: str = "2027-01-15",
) -> CanonicalClaimLine:
    return CanonicalClaimLine(
        claim_id=claim_id,
        claim_line_id=line_id,
        beneficiary_id="BENE-1",
        provider_id="NPI-1",
        date_of_service=dos,
        procedure_code=code,
        claim_type="carrier",
        source_dataset="hot_reload_test",
        units=units,
    )


class _MockRepo:
    """Thread-safe immutable mock RuleRepository representing one snapshot version."""

    def __init__(
        self,
        snapshot_id: str,
        *,
        quarters: tuple[str, ...] = ("2026_Q4", "2027_Q1"),
        ptp_quarters: tuple[str, ...] | None = None,
        mue_quarters: tuple[str, ...] | None = None,
        mue_limit_99486: int = 4,
        ptp_mod_ind: str = "0",
        version_label: str = "v1",
        completeness: str = "complete",
        loaded: bool = True,
    ) -> None:
        self.is_loaded = loaded
        pq = ptp_quarters if ptp_quarters is not None else quarters
        mq = mue_quarters if mue_quarters is not None else quarters

        def _meta(rt: str, q: str, cat: str) -> TableMetadata:
            return TableMetadata(rt, q, cat, version_label if rt == "ptp" else None, 1, 1, 0, 0, "m", "0" * 64, completeness)  # type: ignore[arg-type]

        windows_all = {
            "2026_Q4": ("2026-10-01", "2027-01-01"),
            "2027_Q1": ("2027-01-01", "2027-04-01"),
            "2027_Q2": ("2027-04-01", "2027-07-01"),
        }
        self.snapshot = RuleVersionSnapshot(
            snapshot_id=snapshot_id,
            loaded_at_utc="2026-12-23T00:00:00+00:00",
            quarter_windows={q: windows_all[q] for q in quarters},
            ptp_metadata={(q, "practitioner"): _meta("ptp", q, "practitioner") for q in pq},
            mue_metadata={(q, "practitioner"): _meta("mue", q, "practitioner") for q in mq},
            unavailable_historical_eras=("2008_Q1..2010_Q4 (not publicly published on CMS archive pages)",),
        )
        self._mue_limit = mue_limit_99486
        self._ptp_mod = ptp_mod_ind
        self._version = version_label

    def get_ptp_history(self, q: str, cat: str, c1: str, c2: str) -> tuple[PTPRule, ...]:
        if (q, cat) not in self.snapshot.ptp_metadata:
            raise KeyError(f"Missing PTP {q}/{cat}")
        if (c1, c2) == ("49592", "49591") and q in ("2027_Q1", "2027_Q2"):
            qs, qe = self.snapshot.quarter_windows[q]
            return (
                PTPRule(c1, c2, self._ptp_mod, qs, None, False, f"rationale_{self._version}", cat, q, self._version, qs, qe, "p.txt", "p.zip", "a" * 64),  # type: ignore[arg-type]
            )
        return ()

    def get_applicable_ptp_rules(
        self, q: str, cat: str, c1: str, c2: str, dos: str, *, exclude_not_applicable: bool = True
    ) -> tuple[PTPRule, ...]:
        return tuple(r for r in self.get_ptp_history(q, cat, c1, c2) if r.is_effective_on(dos, exclude_not_applicable=exclude_not_applicable))

    def get_mue_rule(self, q: str, cat: str, code: str) -> MUERule | None:
        if (q, cat) not in self.snapshot.mue_metadata:
            raise KeyError(f"Missing MUE {q}/{cat}")
        if code == "99486":
            qs, qe = self.snapshot.quarter_windows[q]
            return MUERule(code, self._mue_limit, 1, "1 Line Edit", f"policy_{self._version}", cat, q, qs, qe, "m.csv", "b" * 64)  # type: ignore[arg-type]
        return None


def test_successful_snapshot_activation_and_audit_history() -> None:
    mgr = RuleHotReloadManager(_MockRepo("snap_v1", mue_limit_99486=4, version_label="v1"))  # type: ignore[arg-type]
    assert mgr.active_snapshot_id == "snap_v1"

    r_before = mgr.process_claim([_line("C1", "L1", "99486", units=4)], "practitioner")
    assert r_before.processing_status == "NO_DETECTED_EDITS"

    ev = mgr.reload(lambda: _MockRepo("snap_v2", mue_limit_99486=3, version_label="v2"))  # type: ignore[arg-type]
    assert ev.status == "SUCCEEDED"
    assert ev.previous_snapshot_id == "snap_v1"
    assert ev.new_snapshot_id == "snap_v2"
    assert mgr.active_snapshot_id == "snap_v2"
    assert len(mgr.reload_history) == 1

    r_after = mgr.process_claim([_line("C2", "L1", "99486", units=4)], "practitioner")
    assert r_after.processing_status == "EDITS_DETECTED"
    assert r_after.summary_counts["mue_mai1_violations"] == 1


def test_failed_reload_and_incomplete_snapshots_preserve_old_active() -> None:
    mgr = RuleHotReloadManager(_MockRepo("snap_good", mue_limit_99486=4))  # type: ignore[arg-type]

    # 1. Factory exception
    def _boom() -> _MockRepo:
        raise RuntimeError("disk corrupt")

    e1 = mgr.reload(_boom)  # type: ignore[arg-type]
    assert e1.status == "FAILED" and "disk corrupt" in (e1.error_detail or "")
    assert mgr.active_snapshot_id == "snap_good"

    # 2. Missing MUE table for 2027_Q1 (partial PTP/MUE combination must NEVER be exposed!)
    e2 = mgr.reload(lambda: _MockRepo("snap_no_mue", mue_quarters=("2026_Q4",)))  # type: ignore[arg-type]
    assert e2.status == "FAILED" and "missing MUE" in (e2.error_detail or "")
    assert mgr.active_snapshot_id == "snap_good"

    # 3. Incomplete status table
    e3 = mgr.reload(lambda: _MockRepo("snap_partial", completeness="partial"))  # type: ignore[arg-type]
    assert e3.status == "FAILED" and "partial" in (e3.error_detail or "")
    assert mgr.active_snapshot_id == "snap_good"

    # 4. Unloaded repository
    e4 = mgr.reload(lambda: _MockRepo("snap_unloaded", loaded=False))  # type: ignore[arg-type]
    assert e4.status == "FAILED" and "not loaded" in (e4.error_detail or "")
    assert mgr.active_snapshot_id == "snap_good"


def test_pinned_bundle_and_batch_consistency_during_concurrent_reload() -> None:
    mgr = RuleHotReloadManager(_MockRepo("snap_v1", mue_limit_99486=4, version_label="v1"))  # type: ignore[arg-type]
    in_flight_started = threading.Event()
    reload_done = threading.Event()

    # Claim already pinned before reload keeps using v1 (limit 4), while new claims after reload use v2 (limit 2)
    def _old_claim_worker() -> tuple[str, str]:
        with mgr.pin_bundle() as bundle:
            in_flight_started.set()
            assert reload_done.wait(timeout=5)
            res = bundle.pipeline.process_claim([_line("OLD", "L1", "99486", units=4)], "practitioner")
            return bundle.snapshot_id, res.processing_status

    with ThreadPoolExecutor(max_workers=2) as pool:
        old_fut = pool.submit(_old_claim_worker)
        assert in_flight_started.wait(timeout=5)
        ev = mgr.reload(lambda: _MockRepo("snap_v2", mue_limit_99486=2, version_label="v2"))  # type: ignore[arg-type]
        assert ev.status == "SUCCEEDED"
        reload_done.set()
        old_snap_id, old_status = old_fut.result(timeout=5)

    assert old_snap_id == "snap_v1" and old_status == "NO_DETECTED_EDITS"
    new_res = mgr.process_claim([_line("NEW", "L1", "99486", units=4)], "practitioner")
    assert new_res.processing_status == "EDITS_DETECTED"

    # Batch worker pins ONE snapshot in a separate thread before a concurrent reload completes
    batch_entered = threading.Event()
    allow_batch_to_proceed = threading.Event()
    claims = [[_line(f"B{i}", "L1", "99486", units=2)] for i in range(40)]

    def _batch_worker() -> tuple[str, object]:
        with mgr.pin_bundle() as pinned:
            batch_entered.set()
            assert allow_batch_to_proceed.wait(timeout=5), "Timed out waiting to resume paused batch"
            batch_res = pinned.pipeline.process_batch(claims, "practitioner")
            return pinned.snapshot_id, batch_res

    with ThreadPoolExecutor(max_workers=1) as pool:
        batch_fut = pool.submit(_batch_worker)
        try:
            assert batch_entered.wait(timeout=5), "Timed out waiting for batch worker to pin bundle"
            ev_v3 = mgr.reload(lambda: _MockRepo("snap_v3", mue_limit_99486=1, version_label="v3"))  # type: ignore[arg-type]
            assert ev_v3.status == "SUCCEEDED"
            assert ev_v3.previous_snapshot_id == "snap_v2"
            assert ev_v3.new_snapshot_id == "snap_v3"
            assert mgr.active_snapshot_id == "snap_v3"
            assert mgr.acquire_active_bundle().snapshot_id == "snap_v3"
        finally:
            allow_batch_to_proceed.set()
        original_snap_id, original_batch = batch_fut.result(timeout=5)

    assert original_snap_id == "snap_v2"
    assert len(original_batch.results) == len(claims)  # type: ignore[attr-defined]
    assert [r.claim_id for r in original_batch.results] == [f"B{i}" for i in range(len(claims))]  # type: ignore[attr-defined]
    for r in original_batch.results:  # type: ignore[attr-defined]
        mue_r = r.mue_report.results[0]
        assert r.processing_status == "NO_DETECTED_EDITS"  # snap_v2 limit=2, units=2
        assert mue_r.mue_value == 2
        assert mue_r.rationale == "policy_v2"

    # A new batch started after the reload uses the newly activated snap_v3 snapshot
    new_batch = mgr.process_batch(claims, "practitioner")
    assert len(new_batch.results) == len(claims)
    assert [r.claim_id for r in new_batch.results] == [f"B{i}" for i in range(len(claims))]
    for r in new_batch.results:
        assert r.mue_report is not None
        mue_r = r.mue_report.results[0]
        assert r.processing_status == "EDITS_DETECTED"  # snap_v3 limit=1, units=2
        assert mue_r.mue_value == 1
        assert mue_r.rationale == "policy_v3"


def test_concurrent_reload_guard_and_zero_dropped_claims() -> None:
    mgr = RuleHotReloadManager(_MockRepo("snap_v1", mue_limit_99486=4, version_label="v1"))  # type: ignore[arg-type]
    reload_in_progress = threading.Event()
    release_reload = threading.Event()

    def _slow_factory() -> _MockRepo:
        reload_in_progress.set()
        release_reload.wait(timeout=5)
        return _MockRepo("snap_v2", mue_limit_99486=2, version_label="v2")

    # Continuous readers must never drop a claim or see partial state during reload
    stop_readers = threading.Event()
    reader_results: list[tuple[str, int]] = []
    reader_errors: list[Exception] = []

    def _reader() -> None:
        idx = 0
        while not stop_readers.is_set():
            try:
                res = mgr.process_claim([_line(f"R{idx}", "L1", "99486", units=3)], "practitioner")
                mue_val = res.mue_report.results[0].mue_value  # type: ignore[union-attr]
                reader_results.append((res.processing_status, int(mue_val)))  # type: ignore[arg-type]
                idx += 1
            except Exception as exc:
                reader_errors.append(exc)

    with ThreadPoolExecutor(max_workers=4) as pool:
        r_futs = [pool.submit(_reader) for _ in range(2)]
        slow_fut = pool.submit(mgr.reload, _slow_factory)  # type: ignore[arg-type]
        assert reload_in_progress.wait(timeout=5)

        # Second concurrent non-blocking reload must be cleanly REJECTED_CONCURRENT
        ev_reject = mgr.reload(lambda: _MockRepo("snap_conflict", mue_limit_99486=9), blocking=False)  # type: ignore[arg-type]
        assert ev_reject.status == "REJECTED_CONCURRENT"
        assert mgr.active_snapshot_id == "snap_v1"

        release_reload.set()
        ev_ok = slow_fut.result(timeout=5)
        assert ev_ok.status == "SUCCEEDED"
        time.sleep(0.05)
        stop_readers.set()
        for f in r_futs:
            f.result(timeout=5)

    assert reader_errors == []
    assert len(reader_results) > 0
    # Every reader saw strictly consistent v1 (limit 4 -> NO_DETECTED_EDITS) OR v2 (limit 2 -> EDITS_DETECTED)
    for status, limit in reader_results:
        assert (limit == 4 and status == "NO_DETECTED_EDITS") or (limit == 2 and status == "EDITS_DETECTED")


def test_historical_and_simulation_guards_preserved_after_reload() -> None:
    mgr = RuleHotReloadManager(_MockRepo("snap_v1", quarters=("2026_Q4", "2027_Q1")))  # type: ignore[arg-type]
    ev = mgr.reload(lambda: _MockRepo("snap_v2", quarters=("2026_Q4", "2027_Q1", "2027_Q2")))  # type: ignore[arg-type]
    assert ev.status == "SUCCEEDED"

    # Strict mode still rejects 2009 historical DOS even after adding 2027_Q2
    hist = mgr.process_claim([_line("H1", "L1", "99486", dos="2009-06-15")], "practitioner")
    assert hist.processing_status == "INVALID_CLAIM_INPUT"
    assert "2008_Q1..2010_Q4" in hist.validation_issues[0]

    # Explicit simulation still clearly flagged SIMULATION
    sim = mgr.process_claim([_line("S1", "L1", "99486", dos="2009-06-15")], "practitioner", simulation_quarter="2027_Q2")
    assert sim.is_simulated is True and sim.selected_quarter == "2027_Q2"
    assert sim.date_of_service == "2009-06-15"
