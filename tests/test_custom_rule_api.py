"""FastAPI integration tests for Stage 10E Smart Rule Editor endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.models.rule_models import MUERule, PTPRule, RuleVersionSnapshot, TableMetadata
from backend.services.custom_rule_store import CustomRuleStore


class _MockCMSRepo:
    def __init__(self, snapshot_id: str = "cms_mock_1") -> None:
        self.is_loaded = True

        def _meta(rt: str, q: str, cat: str) -> TableMetadata:
            return TableMetadata(
                rule_type=rt,  # type: ignore[arg-type]
                quarter=q,
                category=cat,
                version="v330r0" if rt == "ptp" else None,
                row_count=10,
                active_row_count=10,
                deleted_row_count=0,
                duplicate_exact_row_count=0,
                parquet_path=f"mock/{rt}/{q}/{cat}.parquet",
                parquet_sha256="a" * 64,
                completeness_status="complete",
            )

        self.snapshot = RuleVersionSnapshot(
            snapshot_id=snapshot_id,
            loaded_at_utc="2026-12-23T00:00:00+00:00",
            quarter_windows={"2026_Q4": ("2026-10-01", "2027-01-01"), "2027_Q1": ("2027-01-01", "2027-04-01")},
            ptp_metadata={(q, "practitioner"): _meta("ptp", q, "practitioner") for q in ("2026_Q4", "2027_Q1")},
            mue_metadata={(q, "practitioner"): _meta("mue", q, "practitioner") for q in ("2026_Q4", "2027_Q1")},
            unavailable_historical_eras=("2008_Q1..2010_Q4",),
        )

    def get_ptp_history(self, q: str, cat: str, c1: str, c2: str) -> tuple[PTPRule, ...]:
        if q == "2027_Q1" and cat == "practitioner" and (c1, c2) == ("49592", "49591"):
            return (
                PTPRule(c1, c2, "0", "2027-01-01", None, False, "CMS edit", cat, q, "v330r0", "2027-01-01", "2027-04-01", "p.txt", "p.zip", "a" * 64),  # type: ignore[arg-type]
            )
        return ()

    def get_applicable_ptp_rules(self, q: str, cat: str, c1: str, c2: str, dos: str, *, exclude_not_applicable: bool = True):
        return tuple(r for r in self.get_ptp_history(q, cat, c1, c2) if r.is_effective_on(dos, exclude_not_applicable=exclude_not_applicable))

    def get_mue_rule(self, q: str, cat: str, code: str) -> MUERule | None:
        if q == "2027_Q1" and cat == "practitioner" and code == "99486":
            return MUERule(code, 4, 1, "1 Line Edit", "CMS policy", cat, q, "2027-01-01", "2027-04-01", "m.csv", "b" * 64)  # type: ignore[arg-type]
        return None


def _ptp_payload(c1: str = "Z1001", c2: str = "Z1002", mod_ind: str = "0") -> dict:
    return {
        "column_1": c1,
        "column_2": c2,
        "modifier_indicator": mod_ind,
        "category": "practitioner",
        "quarter": "2027_Q1",
        "effective_date": "2027-01-01",
        "deletion_date": None,
        "rationale": "Custom test PTP rule",
    }


def _make_app(db_path: Path, cms_snap: str = "cms_mock_1"):
    return create_app(
        initial_repository=_MockCMSRepo(cms_snap),  # type: ignore[arg-type]
        preload_on_startup=False,
        custom_rule_db_path=str(db_path),
    )


def test_parse_endpoints_ptp_mue_ambiguous_and_invalid(tmp_path: Path) -> None:
    app = _make_app(tmp_path / "api.db")
    with TestClient(app) as client:
        r_ptp = client.post(
            "/api/v1/custom-rules/parse",
            json={"instruction": "Block procedure Z1001 with Z1002 in practitioner for 2027_Q1 modifier indicator 0 effective 2027-01-01"},
        )
        assert r_ptp.status_code == 200
        assert r_ptp.json()["status"] == "PARSED"
        assert r_ptp.json()["rule_type"] == "PTP_CUSTOM"
        assert r_ptp.json()["parsed_payload"]["column_1"] == "Z1001"

        r_mue = client.post(
            "/api/v1/custom-rules/parse",
            json={"instruction": "Limit procedure Z9001 to 3 units MAI 1 in practitioner for 2027 Q1 effective 2027-01-01"},
        )
        assert r_mue.status_code == 200 and r_mue.json()["rule_type"] == "MUE_CUSTOM"

        r_amb = client.post("/api/v1/custom-rules/parse", json={"instruction": "Limit this procedure to a few units."})
        assert r_amb.status_code == 200 and r_amb.json()["status"] == "NEEDS_CLARIFICATION"

        r_bad = client.post("/api/v1/custom-rules/parse", json={"instruction": "DROP TABLE custom_rules;"})
        assert r_bad.status_code == 200 and r_bad.json()["status"] == "UNSUPPORTED"


def test_full_lifecycle_draft_validate_simulate_approve_publish_restart_and_rollback(tmp_path: Path) -> None:
    db_file = tmp_path / "lifecycle.db"
    with TestClient(_make_app(db_file)) as client:
        # 1. Create DRAFT
        r_cr = client.post(
            "/api/v1/custom-rules/drafts",
            json={
                "rule_type": "PTP_CUSTOM",
                "payload": _ptp_payload("Z1001", "Z1002", "0"),
                "author": "alice",
                "rule_key": "CR-E2E-1",
                "version_id": "VER-E2E-1",
            },
        )
        assert r_cr.status_code == 201
        assert r_cr.json()["status"] == "DRAFT"

        # List, filter, retrieve, 404 on unknown
        lst = client.get("/api/v1/custom-rules?procedure_code=Z1001&status=DRAFT")
        assert lst.status_code == 200 and lst.json()["total"] == 1
        assert client.get("/api/v1/custom-rules/CR-E2E-1").status_code == 200
        assert client.get("/api/v1/custom-rules/DOES-NOT-EXIST").status_code == 404

        # Duplicate rule_key rejected with 409
        assert client.post(
            "/api/v1/custom-rules/drafts",
            json={"rule_type": "PTP_CUSTOM", "payload": _ptp_payload(), "author": "alice", "rule_key": "CR-E2E-1"},
        ).status_code == 409

        # Cannot approve before validation & simulation
        assert client.post(
            "/api/v1/custom-rules/CR-E2E-1/approve",
            json={"version_id": "VER-E2E-1", "approver": "bob", "confirmed": True},
        ).status_code == 409

        # 2. Validate
        r_val = client.post("/api/v1/custom-rules/CR-E2E-1/validate")
        assert r_val.status_code == 200 and r_val.json()["is_valid"] is True

        # Still cannot approve without simulation
        assert client.post(
            "/api/v1/custom-rules/CR-E2E-1/approve",
            json={"version_id": "VER-E2E-1", "approver": "bob", "confirmed": True},
        ).status_code == 409

        # 3. Simulate impact on bounded sample
        r_sim = client.post(
            "/api/v1/custom-rules/CR-E2E-1/simulate",
            json={
                "category": "practitioner",
                "claims": [
                    {
                        "claim_id": "SIM-1",
                        "date_of_service": "2027-01-15",
                        "category": "practitioner",
                        "lines": [
                            {"claim_line_id": "L1", "procedure_code": "Z1001", "units": 1},
                            {"claim_line_id": "L2", "procedure_code": "Z1002", "units": 1},
                        ],
                    }
                ],
            },
        )
        assert r_sim.status_code == 200
        assert r_sim.json()["newly_detected_edits"] == 1
        assert r_sim.json()["affected_claims"] == 1

        # Approval without explicit confirmation rejected
        assert client.post(
            "/api/v1/custom-rules/CR-E2E-1/approve",
            json={"version_id": "VER-E2E-1", "approver": "bob", "confirmed": False},
        ).status_code == 400

        # Cannot publish before approval
        assert client.post(
            "/api/v1/custom-rules/CR-E2E-1/publish",
            json={"version_id": "VER-E2E-1", "publisher": "carol", "confirmed": True},
        ).status_code == 409

        # 4. Approve
        r_app = client.post(
            "/api/v1/custom-rules/CR-E2E-1/approve",
            json={"version_id": "VER-E2E-1", "approver": "bob", "confirmed": True, "approval_note": "Looks good"},
        )
        assert r_app.status_code == 200
        approved_ver_id = r_app.json()["version_id"]
        assert r_app.json()["status"] == "APPROVED"

        # 5. Publish
        r_pub = client.post(
            "/api/v1/custom-rules/CR-E2E-1/publish",
            json={"version_id": approved_ver_id, "publisher": "carol", "confirmed": True},
        )
        assert r_pub.status_code == 200
        pub_snap_id = r_pub.json()["overlay_snapshot"]["snapshot_id"]
        assert r_pub.json()["overlay_snapshot"]["version"] == 1

        active = client.get("/api/v1/custom-rules/publications/active")
        assert active.status_code == 200 and active.json()["snapshot_id"] == pub_snap_id

        # Check existing claims & rules endpoints remain fully operational
        assert client.get("/health").status_code == 200
        assert client.get("/api/v1/rules/active").status_code == 200

    # 6. Restart app against same SQLite DB -> persisted publication restored!
    with TestClient(_make_app(db_file)) as client2:
        active2 = client2.get("/api/v1/custom-rules/publications/active")
        assert active2.status_code == 200
        assert active2.json()["snapshot_id"] == pub_snap_id

        # 7. Roll back to empty initial snapshot (creates new version!)
        pubs = client2.get("/api/v1/custom-rules/publications").json()["publications"]
        empty_snap_id = pubs[0]["snapshot_id"]
        assert client2.post(
            f"/api/v1/custom-rules/publications/{empty_snap_id}/rollback",
            json={"actor": "carol", "reason": "Test rollback", "confirmed": True},
        ).status_code == 200
        active3 = client2.get("/api/v1/custom-rules/publications/active").json()
        assert active3["event_type"] == "ROLLED_BACK"
        assert active3["restored_from_snapshot_id"] == empty_snap_id
        assert active3["rule_count"] == 0

        # Invalid rollback snapshot ID -> 404
        assert client2.post(
            "/api/v1/custom-rules/publications/NO_SUCH_SNAP/rollback",
            json={"actor": "carol", "reason": "bad", "confirmed": True},
        ).status_code == 404


def test_cms_duplicate_validation_and_openapi_routes(tmp_path: Path) -> None:
    app = _make_app(tmp_path / "dup.db")
    with TestClient(app) as client:
        # Duplicate CMS PTP pair fails validation and cannot be simulated
        r_cr = client.post(
            "/api/v1/custom-rules/drafts",
            json={"rule_type": "PTP_CUSTOM", "payload": _ptp_payload("49592", "49591", "0"), "author": "alice", "rule_key": "CR-DUP"},
        )
        assert r_cr.status_code == 201
        r_val = client.post("/api/v1/custom-rules/CR-DUP/validate")
        assert r_val.status_code == 200 and r_val.json()["is_valid"] is False
        assert r_val.json()["exact_duplicates"][0]["conflict_type"] == "EXACT_DUPLICATE_CMS"

        r_sim = client.post(
            "/api/v1/custom-rules/CR-DUP/simulate",
            json={
                "category": "practitioner",
                "claims": [{
                    "claim_id": "C1", "date_of_service": "2027-01-15", "category": "practitioner",
                    "lines": [{"claim_line_id": "L1", "procedure_code": "49592", "units": 1}],
                }],
            },
        )
        assert r_sim.status_code == 400

        # OpenAPI lists all new custom-rules endpoints
        paths = set(client.get("/openapi.json").json()["paths"].keys())
        for expected in (
            "/api/v1/custom-rules/parse",
            "/api/v1/custom-rules/drafts",
            "/api/v1/custom-rules",
            "/api/v1/custom-rules/publications",
            "/api/v1/custom-rules/publications/active",
            "/api/v1/custom-rules/publications/{snapshot_id}/rollback",
            "/api/v1/custom-rules/{rule_id}",
            "/api/v1/custom-rules/{rule_id}/versions",
            "/api/v1/custom-rules/{rule_id}/versions/{version_id}",
            "/api/v1/custom-rules/{rule_id}/validate",
            "/api/v1/custom-rules/{rule_id}/simulate",
            "/api/v1/custom-rules/{rule_id}/approve",
            "/api/v1/custom-rules/{rule_id}/publish",
        ):
            assert expected in paths
