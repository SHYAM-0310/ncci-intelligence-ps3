"""FastAPI routes for the Smart Rule Editor (Stage 10E).

Mounted under `/api/v1/custom-rules`. Existing `/api/v1/claims/*` and
`/api/v1/rules/*` routes and official CMS tables remain strictly untouched.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field

from backend.app.dependencies import (
    get_active_bundle,
    get_custom_rule_overlay_manager,
    get_custom_rule_parser,
    get_custom_rule_store,
)
from backend.app.schemas import ClaimProcessRequest, sanitize_error_detail
from backend.models.custom_rule_models import (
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
from backend.services.custom_rule_simulator import CustomRuleSimulator
from backend.services.custom_rule_store import (
    CustomRuleStore,
    CustomRuleStoreError,
    DuplicateVersionError,
    RuleNotFoundError,
    VersionNotFoundError,
)
from backend.services.custom_rule_validator import CustomRuleValidator
from backend.services.nl_rule_parser import NLRuleParser
from backend.services.rule_hot_reload import EngineRuntimeBundle

router = APIRouter(prefix="/api/v1/custom-rules", tags=["Custom Rules (Smart Rule Editor)"])

_MAX_SIMULATION_CLAIMS = 500


# ---------------------------------------------------------------------------
# Pydantic request / response models (strict validation, extra='forbid')
# ---------------------------------------------------------------------------

class ParseRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    instruction: str = Field(..., min_length=1, max_length=4000)
    author: str = Field(default="api_user", min_length=1, max_length=128)


class CreateDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    rule_type: Literal["PTP_CUSTOM", "MUE_CUSTOM"]
    payload: dict[str, Any]
    author: str = Field(..., min_length=1, max_length=128)
    plain_language_text: str | None = Field(default=None, max_length=4000)
    change_note: str | None = Field(default=None, max_length=1000)
    rule_key: str | None = Field(default=None, min_length=1, max_length=128)
    version_id: str | None = Field(default=None, min_length=1, max_length=128)


class CreateVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    parent_version_id: str = Field(..., min_length=1, max_length=128)
    rule_type: Literal["PTP_CUSTOM", "MUE_CUSTOM"]
    payload: dict[str, Any]
    author: str = Field(..., min_length=1, max_length=128)
    plain_language_text: str | None = Field(default=None, max_length=4000)
    change_note: str | None = Field(default=None, max_length=1000)
    version_id: str | None = Field(default=None, min_length=1, max_length=128)


class SimulateRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[ClaimProcessRequest] = Field(..., min_length=1, max_length=_MAX_SIMULATION_CLAIMS)
    category: Literal["practitioner", "hospital", "dme"]
    simulation_quarter: str | None = None
    actor: str = Field(default="api_user", min_length=1, max_length=128)


class ApproveRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    version_id: str = Field(..., min_length=1, max_length=128)
    approver: str = Field(..., min_length=1, max_length=128)
    confirmed: bool
    approval_note: str | None = Field(default=None, max_length=1000)


class PublishRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    version_id: str = Field(..., min_length=1, max_length=128)
    publisher: str = Field(..., min_length=1, max_length=128)
    confirmed: bool
    publish_note: str | None = Field(default=None, max_length=1000)


class RollbackPublicationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    actor: str = Field(..., min_length=1, max_length=128)
    reason: str = Field(..., min_length=1, max_length=1000)
    confirmed: bool


def _build_draft(
    rule_type_str: str,
    payload_dict: dict[str, Any],
    author: str,
    plain_language_text: str | None,
    change_note: str | None,
) -> CustomRuleDraft:
    rt = CustomRuleType(rule_type_str)
    if rt is CustomRuleType.PTP_CUSTOM:
        payload = PTPCustomPayload.from_dict(payload_dict)
    else:
        payload = MUECustomPayload.from_dict(payload_dict)
    return CustomRuleDraft(
        rule_type=rt,
        payload=payload,
        author=author,
        plain_language_text=plain_language_text,
        change_note=change_note,
    )


def _draft_from_version(ver: Any) -> CustomRuleDraft:
    return CustomRuleDraft(
        rule_type=ver.rule_type,
        payload=ver.payload,
        author=ver.author,
        plain_language_text=ver.plain_language_text,
        change_note=ver.change_note,
    )


def _handle_store_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (RuleNotFoundError, VersionNotFoundError)):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=sanitize_error_detail(str(exc)))
    if isinstance(exc, DuplicateVersionError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=sanitize_error_detail(str(exc)))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=sanitize_error_detail(str(exc)))
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="A custom rule persistence error occurred.",
    )


def _extract_proc_codes(ver: Any) -> set[str]:
    p = ver.payload
    if isinstance(p, PTPCustomPayload):
        return {p.column_1, p.column_2}
    return {p.procedure_code}


def _find_latest_evidence(
    store: CustomRuleStore,
    rule_id: str,
    version_id: str,
    payload_sha256: str,
    cms_snapshot_id: str,
    event_type: str,
) -> bool:
    events = store.get_audit_history(rule_id)
    for ev in reversed(events):
        if ev.version_id != version_id or ev.event_type != event_type:
            continue
        return (
            ev.details.get("payload_sha256") == payload_sha256
            and ev.details.get("cms_snapshot_id") == cms_snapshot_id
        )
    return False


# ---------------------------------------------------------------------------
# A. Parse natural-language instruction (no persistence)
# ---------------------------------------------------------------------------

@router.post("/parse", summary="Parse plain-language rule instruction into a structured draft preview")
def parse_custom_rule(
    body: ParseRuleRequest,
    parser: NLRuleParser = Depends(get_custom_rule_parser),
) -> dict[str, Any]:
    result = parser.parse(body.instruction, author=body.author)
    out = result.to_dict()
    if result.draft is not None:
        out["parsed_payload"] = result.draft.payload.to_dict()
    else:
        out["parsed_payload"] = None
    return out


# ---------------------------------------------------------------------------
# B. Create draft (never auto-approves or publishes)
# ---------------------------------------------------------------------------

@router.post("/drafts", status_code=status.HTTP_201_CREATED, summary="Create a new DRAFT custom rule")
def create_custom_rule_draft(
    body: CreateDraftRequest,
    store: CustomRuleStore = Depends(get_custom_rule_store),
) -> dict[str, Any]:
    try:
        draft = _build_draft(
            body.rule_type,
            body.payload,
            body.author,
            body.plain_language_text,
            body.change_note,
        )
        record = store.create_rule(
            draft,
            rule_key=body.rule_key,
            version_id=body.version_id,
            audit_actor=body.author,
        )
        return record.to_dict()
    except (ValueError, CustomRuleStoreError) as exc:
        raise _handle_store_error(exc) from exc


# ---------------------------------------------------------------------------
# J. Publications & rollback (placed before /{rule_id} to avoid path shadowing)
# ---------------------------------------------------------------------------

@router.get("/publications", summary="List custom-rule overlay publication history")
def list_publications(
    overlay_mgr: CustomRuleOverlayManager = Depends(get_custom_rule_overlay_manager),
) -> dict[str, Any]:
    history = [s.to_dict() for s in overlay_mgr.history]
    return {"total": len(history), "publications": history}


@router.get("/publications/active", summary="Return currently active custom-rule overlay snapshot metadata")
def get_active_publication(
    overlay_mgr: CustomRuleOverlayManager = Depends(get_custom_rule_overlay_manager),
) -> dict[str, Any]:
    return overlay_mgr.acquire_active_snapshot().to_dict()


@router.post(
    "/publications/{snapshot_id}/rollback",
    summary="Atomically roll back active custom overlay to a previously published snapshot",
)
def rollback_publication(
    snapshot_id: str,
    body: RollbackPublicationRequest,
    overlay_mgr: CustomRuleOverlayManager = Depends(get_custom_rule_overlay_manager),
) -> dict[str, Any]:
    if not body.confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (confirmed=true) is required for rollback.",
        )
    try:
        restored = overlay_mgr.rollback(snapshot_id, actor=body.actor, reason=body.reason)
        return restored.to_dict()
    except OverlayPublicationError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=sanitize_error_detail(str(exc)),
        ) from exc


# ---------------------------------------------------------------------------
# C. List & retrieve rules
# ---------------------------------------------------------------------------

@router.get("", summary="List custom rules with optional filters and pagination")
def list_custom_rules(
    rule_type: Literal["PTP_CUSTOM", "MUE_CUSTOM"] | None = Query(default=None),
    rule_status: Literal[
        "DRAFT", "VALIDATED", "SIMULATED", "APPROVED", "PUBLISHED", "ROLLED_BACK", "REJECTED"
    ] | None = Query(default=None, alias="status"),
    quarter: str | None = Query(default=None),
    procedure_code: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    store: CustomRuleStore = Depends(get_custom_rule_store),
) -> dict[str, Any]:
    try:
        items = store.list_rules(
            status=CustomRuleStatus(rule_status) if rule_status else None,
            rule_type=CustomRuleType(rule_type) if rule_type else None,
            quarter=quarter,
        )
    except CustomRuleStoreError as exc:
        raise _handle_store_error(exc) from exc

    if procedure_code:
        code_upper = procedure_code.strip().upper()
        items = [r for r in items if code_upper in _extract_proc_codes(r)]

    total = len(items)
    page = items[offset : offset + limit]
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "items": [r.to_dict() for r in page],
    }


@router.get("/{rule_id}", summary="Retrieve custom rule metadata and current version")
def get_custom_rule(
    rule_id: str,
    store: CustomRuleStore = Depends(get_custom_rule_store),
) -> dict[str, Any]:
    try:
        data = store.get_rule(rule_id)
        return {
            "rule_key": data["rule_key"],
            "rule_type": data["rule_type"],
            "created_at_utc": data["created_at_utc"],
            "current_version": data["current_version"].to_dict(),
        }
    except CustomRuleStoreError as exc:
        raise _handle_store_error(exc) from exc


# ---------------------------------------------------------------------------
# D & E. Version history & append new version
# ---------------------------------------------------------------------------

@router.get("/{rule_id}/versions", summary="List immutable version history for a custom rule")
def list_rule_versions(
    rule_id: str,
    store: CustomRuleStore = Depends(get_custom_rule_store),
) -> dict[str, Any]:
    try:
        versions = store.get_version_history(rule_id)
        return {"rule_key": rule_id, "total": len(versions), "versions": [v.to_dict() for v in versions]}
    except CustomRuleStoreError as exc:
        raise _handle_store_error(exc) from exc


@router.get("/{rule_id}/versions/{version_id}", summary="Retrieve a specific immutable rule version")
def get_rule_version(
    rule_id: str,
    version_id: str,
    store: CustomRuleStore = Depends(get_custom_rule_store),
) -> dict[str, Any]:
    try:
        return store.get_version(rule_id, version_id).to_dict()
    except CustomRuleStoreError as exc:
        raise _handle_store_error(exc) from exc


@router.post(
    "/{rule_id}/versions",
    status_code=status.HTTP_201_CREATED,
    summary="Append a new immutable version referencing an existing parent version",
)
def create_rule_version(
    rule_id: str,
    body: CreateVersionRequest,
    store: CustomRuleStore = Depends(get_custom_rule_store),
) -> dict[str, Any]:
    try:
        draft = _build_draft(
            body.rule_type,
            body.payload,
            body.author,
            body.plain_language_text,
            body.change_note,
        )
        rec = store.create_new_version(
            rule_id,
            body.parent_version_id,
            draft,
            version_id=body.version_id,
            status=CustomRuleStatus.DRAFT,
            audit_actor=body.author,
        )
        return rec.to_dict()
    except (ValueError, CustomRuleStoreError) as exc:
        raise _handle_store_error(exc) from exc


# ---------------------------------------------------------------------------
# F. Validate (read-only against CMS & custom rules; records audit evidence)
# ---------------------------------------------------------------------------

@router.post("/{rule_id}/validate", summary="Validate current rule version against CMS and custom rules")
def validate_custom_rule(
    rule_id: str,
    store: CustomRuleStore = Depends(get_custom_rule_store),
    bundle: EngineRuntimeBundle = Depends(get_active_bundle),
) -> dict[str, Any]:
    try:
        cur = store.get_rule(rule_id)["current_version"]
    except CustomRuleStoreError as exc:
        raise _handle_store_error(exc) from exc

    validator = CustomRuleValidator(repository=bundle.repository, store=store)
    result = validator.validate(
        _draft_from_version(cur),
        exclude_rule_key=cur.rule_key,
        exclude_version_id=cur.version_id,
    )
    if result.is_valid:
        store.append_audit_event(
            rule_id,
            "VALIDATION_PASSED",
            "api_validator",
            version_id=cur.version_id,
            details={
                "payload_sha256": cur.payload_sha256,
                "cms_snapshot_id": bundle.snapshot_id,
                "validation_status": result.validation_status,
            },
        )
    out = result.to_dict()
    out["rule_key"] = cur.rule_key
    out["version_id"] = cur.version_id
    return out


# ---------------------------------------------------------------------------
# G. Impact simulation (bounded sample only, never modifies CMS/active overlay)
# ---------------------------------------------------------------------------

@router.post("/{rule_id}/simulate", summary="Simulate impact of current rule version on a bounded claim sample")
def simulate_custom_rule(
    rule_id: str,
    body: SimulateRuleRequest,
    store: CustomRuleStore = Depends(get_custom_rule_store),
    bundle: EngineRuntimeBundle = Depends(get_active_bundle),
) -> dict[str, Any]:
    try:
        cur = store.get_rule(rule_id)["current_version"]
    except CustomRuleStoreError as exc:
        raise _handle_store_error(exc) from exc

    canonical_claims = [c.to_canonical_lines() for c in body.claims]
    validator = CustomRuleValidator(repository=bundle.repository, store=store)
    simulator = CustomRuleSimulator(bundle.pipeline, validator=validator)
    try:
        report = simulator.simulate(
            cur,
            canonical_claims,
            body.category,
            simulation_quarter=body.simulation_quarter,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=sanitize_error_detail(str(exc)),
        ) from exc

    store.append_audit_event(
        rule_id,
        "SIMULATION_PASSED",
        body.actor,
        version_id=cur.version_id,
        details={
            "simulation_id": report.simulation_id,
            "payload_sha256": cur.payload_sha256,
            "cms_snapshot_id": bundle.snapshot_id,
            "affected_claims": report.affected_claims,
            "newly_detected_edits": report.newly_detected_edits,
        },
    )
    return report.to_dict()


# ---------------------------------------------------------------------------
# H. Approval (requires explicit confirmation + non-stale validation & simulation)
# ---------------------------------------------------------------------------

@router.post("/{rule_id}/approve", summary="Explicitly approve a validated and simulated rule version")
def approve_custom_rule(
    rule_id: str,
    body: ApproveRuleRequest,
    store: CustomRuleStore = Depends(get_custom_rule_store),
    bundle: EngineRuntimeBundle = Depends(get_active_bundle),
) -> dict[str, Any]:
    if not body.confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (confirmed=true) is required for approval.",
        )
    try:
        cur = store.get_rule(rule_id)["current_version"]
    except CustomRuleStoreError as exc:
        raise _handle_store_error(exc) from exc

    if cur.version_id != body.version_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Stale version reference: approval must target the current version.",
        )
    if cur.status not in (CustomRuleStatus.DRAFT, CustomRuleStatus.VALIDATED, CustomRuleStatus.SIMULATED):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot approve rule in status {cur.status.value!r}.",
        )

    val_ok = _find_latest_evidence(
        store, rule_id, cur.version_id, cur.payload_sha256, bundle.snapshot_id, "VALIDATION_PASSED"
    )
    if not val_ok:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Non-stale VALIDATION_PASSED evidence is required before approval.",
        )
    sim_ok = _find_latest_evidence(
        store, rule_id, cur.version_id, cur.payload_sha256, bundle.snapshot_id, "SIMULATION_PASSED"
    )
    if not sim_ok:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Non-stale SIMULATION_PASSED evidence is required before approval.",
        )

    try:
        approved = store.create_new_version(
            rule_id,
            cur.version_id,
            _draft_from_version(cur),
            status=CustomRuleStatus.APPROVED,
            audit_actor=body.approver,
        )
        store.append_audit_event(
            rule_id,
            "RULE_APPROVED",
            body.approver,
            version_id=approved.version_id,
            details={
                "source_version_id": cur.version_id,
                "cms_snapshot_id": bundle.snapshot_id,
                "approval_note": body.approval_note,
            },
        )
        return approved.to_dict()
    except (ValueError, CustomRuleStoreError) as exc:
        raise _handle_store_error(exc) from exc


# ---------------------------------------------------------------------------
# I. Publication (requires APPROVED status, explicit confirmation, final validation)
# ---------------------------------------------------------------------------

@router.post("/{rule_id}/publish", summary="Publish an APPROVED rule version to the active custom overlay")
def publish_custom_rule(
    rule_id: str,
    body: PublishRuleRequest,
    store: CustomRuleStore = Depends(get_custom_rule_store),
    bundle: EngineRuntimeBundle = Depends(get_active_bundle),
    overlay_mgr: CustomRuleOverlayManager = Depends(get_custom_rule_overlay_manager),
) -> dict[str, Any]:
    if not body.confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (confirmed=true) is required for publication.",
        )
    try:
        cur = store.get_rule(rule_id)["current_version"]
    except CustomRuleStoreError as exc:
        raise _handle_store_error(exc) from exc

    if cur.version_id != body.version_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Stale version reference: publication must target the exact approved version.",
        )
    if cur.status is not CustomRuleStatus.APPROVED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only APPROVED rules may be published (current status: {cur.status.value!r}).",
        )

    # Final validation gate against current CMS snapshot & custom store
    validator = CustomRuleValidator(repository=bundle.repository, store=store)
    vres = validator.validate(
        _draft_from_version(cur),
        exclude_rule_key=cur.rule_key,
        exclude_version_id=cur.version_id,
    )
    if not vres.is_valid:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=sanitize_error_detail(f"Final validation failed: {vres.summary}"),
        )

    # Merge cleanly into next overlay (replacing any older version of same logical rule_key)
    existing_rules = [
        r for r in overlay_mgr.acquire_active_snapshot().rules if r.rule_key != cur.rule_key
    ]
    try:
        published_snap = overlay_mgr.publish(
            [*existing_rules, cur],
            actor=body.publisher,
            note=body.publish_note,
        )
    except (OverlayPublicationError, CustomRuleStoreError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=sanitize_error_detail(f"Overlay publication failed: {exc}"),
        ) from exc

    try:
        store.append_audit_event(
            rule_id,
            "RULE_PUBLISHED",
            body.publisher,
            version_id=cur.version_id,
            details={
                "overlay_snapshot_id": published_snap.snapshot_id,
                "overlay_version": published_snap.version,
                "content_sha256": published_snap.content_sha256,
            },
        )
    except CustomRuleStoreError:
        pass  # overlay & published_custom_snapshots already committed atomically

    return {
        "rule_key": cur.rule_key,
        "published_rule_version_id": cur.version_id,
        "overlay_snapshot": published_snap.to_dict(),
    }
