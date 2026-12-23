"""Claim processing HTTP routes delegating strictly to Stage 6/7 services.

Phase 15: Supports explicit opt-in additive custom-rule overlay evaluation
(`apply_custom_overlay=True`). Official CMS evaluation and provenance remain
untouched and authoritative; custom findings are returned separately with
`provenance="custom_user_authored"` and the pinned overlay snapshot ID.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse

from backend.app.dependencies import get_hot_reload_manager
from backend.app.schemas import (
    ClaimBatchRequest,
    ClaimBatchResponse,
    ClaimProcessRequest,
    ClaimProcessResponse,
)
from backend.services.custom_rule_overlay import (
    CustomRuleOverlayManager,
    CustomRuleOverlaySnapshot,
)
from backend.services.rule_hot_reload import RuleHotReloadManager

router = APIRouter(prefix="/api/v1/claims", tags=["Claims"])

_UNRESOLVED_OUTCOMES = frozenset(
    {"NEEDS_MODIFIER_VALIDATION", "MISSING_UNITS", "MISSING_GROUPING_INFO"}
)


def _get_optional_overlay_manager(request: Request) -> CustomRuleOverlayManager | None:
    """Return the app's CustomRuleOverlayManager without failing CMS-only requests."""
    return getattr(request.app.state, "custom_rule_overlay_manager", None)


def _require_overlay_manager(request: Request) -> CustomRuleOverlayManager:
    mgr = _get_optional_overlay_manager(request)
    if mgr is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Custom rule overlay manager is not currently available.",
        )
    return mgr


def _summarize_custom_findings(findings: list[dict[str, Any]]) -> dict[str, int]:
    ptp_count = 0
    mue_count = 0
    conflicts = 0
    unresolved = 0
    for f in findings:
        et = f.get("edit_type")
        if et == "CUSTOM_PTP":
            ptp_count += 1
        elif et == "CUSTOM_MUE":
            mue_count += 1
        if f.get("outcome") in _UNRESOLVED_OUTCOMES:
            unresolved += 1
        else:
            conflicts += 1
    return {
        "total_custom_findings": len(findings),
        "custom_ptp_findings": ptp_count,
        "custom_mue_findings": mue_count,
        "custom_conflicts": conflicts,
        "custom_unresolved": unresolved,
    }


def _evaluate_custom_overlay_for_claim(
    overlay: CustomRuleOverlaySnapshot,
    canonical_lines: list[Any],
    *,
    selected_quarter: str | None,
    category: str,
    date_of_service: str | None,
    processing_status: str,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    if (
        not overlay.rules
        or processing_status == "INVALID_CLAIM_INPUT"
        or not selected_quarter
        or not date_of_service
    ):
        return [], _summarize_custom_findings([])

    raw_findings = overlay.evaluate_claim(
        canonical_lines,
        quarter=selected_quarter,
        category=category,
        dos=date_of_service,
    )
    findings: list[dict[str, Any]] = []
    for f in raw_findings:
        item = dict(f)
        if "affected_line_ids" in item and isinstance(item["affected_line_ids"], tuple):
            item["affected_line_ids"] = list(item["affected_line_ids"])
        if "procedure_codes" in item and isinstance(item["procedure_codes"], tuple):
            item["procedure_codes"] = list(item["procedure_codes"])
        item["overlay_snapshot_id"] = overlay.snapshot_id
        item["overlay_version"] = overlay.version
        findings.append(item)
    return findings, _summarize_custom_findings(findings)


@router.post(
    "/process",
    response_model=ClaimProcessResponse,
    summary="Process a single claim against applicable CMS PTP/MUE rules",
    responses={
        400: {
            "model": ClaimProcessResponse,
            "description": "Claim failed domain validation (e.g., unsupported historical DOS or inconsistent lines).",
        },
        503: {"description": "Rules engine runtime bundle or requested custom overlay manager is unavailable."},
    },
)
def process_claim(
    payload: ClaimProcessRequest,
    request: Request,
    manager: RuleHotReloadManager = Depends(get_hot_reload_manager),
) -> ClaimProcessResponse | JSONResponse:
    """Evaluate one claim using a pinned immutable runtime bundle snapshot."""
    canonical_lines = payload.to_canonical_lines()

    if not payload.apply_custom_overlay:
        with manager.pin_bundle() as bundle:
            result = bundle.pipeline.process_claim(
                canonical_lines,
                payload.category,
                simulation_quarter=payload.simulation_quarter,
                include_not_applicable=payload.include_not_applicable,
                include_non_violating=payload.include_non_violating,
            )
            response_model = ClaimProcessResponse.from_result(result, bundle.snapshot_id)
    else:
        overlay_mgr = _require_overlay_manager(request)
        with manager.pin_bundle() as bundle, overlay_mgr.pin_snapshot() as overlay:
            result = bundle.pipeline.process_claim(
                canonical_lines,
                payload.category,
                simulation_quarter=payload.simulation_quarter,
                include_not_applicable=payload.include_not_applicable,
                include_non_violating=payload.include_non_violating,
            )
            custom_findings, custom_counts = _evaluate_custom_overlay_for_claim(
                overlay,
                canonical_lines,
                selected_quarter=result.selected_quarter,
                category=payload.category,
                date_of_service=result.date_of_service,
                processing_status=result.processing_status,
            )
            response_model = ClaimProcessResponse.from_result(
                result,
                bundle.snapshot_id,
                custom_overlay_applied=True,
                custom_overlay_snapshot_id=overlay.snapshot_id,
                custom_overlay_version=overlay.version,
                custom_findings=custom_findings,
                custom_finding_counts=custom_counts,
            )

    if result.processing_status == "INVALID_CLAIM_INPUT":
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=response_model.model_dump(mode="json"),
        )
    return response_model


