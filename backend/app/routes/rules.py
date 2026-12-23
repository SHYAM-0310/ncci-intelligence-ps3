"""Rule version inspection and atomic hot-reload HTTP routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from backend.app.dependencies import (
    RepositoryFactory,
    get_active_bundle,
    get_hot_reload_manager,
    get_repository_factory,
)
from backend.app.schemas import (
    ActiveRuleBundleResponse,
    ReloadEventResponse,
    ReloadHistoryResponse,
    ReloadRequest,
    RuleVersionsResponse,
)
from backend.services.rule_hot_reload import EngineRuntimeBundle, RuleHotReloadManager

router = APIRouter(prefix="/api/v1/rules", tags=["Rules"])


@router.get(
    "/versions",
    response_model=RuleVersionsResponse,
    summary="List loaded quarterly rule versions and table provenance metadata",
    responses={
        503: {"description": "Rules engine runtime bundle is not currently available."},
    },
)
def get_rule_versions(
    bundle: EngineRuntimeBundle = Depends(get_active_bundle),
) -> RuleVersionsResponse:
    """Return available quarters, release windows, row counts, and sanitized table metadata."""
    return RuleVersionsResponse.from_snapshot(bundle.snapshot)


@router.get(
    "/active",
    response_model=ActiveRuleBundleResponse,
    summary="Return currently active immutable runtime bundle metadata",
    responses={
        503: {"description": "Rules engine runtime bundle is not currently available."},
    },
)
def get_active_rule_bundle(
    bundle: EngineRuntimeBundle = Depends(get_active_bundle),
) -> ActiveRuleBundleResponse:
    """Return metadata for the currently active atomic rule snapshot."""
    return ActiveRuleBundleResponse.from_bundle(bundle)


@router.post(
    "/reload",
    response_model=ReloadEventResponse,
    summary="Trigger a validated zero-downtime quarterly rule snapshot reload",
    responses={
        409: {
            "model": ReloadEventResponse,
            "description": "Another rule reload is already in progress.",
        },
        500: {
            "model": ReloadEventResponse,
            "description": "Reload failed or candidate snapshot was incomplete; previous snapshot preserved.",
        },
        503: {"description": "Rules engine runtime bundle is not currently available."},
    },
)
def trigger_rule_reload(
    payload: ReloadRequest | None = None,
    manager: RuleHotReloadManager = Depends(get_hot_reload_manager),
    repo_factory: RepositoryFactory = Depends(get_repository_factory),
) -> ReloadEventResponse | JSONResponse:
    """Load, validate, and atomically swap in a new rule snapshot via RuleHotReloadManager."""
    blocking = payload.blocking if payload is not None else False
    event = manager.reload(repo_factory, blocking=blocking, raise_on_error=False)
    response_model = ReloadEventResponse.from_domain(event)

    if event.status == "SUCCEEDED":
        return response_model
    if event.status == "REJECTED_CONCURRENT":
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=response_model.model_dump(mode="json"),
        )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=response_model.model_dump(mode="json"),
    )


@router.get(
    "/reload-history",
    response_model=ReloadHistoryResponse,
    summary="Return immutable audit history of rule reload attempts",
    responses={
        503: {"description": "Rules engine runtime bundle is not currently available."},
    },
)
def get_reload_history(
    manager: RuleHotReloadManager = Depends(get_hot_reload_manager),
) -> ReloadHistoryResponse:
    """Return all recorded reload attempts (succeeded, failed, and rejected concurrent)."""
    events = [ReloadEventResponse.from_domain(ev) for ev in manager.reload_history]
    return ReloadHistoryResponse(total_events=len(events), events=events)
