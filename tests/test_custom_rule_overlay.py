"""Tests for Stage 10D CustomRuleOverlaySnapshot & CustomRuleOverlayManager."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from backend.models.claim_schema import CanonicalClaimLine
from backend.models.custom_rule_models import (
    CUSTOM_RULE_PROVENANCE,
    CustomRuleDraft,
    CustomRuleStatus,
    CustomRuleType,
    MUECustomPayload,
    PTPCustomPayload,
)
from backend.services.custom_rule_overlay import (
    CustomRuleOverlayManager,
    OverlayPublicationError,
)
from backend.services.custom_rule_store import CustomRuleStore


def _ptp_draft(c1: str = "Z1001", c2: str = "Z1002", mod: str = "0") -> CustomRuleDraft:
    return CustomRuleDraft(
        rule_type=CustomRuleType.PTP_CUSTOM,
        payload=PTPCustomPayload(
            column_1=c1,
            column_2=c2,
            modifier_indicator=mod,
            category="practitioner",
            quarter="2027_Q1",
            effective_date="2027-01-01",
            deletion_date=None,
            rationale="Overlay test PTP rule",
        ),
        author="publisher_1",
    )


def _mue_draft(code: str = "Z9001", val: int = 2, mai: int = 1) -> CustomRuleDraft:
    return CustomRuleDraft(
        rule_type=CustomRuleType.MUE_CUSTOM,
        payload=MUECustomPayload(
            procedure_code=code,
            mue_value=val,
            mai_code=mai,
            category="practitioner",
            quarter="2027_Q1",
            effective_date="2027-01-01",
            deletion_date="2027-03-31",
            rationale="Overlay test MUE rule",
        ),
        author="publisher_1",
    )


def _line(cid: str, lid: str, code: str, units: int = 1) -> CanonicalClaimLine:
    return CanonicalClaimLine(
        claim_id=cid,
        claim_line_id=lid,
        beneficiary_id="B1",
        provider_id="P1",
        date_of_service="2027-01-15",
        procedure_code=code,
        claim_type="carrier",
        source_dataset="overlay_test",
        units=units,
    )


def test_empty_initial_overlay_publish_immutability_and_persistence(tmp_path: Path) -> None:
    db = tmp_path / "overlay.db"
    store = CustomRuleStore(db)
    mgr = CustomRuleOverlayManager(store=store)

    init_snap = mgr.acquire_active_snapshot()
    assert init_snap.version == 0
    assert init_snap.rules == ()
    assert init_snap.event_type == "INITIAL_EMPTY"
    assert init_snap.provenance == CUSTOM_RULE_PROVENANCE

    r1 = store.create_rule(_ptp_draft(), rule_key="CR-OV-1", version_id="VER-OV-1")
    snap1 = mgr.publish([r1], actor="admin_1", note="First publish")
    assert snap1.version == 1
    assert snap1.parent_snapshot_id == init_snap.snapshot_id
    assert len(snap1.content_sha256) == 64
    assert snap1.event_type == "PUBLISHED"

    # Snapshot is immutable
    with pytest.raises(FrozenInstanceError):
        snap1.version = 99  # type: ignore[misc]

    # Reopen manager from SQLite -> history & active snapshot restored verbatim
    reloaded = CustomRuleOverlayManager(store=store)
    assert reloaded.active_snapshot.snapshot_id == snap1.snapshot_id
    assert reloaded.active_snapshot.content_sha256 == snap1.content_sha256
    assert len(reloaded.active_snapshot.rules) == 1


def test_invalid_conflicting_or_rejected_publish_preserves_previous(tmp_path: Path) -> None:
    store = CustomRuleStore(tmp_path / "overlay_bad.db")
    mgr = CustomRuleOverlayManager(store=store)
    good = store.create_rule(_ptp_draft("Z1001", "Z1002", "0"), rule_key="CR-G", version_id="VER-G")
    snap1 = mgr.publish([good], actor="admin")

    # Conflicting rules in same candidate overlay rejected
    c_a = store.create_rule(_ptp_draft("Z2001", "Z2002", "0"), rule_key="CR-CA", version_id="VER-CA")
    c_b = store.create_rule(_ptp_draft("Z2001", "Z2002", "1"), rule_key="CR-CB", version_id="VER-CB")
    with pytest.raises(OverlayPublicationError, match="Conflicting PTP"):
        mgr.publish([c_a, c_b], actor="admin")
    assert mgr.active_snapshot.snapshot_id == snap1.snapshot_id

    # Rejected rule status blocked
    rej = store.create_new_version("CR-G", "VER-G", _ptp_draft("Z1001", "Z1002", "1"), version_id="VER-REJ", status=CustomRuleStatus.REJECTED)
    with pytest.raises(OverlayPublicationError, match="REJECTED"):
        mgr.publish([rej], actor="admin")
    assert mgr.active_snapshot.snapshot_id == snap1.snapshot_id


def test_batch_pinning_concurrent_publish_and_rollback(tmp_path: Path) -> None:
    store = CustomRuleStore(tmp_path / "overlay_conc.db")
    mgr = CustomRuleOverlayManager(store=store)
    r_mue2 = store.create_rule(_mue_draft("Z9001", val=2), rule_key="CR-M2", version_id="VER-M2")
    r_mue1 = store.create_rule(_mue_draft("Z9001", val=1), rule_key="CR-M1", version_id="VER-M1")

    snap_v1 = mgr.publish([r_mue2], actor="admin")
    entered = threading.Event()
    proceed = threading.Event()
    claims = [[_line(f"C{i}", "L1", "Z9001", units=2)] for i in range(25)]

    def _batch_worker() -> tuple[str, int]:
        with mgr.pin_snapshot() as pinned:
            entered.set()
            assert proceed.wait(timeout=5)
            hits = sum(
                len(pinned.evaluate_claim(clm, "2027_Q1", "practitioner", "2027-01-15"))
                for clm in claims
            )
            return pinned.snapshot_id, hits

    with ThreadPoolExecutor(max_workers=2) as pool:
        fut = pool.submit(_batch_worker)
        try:
            assert entered.wait(timeout=5)
            snap_v2 = mgr.publish([r_mue1], actor="admin", note="Tighten limit to 1")
            assert snap_v2.version == 2
        finally:
            proceed.set()
        pinned_id, pinned_hits = fut.result(timeout=5)

    # Pinned batch stayed on v1 (limit 2 -> units=2 yields 0 violations)
    assert pinned_id == snap_v1.snapshot_id
    assert pinned_hits == 0

    # Active v2 (limit 1 -> units=2 yields 25 violations)
    assert sum(len(mgr.active_snapshot.evaluate_claim(c, "2027_Q1", "practitioner", "2027-01-15")) for c in claims) == 25

    # Rollback creates a NEW version 3 restoring v1 without erasing history
    snap_rb = mgr.rollback(snap_v1.snapshot_id, actor="admin", reason="Reverting tight limit")
    assert snap_rb.version == 3
    assert snap_rb.event_type == "ROLLED_BACK"
    assert snap_rb.parent_snapshot_id == snap_v2.snapshot_id
    assert snap_rb.restored_from_snapshot_id == snap_v1.snapshot_id
    assert len(mgr.history) == 4  # empty + v1 + v2 + rollback v3
    assert sum(len(mgr.active_snapshot.evaluate_claim(c, "2027_Q1", "practitioner", "2027-01-15")) for c in claims) == 0
