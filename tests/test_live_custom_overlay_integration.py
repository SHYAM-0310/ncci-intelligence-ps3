"""Phase 15 live custom-rule overlay integration tests.

All tests run strictly against isolated temporary SQLite databases (`tmp_path`)
and lightweight mock CMS repositories; persistent `custom_rules.db` and official
CMS datasets are never touched.
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.models.custom_rule_models import (
    CUSTOM_RULE_PROVENANCE,
    CustomRuleDraft,
    CustomRuleStatus,
    CustomRuleType,
    MUECustomPayload,
    PTPCustomPayload,
)
from backend.services.custom_rule_overlay import CustomRuleOverlayManager
from backend.services.custom_rule_store import CustomRuleStore

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_api import _MockRepo  # noqa: E402


def _make_mock_repo(snapshot_id: str = "cms_mock_p15"):
    """Reuse existing Stage 8 mock RuleRepository (CMS pair 49592->49591 in 2027_Q1)."""
    return _MockRepo(snapshot_id, quarters=("2026_Q4", "2027_Q1"))


def _ptp_draft(col1="Z1001", col2="Z1002", mod_ind="0", eff="2027-01-01", dele=None):
    return CustomRuleDraft(
        rule_type=CustomRuleType.PTP_CUSTOM,
        payload=PTPCustomPayload(
            column_1=col1,
            column_2=col2,
            modifier_indicator=mod_ind,
            category="practitioner",
            quarter="2027_Q1",
            effective_date=eff,
            deletion_date=dele,
            rationale="Custom PTP integration test",
        ),
        author="tester",
    )


def _mue_draft(code="Z9001", value=3, mai=1, eff="2027-01-01", dele=None):
    return CustomRuleDraft(
        rule_type=CustomRuleType.MUE_CUSTOM,
        payload=MUECustomPayload(
            procedure_code=code,
            mue_value=value,
            mai_code=mai,
            category="practitioner",
            quarter="2027_Q1",
            effective_date=eff,
            deletion_date=dele,
            rationale="Custom MUE integration test",
        ),
        author="tester",
    )


@pytest.fixture()
def env(tmp_path: Path):
    store = CustomRuleStore(tmp_path / "p15_test.db")
    overlay_mgr = CustomRuleOverlayManager(store=store)
    repo = _make_mock_repo()
    app = create_app(
        initial_repository=repo,
        preload_on_startup=False,
        custom_rule_store=store,
        custom_rule_overlay_manager=overlay_mgr,
    )
    with TestClient(app) as client:
        yield client, store, overlay_mgr, app


def _ptp_claim(claim_id="CLM-1", dos="2027-01-15", c1="Z1001", c2="Z1002", mod2=None, apply_overlay=None):
    body = {
        "claim_id": claim_id,
        "date_of_service": dos,
        "category": "practitioner",
        "beneficiary_id": "BENE-1",
        "provider_id": "NPI-1",
        "lines": [
            {"claim_line_id": "L1", "procedure_code": c1, "units": 1},
            {"claim_line_id": "L2", "procedure_code": c2, "units": 1, "modifier_1": mod2},
        ],
    }
    if apply_overlay is not None:
        body["apply_custom_overlay"] = apply_overlay
    return body


def test_default_and_disabled_preserve_cms_only_behavior(env):
    client, store, overlay_mgr, _ = env
    rec = store.create_rule(_ptp_draft())
    overlay_mgr.publish([rec], actor="pub")

    r_default = client.post("/api/v1/claims/process", json=_ptp_claim(apply_overlay=None))
    r_false = client.post("/api/v1/claims/process", json=_ptp_claim(apply_overlay=False))
    assert r_default.status_code == 200
    assert r_false.status_code == 200

    for data in (r_default.json(), r_false.json()):
        assert data["custom_overlay_applied"] is False
        assert data["custom_overlay_snapshot_id"] is None
        assert data["custom_findings"] == []
        assert data["custom_finding_counts"] == {}


def test_empty_overlay_returns_metadata_and_zero_findings(env):
    client, _, _, _ = env
    res = client.post("/api/v1/claims/process", json=_ptp_claim(apply_overlay=True))
    assert res.status_code == 200
    data = res.json()
    assert data["custom_overlay_applied"] is True
    assert data["custom_overlay_snapshot_id"] == "CRO-0000-EMPTY"
    assert data["custom_overlay_version"] == 0
    assert data["custom_findings"] == []
    assert data["custom_finding_counts"]["total_custom_findings"] == 0


def test_published_custom_ptp_rule_and_provenance_separation(env):
    client, store, overlay_mgr, _ = env
    rec = store.create_rule(_ptp_draft("Z1001", "Z1002", mod_ind="0"))
    snap = overlay_mgr.publish([rec], actor="pub")

    # Claim has BOTH a CMS PTP conflict (49592->49591) AND a custom PTP conflict (Z1001->Z1002)
    payload = {
        "claim_id": "CLM-BOTH",
        "date_of_service": "2027-01-15",
        "category": "practitioner",
        "beneficiary_id": "BENE-1",
        "provider_id": "NPI-1",
        "apply_custom_overlay": True,
        "lines": [
            {"claim_line_id": "L1", "procedure_code": "49592", "units": 1},
            {"claim_line_id": "L2", "procedure_code": "49591", "units": 1},
            {"claim_line_id": "L3", "procedure_code": "Z1001", "units": 1},
            {"claim_line_id": "L4", "procedure_code": "Z1002", "units": 1},
        ],
    }
    res = client.post("/api/v1/claims/process", json=payload)
    assert res.status_code == 200
    data = res.json()

    # Official CMS findings remain intact and separate
    assert data["summary_counts"]["ptp_conflicts"] == 1
    assert data["custom_overlay_applied"] is True
    assert data["custom_overlay_snapshot_id"] == snap.snapshot_id
    assert data["custom_overlay_version"] == snap.version
    assert len(data["custom_findings"]) == 1

    cf = data["custom_findings"][0]
    assert cf["edit_type"] == "CUSTOM_PTP"
    assert cf["rule_key"] == rec.rule_key
    assert cf["version_id"] == rec.version_id
    assert cf["payload_sha256"] == rec.payload_sha256
    assert cf["provenance"] == CUSTOM_RULE_PROVENANCE
    assert cf["overlay_snapshot_id"] == snap.snapshot_id
    assert cf["outcome"] == "PTP_CONFLICT"
    assert cf["procedure_codes"] == ["Z1001", "Z1002"]


def test_custom_ptp_preserves_directionality_regardless_of_line_order(env):
    client, store, overlay_mgr, _ = env
    rec = store.create_rule(_ptp_draft("Z1001", "Z1002", mod_ind="0"))
    overlay_mgr.publish([rec], actor="pub")

    # Reversing claim line order (L1=Z1002, L2=Z1001) still matches directed rule Z1001 -> Z1002
    res = client.post("/api/v1/claims/process", json=_ptp_claim(c1="Z1002", c2="Z1001", apply_overlay=True))
    assert res.status_code == 200
    findings = res.json()["custom_findings"]
    assert len(findings) == 1
    assert findings[0]["procedure_codes"] == ["Z1001", "Z1002"]
    assert findings[0]["affected_line_ids"] == ["L2", "L1"]

    # Non-matching pair does not fire
    res_other = client.post("/api/v1/claims/process", json=_ptp_claim(c1="Z1002", c2="Z9999", apply_overlay=True))
    assert res_other.status_code == 200
    assert res_other.json()["custom_findings"] == []


def test_custom_mue_mai1_mai2_and_missing_info_unresolved(env):
    client, store, overlay_mgr, _ = env
    m1 = store.create_rule(_mue_draft("Z9001", value=3, mai=1))
    m2 = store.create_rule(_mue_draft("Z9002", value=4, mai=2))
    overlay_mgr.publish([m1, m2], actor="pub")

    # Exceeds MAI 1
    r1 = client.post("/api/v1/claims/process", json={
        "claim_id": "M1",
        "date_of_service": "2027-01-15",
        "category": "practitioner",
        "beneficiary_id": "B1",
        "provider_id": "P1",
        "apply_custom_overlay": True,
        "lines": [{"claim_line_id": "L1", "procedure_code": "Z9001", "units": 5}],
    })
    assert r1.status_code == 200
    assert r1.json()["custom_findings"][0]["outcome"] == "MUE_MAI1_EXCEEDED"
    assert r1.json()["custom_findings"][0]["provenance"] == CUSTOM_RULE_PROVENANCE

    # Missing units -> explicit unresolved outcome
    r_miss = client.post("/api/v1/claims/process", json={
        "claim_id": "M-MISS",
        "date_of_service": "2027-01-15",
        "category": "practitioner",
        "beneficiary_id": "B1",
        "provider_id": "P1",
        "apply_custom_overlay": True,
        "lines": [{"claim_line_id": "L1", "procedure_code": "Z9001", "units": None}],
    })
    assert r_miss.status_code == 200
    assert r_miss.json()["custom_findings"][0]["outcome"] == "MISSING_UNITS"
    assert r_miss.json()["custom_finding_counts"]["custom_unresolved"] == 1

    # MAI 2 missing grouping info -> MISSING_GROUPING_INFO
    r_grp = client.post("/api/v1/claims/process", json={
        "claim_id": "M-GRP",
        "date_of_service": "2027-01-15",
        "category": "practitioner",
        "apply_custom_overlay": True,
        "lines": [{"claim_line_id": "L1", "procedure_code": "Z9002", "units": 5}],
    })
    assert r_grp.status_code == 200
    assert r_grp.json()["custom_findings"][0]["outcome"] == "MISSING_GROUPING_INFO"


def test_draft_approved_unpublished_and_rolled_back_excluded(env):
    client, store, overlay_mgr, _ = env
    draft = store.create_rule(_ptp_draft("Z1001", "Z1002"))
    approved = store.create_rule(_ptp_draft("Z2001", "Z2002"))
    approved_v2 = store.create_new_version(
        approved.rule_key,
        parent_version_id=approved.version_id,
        draft=_ptp_draft("Z2001", "Z2002"),
        status=CustomRuleStatus.APPROVED,
    )

    # Neither draft nor approved-but-unpublished fires
    r_none = client.post("/api/v1/claims/process", json=_ptp_claim(c1="Z1001", c2="Z1002", apply_overlay=True))
    assert r_none.json()["custom_findings"] == []
    r_app = client.post("/api/v1/claims/process", json=_ptp_claim(c1="Z2001", c2="Z2002", apply_overlay=True))
    assert r_app.json()["custom_findings"] == []

    # Publish approved_v2 -> now fires
    overlay_mgr.publish([approved_v2], actor="pub")
    r_pub = client.post("/api/v1/claims/process", json=_ptp_claim(c1="Z2001", c2="Z2002", apply_overlay=True))
    assert len(r_pub.json()["custom_findings"]) == 1

    # Rollback to initial empty -> stops firing
    overlay_mgr.rollback("CRO-0000-EMPTY", actor="pub", reason="Revert test")
    r_rb = client.post("/api/v1/claims/process", json=_ptp_claim(c1="Z2001", c2="Z2002", apply_overlay=True))
    assert r_rb.json()["custom_findings"] == []
    assert draft.status is CustomRuleStatus.DRAFT


def test_dos_outside_effective_window_does_not_fire(env):
    client, store, overlay_mgr, _ = env
    rec = store.create_rule(_ptp_draft("Z1001", "Z1002", eff="2027-02-01", dele="2027-02-28"))
    overlay_mgr.publish([rec], actor="pub")

    r_before = client.post("/api/v1/claims/process", json=_ptp_claim(dos="2027-01-15", apply_overlay=True))
    r_inside = client.post("/api/v1/claims/process", json=_ptp_claim(dos="2027-02-15", apply_overlay=True))
    r_after = client.post("/api/v1/claims/process", json=_ptp_claim(dos="2027-03-15", apply_overlay=True))

    assert r_before.json()["custom_findings"] == []
    assert len(r_inside.json()["custom_findings"]) == 1
    assert r_after.json()["custom_findings"] == []


def test_unavailable_overlay_manager_returns_503_when_requested(tmp_path: Path):
    repo = _make_mock_repo()
    app = create_app(initial_repository=repo, preload_on_startup=False)
    app.state.custom_rule_overlay_manager = None

    with TestClient(app) as client:
        app.state.custom_rule_overlay_manager = None
        r_cms = client.post("/api/v1/claims/process", json=_ptp_claim(apply_overlay=False))
        assert r_cms.status_code == 200
        r_ov = client.post("/api/v1/claims/process", json=_ptp_claim(apply_overlay=True))
        assert r_ov.status_code == 503


def test_batch_pins_single_custom_snapshot_during_concurrent_publish_and_rollback(env):
    client, store, overlay_mgr, app = env
    r_a = store.create_rule(_ptp_draft("Z1001", "Z1002"))
    snap_a = overlay_mgr.publish([r_a], actor="pub")

    r_b = store.create_rule(_ptp_draft("Z3001", "Z3002"))
    batch_entered = threading.Event()
    allow_finish = threading.Event()
    orig_process_batch = app.state.hot_reload_manager.acquire_active_bundle().pipeline.process_batch
    errors: list[Exception] = []
    batch_holder: dict = {}

    def _paused_process_batch(*args, **kwargs):
        batch_entered.set()
        if not allow_finish.wait(timeout=5):
            raise TimeoutError("Timed out waiting for concurrent publish.")
        return orig_process_batch(*args, **kwargs)

    def _worker():
        try:
            batch_holder["resp"] = client.post("/api/v1/claims/batch", json={
                "category": "practitioner",
                "apply_custom_overlay": True,
                "claims": [
                    _ptp_claim("B1", c1="Z1001", c2="Z1002"),
                    _ptp_claim("B2", c1="Z3001", c2="Z3002"),
                ],
            })
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    pipeline = app.state.hot_reload_manager.acquire_active_bundle().pipeline
    with patch.object(pipeline, "process_batch", side_effect=_paused_process_batch):
        t = threading.Thread(target=_worker)
        t.start()
        assert batch_entered.wait(timeout=5)
        snap_b = overlay_mgr.publish([r_b], actor="pub")
        assert overlay_mgr.acquire_active_snapshot().snapshot_id == snap_b.snapshot_id
        allow_finish.set()
        t.join(timeout=10)

    assert not errors
    resp = batch_holder["resp"]
    assert resp.status_code == 200
    data = resp.json()
    # Entire in-flight batch used snap_a consistently (never mixed with snap_b)
    assert data["custom_overlay_snapshot_id"] == snap_a.snapshot_id
    assert len(data["results"][0]["custom_findings"]) == 1
    assert data["results"][1]["custom_findings"] == []
    assert all(r["custom_overlay_snapshot_id"] == snap_a.snapshot_id for r in data["results"])

    # Next batch immediately uses snap_b
    next_resp = client.post("/api/v1/claims/batch", json={
        "category": "practitioner",
        "apply_custom_overlay": True,
        "claims": [
            _ptp_claim("B1", c1="Z1001", c2="Z1002"),
            _ptp_claim("B2", c1="Z3001", c2="Z3002"),
        ],
    })
    assert next_resp.status_code == 200
    next_data = next_resp.json()
    assert next_data["custom_overlay_snapshot_id"] == snap_b.snapshot_id
    assert next_data["results"][0]["custom_findings"] == []
    assert len(next_data["results"][1]["custom_findings"]) == 1

    # Rollback to snap_a takes effect on subsequent request
    snap_rb = overlay_mgr.rollback(snap_a.snapshot_id, actor="pub", reason="Restore A")
    rb_resp = client.post("/api/v1/claims/process", json=_ptp_claim("RB", c1="Z1001", c2="Z1002", apply_overlay=True))
    assert rb_resp.json()["custom_overlay_snapshot_id"] == snap_rb.snapshot_id
    assert len(rb_resp.json()["custom_findings"]) == 1
    time.sleep(0)
