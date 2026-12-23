"""FastAPI backend tests for Stage 8 using TestClient and fast mock repositories."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.models.rule_models import MUERule, PTPRule, RuleVersionSnapshot, TableMetadata
from backend.services.rule_hot_reload import RuleHotReloadManager


class _MockRepo:
    """Thread-safe immutable mock RuleRepository for fast API testing."""

    def __init__(
        self,
        snapshot_id: str,
        *,
        quarters: tuple[str, ...] = ("2026_Q4", "2027_Q1"),
        ptp_quarters: tuple[str, ...] | None = None,
        mue_quarters: tuple[str, ...] | None = None,
        mue_limit_99486: int = 4,
        mue_limit_j1234: int = 2,
        ptp_mod_ind: str = "0",
        version_label: str = "v330r0",
    ) -> None:
        self.is_loaded = True
        pq = ptp_quarters if ptp_quarters is not None else quarters
        mq = mue_quarters if mue_quarters is not None else quarters

        def _meta(rt: str, q: str, cat: str) -> TableMetadata:
            path = rf"D:\Workspace\Projects\EXL_HACKATHON\datasets\processed\rules\{rt}\{q}\{cat}.parquet"
            return TableMetadata(
                rule_type=rt,  # type: ignore[arg-type]
                quarter=q,
                category=cat,
                version=version_label if rt == "ptp" else None,
                row_count=10,
                active_row_count=8,
                deleted_row_count=2,
                duplicate_exact_row_count=1 if rt == "ptp" else 0,
                parquet_path=path,
                parquet_sha256="c" * 64,
                completeness_status="complete",
            )

        windows_all = {
            "2026_Q4": ("2026-10-01", "2027-01-01"),
            "2027_Q1": ("2027-01-01", "2027-04-01"),
        }
        self.snapshot = RuleVersionSnapshot(
            snapshot_id=snapshot_id,
            loaded_at_utc="2026-12-23T00:00:00+00:00",
            quarter_windows={q: windows_all[q] for q in quarters},
            ptp_metadata={(q, "practitioner"): _meta("ptp", q, "practitioner") for q in pq},
            mue_metadata={
                (q, cat): _meta("mue", q, cat)
                for q in mq
                for cat in ("practitioner", "hospital", "dme")
            },
            unavailable_historical_eras=(
                "2008_Q1..2010_Q4 (not publicly published on CMS archive pages)",
            ),
        )
        self._mue_99486 = mue_limit_99486
        self._mue_j1234 = mue_limit_j1234
        self._ptp_mod = ptp_mod_ind
        self._version = version_label

    def get_ptp_history(self, q: str, cat: str, c1: str, c2: str) -> tuple[PTPRule, ...]:
        if (q, cat) not in self.snapshot.ptp_metadata:
            raise KeyError(f"Missing PTP {q}/{cat}")
        if (c1, c2) == ("49592", "49591") and q == "2027_Q1":
            qs, qe = self.snapshot.quarter_windows[q]
            return (
                PTPRule(
                    c1,
                    c2,
                    self._ptp_mod,  # type: ignore[arg-type]
                    qs,
                    None,
                    False,
                    "Misuse of column two code with column one code",
                    cat,  # type: ignore[arg-type]
                    q,
                    self._version,
                    qs,
                    qe,
                    "ccipra-v330r0-f1.txt",
                    "ccipra-v330r0-f1_0.zip",
                    "a" * 64,
                ),
            )
        return ()

    def get_applicable_ptp_rules(
        self, q: str, cat: str, c1: str, c2: str, dos: str, *, exclude_not_applicable: bool = True
    ) -> tuple[PTPRule, ...]:
        return tuple(
            r
            for r in self.get_ptp_history(q, cat, c1, c2)
            if r.is_effective_on(dos, exclude_not_applicable=exclude_not_applicable)
        )

    def get_mue_rule(self, q: str, cat: str, code: str) -> MUERule | None:
        if (q, cat) not in self.snapshot.mue_metadata:
            raise KeyError(f"Missing MUE {q}/{cat}")
        qs, qe = self.snapshot.quarter_windows[q]
        if code == "99486":
            return MUERule(code, self._mue_99486, 1, "1 Line Edit", "CMS policy", cat, q, qs, qe, "mue.csv", "b" * 64)  # type: ignore[arg-type]
        if code == "J1234":
            return MUERule(code, self._mue_j1234, 2, "2 Date of Service Edit: Policy", "Absolute DOS limit", cat, q, qs, qe, "mue.csv", "b" * 64)  # type: ignore[arg-type]
        return None


def _make_app(
    initial_repo: _MockRepo | None = None,
    factory=None,
    *,
    preload_on_startup: bool = False,
):
    return create_app(
        initial_repository=initial_repo,  # type: ignore[arg-type]
        repository_factory=factory,
        preload_on_startup=preload_on_startup,
    )


def test_health_ok_and_unavailable_and_503_guards() -> None:
    repo = _MockRepo("snap_health")
    with TestClient(_make_app(repo)) as client:
        r = client.get("/health")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"
        assert body["active_bundle_available"] is True
        assert body["active_snapshot_id"] == "snap_health"
        assert body["loaded_quarters"] == ["2026_Q4", "2027_Q1"]

    with TestClient(_make_app(None, preload_on_startup=False)) as client:
        assert client.get("/health").status_code == 503
        assert client.get("/health").json()["active_bundle_available"] is False
        assert client.get("/api/v1/rules/active").status_code == 503
        assert client.get("/api/v1/rules/versions").status_code == 503
        assert client.get("/api/v1/rules/reload-history").status_code == 503
        assert client.post("/api/v1/rules/reload").status_code == 503
        assert client.post(
            "/api/v1/claims/process",
            json={
                "claim_id": "C1",
                "date_of_service": "2027-01-15",
                "category": "practitioner",
                "lines": [{"claim_line_id": "L1", "procedure_code": "99486", "units": 1}],
            },
        ).status_code == 503


def test_process_valid_claim_with_ptp_and_mue_explanations() -> None:
    repo = _MockRepo("snap_v1", mue_limit_99486=4)
    with TestClient(_make_app(repo)) as client:
        resp = client.post(
            "/api/v1/claims/process",
            json={
                "claim_id": "CLM-100",
                "date_of_service": "2027-01-15",
                "category": "practitioner",
                "beneficiary_id": "BENE-1",
                "provider_id": "NPI-1",
                "lines": [
                    {"claim_line_id": "L1", "procedure_code": "49592", "units": 1},
                    {"claim_line_id": "L2", "procedure_code": "49591", "units": 1},
                    {"claim_line_id": "L3", "procedure_code": "99486", "units": 5},
                ],
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["snapshot_id"] == "snap_v1"
        assert data["claim_id"] == "CLM-100"
        assert data["selected_quarter"] == "2027_Q1"
        assert data["resolution_mode"] == "STRICT"
        assert data["is_simulated"] is False
        assert data["processing_status"] == "EDITS_DETECTED"
        assert data["summary_counts"]["ptp_conflicts"] == 1
        assert data["summary_counts"]["mue_mai1_violations"] == 1
        assert data["ptp_report"]["results"][0]["outcome"] == "PTP_CONFLICT"
        assert data["mue_report"]["results"][2]["outcome"] == "MUE_MAI1_EXCEEDED"
        edit_types = {e["edit_type"] for e in data["explanation_report"]["explanations"]}
        assert edit_types == {"PTP", "MUE"}


def test_malformed_requests_and_domain_validation_errors() -> None:
    repo = _MockRepo("snap_v1")
    with TestClient(_make_app(repo)) as client:
        # Malformed date -> 422
        assert client.post(
            "/api/v1/claims/process",
            json={
                "claim_id": "C1",
                "date_of_service": "2027/01/15",
                "category": "practitioner",
                "lines": [{"claim_line_id": "L1", "procedure_code": "99486", "units": 1}],
            },
        ).status_code == 422

        # Empty lines -> 422
        assert client.post(
            "/api/v1/claims/process",
            json={
                "claim_id": "C1",
                "date_of_service": "2027-01-15",
                "category": "practitioner",
                "lines": [],
            },
        ).status_code == 422

        # Boolean units rejected -> 422
        assert client.post(
            "/api/v1/claims/process",
            json={
                "claim_id": "C1",
                "date_of_service": "2027-01-15",
                "category": "practitioner",
                "lines": [{"claim_line_id": "L1", "procedure_code": "99486", "units": True}],
            },
        ).status_code == 422

        # Negative units rejected -> 422
        assert client.post(
            "/api/v1/claims/process",
            json={
                "claim_id": "C1",
                "date_of_service": "2027-01-15",
                "category": "practitioner",
                "lines": [{"claim_line_id": "L1", "procedure_code": "99486", "units": -1}],
            },
        ).status_code == 422

        # Bad modifier -> 422
        assert client.post(
            "/api/v1/claims/process",
            json={
                "claim_id": "C1",
                "date_of_service": "2027-01-15",
                "category": "practitioner",
                "lines": [{"claim_line_id": "L1", "procedure_code": "99486", "modifier_1": "599"}],
            },
        ).status_code == 422

        # Unknown extra field -> 422
        assert client.post(
            "/api/v1/claims/process",
            json={
                "claim_id": "C1",
                "date_of_service": "2027-01-15",
                "category": "practitioner",
                "unexpected": "x",
                "lines": [{"claim_line_id": "L1", "procedure_code": "99486", "units": 1}],
            },
        ).status_code == 422

        # Domain mismatch (inconsistent line claim_id & DOS) -> 400 with structured issues
        r_bad = client.post(
            "/api/v1/claims/process",
            json={
                "claim_id": "C1",
                "date_of_service": "2027-01-15",
                "category": "practitioner",
                "lines": [
                    {"claim_line_id": "L1", "procedure_code": "99486", "units": 1},
                    {
                        "claim_line_id": "L2",
                        "claim_id": "OTHER",
                        "date_of_service": "2027-01-16",
                        "procedure_code": "99486",
                        "units": 1,
                    },
                ],
            },
        )
        assert r_bad.status_code == 400
        bad_body = r_bad.json()
        assert bad_body["processing_status"] == "INVALID_CLAIM_INPUT"
        assert len(bad_body["validation_issues"]) >= 2


def test_historical_dos_rejected_and_explicit_simulation_labeled() -> None:
    repo = _MockRepo("snap_v1", mue_limit_99486=4)
    with TestClient(_make_app(repo)) as client:
        # Strict mode rejects 2009 historical DOS with HTTP 400
        r_hist = client.post(
            "/api/v1/claims/process",
            json={
                "claim_id": "H1",
                "date_of_service": "2009-06-15",
                "category": "practitioner",
                "lines": [{"claim_line_id": "L1", "procedure_code": "99486", "units": 2}],
            },
        )
        assert r_hist.status_code == 400
        h = r_hist.json()
        assert h["processing_status"] == "INVALID_CLAIM_INPUT"
        assert h["selected_quarter"] is None
        assert "2008_Q1..2010_Q4" in h["validation_issues"][0]

        # Explicit simulation works and visibly marks SIMULATION metadata
        r_sim = client.post(
            "/api/v1/claims/process",
            json={
                "claim_id": "S1",
                "date_of_service": "2009-06-15",
                "category": "practitioner",
                "simulation_quarter": "2027_Q1",
                "lines": [{"claim_line_id": "L1", "procedure_code": "99486", "units": 5}],
            },
        )
        assert r_sim.status_code == 200
        s = r_sim.json()
        assert s["date_of_service"] == "2009-06-15"
        assert s["selected_quarter"] == "2027_Q1"
        assert s["resolution_mode"] == "SIMULATION"
        assert s["is_simulated"] is True
        exp = s["explanation_report"]["explanations"][0]
        assert "SIMULATION ONLY" in exp["human_readable_explanation"]


def test_batch_ordering_failure_isolation_no_cross_claim_aggregation_and_pinning() -> None:
    repo = _MockRepo("snap_batch_v1", mue_limit_j1234=2)
    with TestClient(_make_app(repo)) as client:
        resp = client.post(
            "/api/v1/claims/batch",
            json={
                "category": "practitioner",
                "claims": [
                    # Two separate claims with same bene/provider/DOS/J1234 units=2 (sum=4 > 2):
                    # MUST NOT aggregate across claims!
                    {
                        "claim_id": "B1",
                        "date_of_service": "2027-01-15",
                        "category": "practitioner",
                        "beneficiary_id": "BENE-SAME",
                        "provider_id": "NPI-SAME",
                        "lines": [{"claim_line_id": "L1", "procedure_code": "J1234", "units": 2}],
                    },
                    # Invalid historical claim isolated in-place
                    {
                        "claim_id": "B2-HIST",
                        "date_of_service": "2009-06-15",
                        "category": "practitioner",
                        "beneficiary_id": "BENE-SAME",
                        "provider_id": "NPI-SAME",
                        "lines": [{"claim_line_id": "L1", "procedure_code": "J1234", "units": 1}],
                    },
                    {
                        "claim_id": "B3",
                        "date_of_service": "2027-01-15",
                        "category": "practitioner",
                        "beneficiary_id": "BENE-SAME",
                        "provider_id": "NPI-SAME",
                        "lines": [{"claim_line_id": "L1", "procedure_code": "J1234", "units": 2}],
                    },
                ],
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["snapshot_id"] == "snap_batch_v1"
        assert body["total_claims"] == 3
        assert body["evaluated_count"] == 2
        assert body["invalid_or_failed_count"] == 1
        assert [c["claim_id"] for c in body["results"]] == ["B1", "B2-HIST", "B3"]
        assert body["results"][0]["processing_status"] == "NO_DETECTED_EDITS"
        assert body["results"][1]["processing_status"] == "INVALID_CLAIM_INPUT"
        assert body["results"][2]["processing_status"] == "NO_DETECTED_EDITS"
        assert all(c["snapshot_id"] == "snap_batch_v1" for c in body["results"])

    # Verify batch pinning holds one snapshot even during concurrent reload
    mgr = RuleHotReloadManager(_MockRepo("snap_p1", mue_limit_99486=4))  # type: ignore[arg-type]
    entered = threading.Event()
    proceed = threading.Event()
    from backend.models.claim_schema import CanonicalClaimLine

    batch_claims = [
        [
            CanonicalClaimLine(
                claim_id=f"P{i}",
                claim_line_id="L1",
                beneficiary_id="BENE-1",
                provider_id="NPI-1",
                date_of_service="2027-01-15",
                procedure_code="99486",
                claim_type="carrier",
                source_dataset="api_test",
                units=3,
            )
        ]
        for i in range(10)
    ]

    def _pinned_worker():
        with mgr.pin_bundle() as pinned:
            entered.set()
            assert proceed.wait(timeout=5)
            return pinned.snapshot_id, pinned.pipeline.process_batch(batch_claims, "practitioner")

    with ThreadPoolExecutor(max_workers=1) as pool:
        fut = pool.submit(_pinned_worker)
        try:
            assert entered.wait(timeout=5)
            ev = mgr.reload(lambda: _MockRepo("snap_p2", mue_limit_99486=2))  # type: ignore[arg-type]
            assert ev.status == "SUCCEEDED"
        finally:
            proceed.set()
        snap_id, res = fut.result(timeout=5)
    assert snap_id == "snap_p1"
    assert all(r.processing_status == "NO_DETECTED_EDITS" for r in res.results)


def test_rules_metadata_reload_lifecycle_sanitization_and_history() -> None:
    calls = {"n": 0}

    def _factory():
        calls["n"] += 1
        if calls["n"] == 1:
            return _MockRepo("snap_v2", mue_limit_99486=2, version_label="v331r0")
        if calls["n"] == 2:
            raise RuntimeError(r"Cannot open D:\secret\internal\rules\bad.parquet")
        return _MockRepo("snap_incomplete", mue_quarters=("2026_Q4",))

    app = _make_app(_MockRepo("snap_v1", mue_limit_99486=4), factory=_factory)
    with TestClient(app) as client:
        # versions & active hide host filesystem paths
        versions = client.get("/api/v1/rules/versions")
        assert versions.status_code == 200
        v_json = versions.json()
        assert v_json["active_snapshot_id"] == "snap_v1"
        assert "D:\\Workspace" not in versions.text
        assert v_json["ptp_tables"][0]["table_file"].endswith(".parquet")

        active = client.get("/api/v1/rules/active")
        assert active.status_code == 200
        assert active.json()["snapshot_id"] == "snap_v1"

        # 1. Successful reload
        r_ok = client.post("/api/v1/rules/reload")
        assert r_ok.status_code == 200
        ev_ok = r_ok.json()
        assert ev_ok["status"] == "SUCCEEDED"
        assert ev_ok["previous_snapshot_id"] == "snap_v1"
        assert ev_ok["new_snapshot_id"] == "snap_v2"
        assert client.get("/api/v1/rules/active").json()["snapshot_id"] == "snap_v2"

        # New claim sees v2 MUE limit (2 -> units=3 exceeds!)
        r_clm = client.post(
            "/api/v1/claims/process",
            json={
                "claim_id": "AFTER-RELOAD",
                "date_of_service": "2027-01-15",
                "category": "practitioner",
                "lines": [{"claim_line_id": "L1", "procedure_code": "99486", "units": 3}],
            },
        )
        assert r_clm.status_code == 200
        assert r_clm.json()["snapshot_id"] == "snap_v2"
        assert r_clm.json()["processing_status"] == "EDITS_DETECTED"

        # 2. Failed reload preserves snap_v2 and redacts filesystem path
        r_fail = client.post("/api/v1/rules/reload", json={"blocking": False})
        assert r_fail.status_code == 500
        ev_fail = r_fail.json()
        assert ev_fail["status"] == "FAILED"
        assert "D:\\secret" not in (ev_fail["error_detail"] or "")
        assert "<path>" in (ev_fail["error_detail"] or "")
        assert client.get("/api/v1/rules/active").json()["snapshot_id"] == "snap_v2"

        # 3. Incomplete snapshot reload rejected & preserves snap_v2
        r_inc = client.post("/api/v1/rules/reload")
        assert r_inc.status_code == 500
        assert r_inc.json()["status"] == "FAILED"
        assert client.get("/api/v1/rules/active").json()["snapshot_id"] == "snap_v2"

        # 4. Reload history contains all 3 attempts
        hist = client.get("/api/v1/rules/reload-history")
        assert hist.status_code == 200
        h_body = hist.json()
        assert h_body["total_events"] == 3
        assert [e["status"] for e in h_body["events"]] == ["SUCCEEDED", "FAILED", "FAILED"]


def test_concurrent_reload_returns_409_conflict() -> None:
    started = threading.Event()
    release = threading.Event()

    def _slow_factory():
        started.set()
        release.wait(timeout=5)
        return _MockRepo("snap_new")

    app = _make_app(_MockRepo("snap_init"), factory=_slow_factory)
    with TestClient(app) as client:
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(client.post, "/api/v1/rules/reload")
            try:
                assert started.wait(timeout=5)
                r2 = client.post("/api/v1/rules/reload", json={"blocking": False})
                assert r2.status_code == 409
                assert r2.json()["status"] == "REJECTED_CONCURRENT"
            finally:
                release.set()
            r1 = f1.result(timeout=5)
            assert r1.status_code == 200
            assert r1.json()["status"] == "SUCCEEDED"


def test_openapi_schema_and_conservative_cors() -> None:
    app = _make_app(_MockRepo("snap_oa"))
    with TestClient(app) as client:
        oa = client.get("/openapi.json")
        assert oa.status_code == 200
        paths = set(oa.json()["paths"].keys())
        expected = {
            "/health",
            "/api/v1/claims/process",
            "/api/v1/claims/batch",
            "/api/v1/rules/versions",
            "/api/v1/rules/active",
            "/api/v1/rules/reload",
            "/api/v1/rules/reload-history",
        }
        assert expected.issubset(paths)

        # Allowed localhost origin receives echoed header; untrusted origin does not
        ok_cors = client.options(
            "/health",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert ok_cors.headers.get("access-control-allow-origin") == "http://localhost:3000"

        blocked_cors = client.options(
            "/health",
            headers={
                "Origin": "https://untrusted.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert blocked_cors.headers.get("access-control-allow-origin") is None


def test_api_default_verbose_and_explicit_sparse_mode() -> None:
    repo = _MockRepo("snap_sparse", mue_limit_99486=4)
    payload = {
        "claim_id": "CLM-SP",
        "date_of_service": "2027-01-15",
        "category": "practitioner",
        "lines": [
            {"claim_line_id": "L1", "procedure_code": "49592", "units": 1},
            {"claim_line_id": "L2", "procedure_code": "49591", "units": 1},
            {"claim_line_id": "L3", "procedure_code": "99486", "units": 2},
        ],
    }
    with TestClient(_make_app(repo)) as client:
        r_default = client.post("/api/v1/claims/process", json=payload)
        assert r_default.status_code == 200
        d_verb = r_default.json()
        # Default stays verbose (1 PTP conflict + 3 MUE line results)
        assert len(d_verb["explanation_report"]["explanations"]) == 4

        r_sparse = client.post(
            "/api/v1/claims/process",
            json={**payload, "include_non_violating": False},
        )
        assert r_sparse.status_code == 200
        d_sp = r_sparse.json()
        assert len(d_sp["explanation_report"]["explanations"]) == 1
        assert d_sp["summary_counts"] == d_verb["summary_counts"]
        assert d_sp["processing_status"] == d_verb["processing_status"]