@router.post(
    "/batch",
    response_model=ClaimBatchResponse,
    summary="Process a batch of claims against one pinned runtime bundle snapshot",
    responses={
        503: {"description": "Rules engine runtime bundle or requested custom overlay manager is unavailable."},
    },
)
def process_batch(
    payload: ClaimBatchRequest,
    request: Request,
    manager: RuleHotReloadManager = Depends(get_hot_reload_manager),
) -> ClaimBatchResponse:
    """Evaluate multiple claims independently while preserving order and pinning snapshots.

    When `apply_custom_overlay=True`, pins ONE CMS snapshot AND ONE custom overlay
    snapshot for the entire batch so mid-batch publication or rollback never causes
    mixed snapshots within a batch.
    """
    canonical_claims = [clm.to_canonical_lines() for clm in payload.claims]

    if not payload.apply_custom_overlay:
        with manager.pin_bundle() as bundle:
            batch_result = bundle.pipeline.process_batch(
                canonical_claims,
                payload.category,
                simulation_quarter=payload.simulation_quarter,
                include_not_applicable=payload.include_not_applicable,
                include_non_violating=payload.include_non_violating,
            )
            return ClaimBatchResponse.from_batch_result(batch_result, bundle.snapshot_id)

    overlay_mgr = _require_overlay_manager(request)
    with manager.pin_bundle() as bundle, overlay_mgr.pin_snapshot() as overlay:
        batch_result = bundle.pipeline.process_batch(
            canonical_claims,
            payload.category,
            simulation_quarter=payload.simulation_quarter,
            include_not_applicable=payload.include_not_applicable,
            include_non_violating=payload.include_non_violating,
        )
        per_claim_findings: list[list[dict[str, Any]]] = []
        per_claim_counts: list[dict[str, int]] = []
        for claim_lines, claim_res in zip(canonical_claims, batch_result.results):
            c_findings, c_counts = _evaluate_custom_overlay_for_claim(
                overlay,
                claim_lines,
                selected_quarter=claim_res.selected_quarter,
                category=payload.category,
                date_of_service=claim_res.date_of_service,
                processing_status=claim_res.processing_status,
            )
            per_claim_findings.append(c_findings)
            per_claim_counts.append(c_counts)

        return ClaimBatchResponse.from_batch_result(
            batch_result,
            bundle.snapshot_id,
            custom_overlay_applied=True,
            custom_overlay_snapshot_id=overlay.snapshot_id,
            custom_overlay_version=overlay.version,
            per_claim_custom_findings=per_claim_findings,
            per_claim_custom_counts=per_claim_counts,
        )
