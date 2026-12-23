"""Read-only impact simulator comparing CMS baseline vs. proposed custom rule (Stage 10D).

Guarantees:
- Uses the exact same input claims and pinned Stage 6/7 CMS runtime bundle for
  both Baseline and Proposed runs.
- Never mutates input claims, official CMS rule tables, SQLite store, or any
  active custom-rule overlay.
- Clearly separates custom-rule effects (`custom_user_authored`) from CMS edits.
- Missing historical CMS quarters are reported as blocking/unresolved, never clean.
"""

from __future__ import annotations

import time
import uuid
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Any, Sequence

from backend.models.claim_schema import CanonicalClaimLine
from backend.models.custom_rule_models import (
    CUSTOM_RULE_PROVENANCE,
    CustomRuleDraft,
    CustomRuleStatus,
    CustomRuleVersionRecord,
    compute_payload_sha256,
    utc_now_iso,
)
from backend.models.rule_models import MUESetting
from backend.services.claim_pipeline import ClaimProcessingPipeline
from backend.services.custom_rule_overlay import CustomRuleOverlaySnapshot
from backend.services.custom_rule_validator import CustomRuleValidator


@dataclass(frozen=True, slots=True)
class DetailedImpactSimulationReport:
    """Immutable JSON-serializable before/after simulation report."""

    simulation_id: str
    rule_key: str
    version_id: str
    cms_snapshot_id: str
    quarter: str
    category: str
    claims_evaluated: int
    lines_evaluated: int
    failed_claims: int
    baseline_counts: dict[str, int]
    proposed_counts: dict[str, int]
    newly_detected_edits: int
    removed_edits: int
    unchanged_edits: int
    changed_outcomes: int
    newly_unresolved_evaluations: int
    affected_claims: int
    affected_lines: int
    per_claim_summaries: tuple[dict[str, Any], ...]
    warnings: tuple[str, ...]
    limitations: tuple[str, ...]
    is_simulated: bool
    simulated_at_utc: str
    duration_ms: float

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["per_claim_summaries"] = list(self.per_claim_summaries)
        d["warnings"] = list(self.warnings)
        d["limitations"] = list(self.limitations)
        return d


def _record_from_draft(draft: CustomRuleDraft) -> CustomRuleVersionRecord:
    payload_json = draft.to_canonical_json()
    return CustomRuleVersionRecord(
        version_id="VER-SIM-TEMP",
        rule_key="CR-SIM-TEMP",
        parent_version_id=None,
        version_number=1,
        rule_type=draft.rule_type,
        status=CustomRuleStatus.DRAFT,
        author=draft.author,
        created_at_utc=utc_now_iso(),
        quarter=draft.payload.quarter,
        category=draft.payload.category,
        payload=draft.payload,
        payload_json=payload_json,
        plain_language_text=draft.plain_language_text,
        change_note=draft.change_note,
        payload_sha256=compute_payload_sha256(payload_json),
        provenance=CUSTOM_RULE_PROVENANCE,
    )


def _derive_combined_status(conflicts: int, bypassed: int, unresolved: int) -> str:
    active = (conflicts > 0) + (bypassed > 0) + (unresolved > 0)
    if active >= 2:
        return "MIXED_OUTCOMES"
    if conflicts > 0:
        return "EDITS_DETECTED"
    if unresolved > 0:
        return "UNRESOLVED_EVALUATIONS"
    if bypassed > 0:
        return "BYPASSED_EDITS_ONLY"
    return "NO_DETECTED_EDITS"


class CustomRuleSimulator:
    """Deterministic read-only before/after impact simulator."""

    def __init__(
        self,
        pipeline: ClaimProcessingPipeline,
        *,
        validator: CustomRuleValidator | None = None,
    ) -> None:
        self._pipeline = pipeline
        self._validator = validator

    def simulate(
        self,
        rule: CustomRuleVersionRecord | CustomRuleDraft,
        claims: Sequence[Sequence[CanonicalClaimLine]],
        category: MUESetting,
        *,
        simulation_quarter: str | None = None,
    ) -> DetailedImpactSimulationReport:
        """Compare CMS baseline vs. CMS + proposed temporary custom-rule overlay."""
        t0 = time.perf_counter()
        sim_id = f"SIM-{uuid.uuid4().hex[:12].upper()}"
        record = rule if isinstance(rule, CustomRuleVersionRecord) else _record_from_draft(rule)
        draft_for_val = CustomRuleDraft(
            rule_type=record.rule_type,
            payload=record.payload,
            author=record.author,
            plain_language_text=record.plain_language_text,
            change_note=record.change_note,
        )

        warnings: list[str] = []
        limitations: list[str] = [
            "Simulation evaluates the proposed custom rule in an isolated temporary overlay "
            "and does NOT publish, approve, or modify CMS tables or stored rule history."
        ]
        cms_snap_id = (
            self._pipeline.repository.snapshot.snapshot_id
            if self._pipeline.repository.is_loaded
            else "UNLOADED"
        )

        # Reject invalid/duplicate rules before simulation
        if self._validator is not None:
            vres = self._validator.validate(
                draft_for_val,
                exclude_rule_key=record.rule_key if isinstance(rule, CustomRuleVersionRecord) else None,
                exclude_version_id=record.version_id if isinstance(rule, CustomRuleVersionRecord) else None,
            )
            for w in vres.warnings:
                warnings.append(w.message)
            if not vres.is_valid:
                raise ValueError(f"Cannot simulate invalid custom rule: {vres.summary}")

        if simulation_quarter is not None:
            limitations.append(
                f"SIMULATION MODE explicitly requested using CMS quarter {simulation_quarter!r}; "
                "results are NOT historically accurate CMS adjudication for out-of-window DOS values."
            )

        # Build isolated single-rule temporary overlay (never touches active manager!)
        temp_overlay = CustomRuleOverlaySnapshot.build(
            snapshot_id=f"TEMP-{sim_id}",
            version=0,
            parent_snapshot_id=None,
            rules=(record,),
            published_by=record.author,
            event_type="INITIAL_EMPTY",
        )

        # 1. Baseline CMS run
        baseline_batch = self._pipeline.process_batch(
            claims,
            category,
            simulation_quarter=simulation_quarter,
        )

        baseline_counts: Counter[str] = Counter()
        proposed_counts: Counter[str] = Counter()
        newly_detected = 0
        removed_edits = 0
        unchanged_edits = 0
        changed_outcomes = 0
        newly_unresolved = 0
        affected_claims = 0
        affected_line_ids: set[tuple[str | None, str]] = set()
        per_claim_summaries: list[dict[str, Any]] = []

        for claim_lines, base_res in zip(claims, baseline_batch.results):
            base_status = base_res.processing_status
            baseline_counts[f"status:{base_status}"] += 1
            base_conflicts = base_res.summary_counts.get("total_conflicts", 0)
            base_bypassed = base_res.summary_counts.get("total_bypassed", 0)
            base_unres = base_res.summary_counts.get("total_unresolved", 0)
            base_cms_edits = base_conflicts + base_bypassed + base_unres
            baseline_counts["total_conflicts"] += base_conflicts
            baseline_counts["total_unresolved"] += base_unres

            if base_status == "INVALID_CLAIM_INPUT":
                proposed_counts[f"status:{base_status}"] += 1
                per_claim_summaries.append({
                    "claim_id": base_res.claim_id,
                    "baseline_status": base_status,
                    "proposed_status": base_status,
                    "unchanged_cms_edits": 0,
                    "custom_new_edits": 0,
                    "custom_new_unresolved": 0,
                    "validation_issues": list(base_res.validation_issues),
                })
                continue

            # Evaluate temporary custom overlay against exact same claim & resolved quarter
            eff_q = base_res.selected_quarter or record.quarter
            dos = base_res.date_of_service or ""
            custom_findings = temp_overlay.evaluate_claim(claim_lines, eff_q, category, dos)

            # Deduplicate against identical CMS pair/code edit already fired in baseline
            cms_fired_sigs: set[tuple[str, tuple[str, ...], tuple[str, ...], str]] = set()
            if base_res.explanation_report is not None:
                for exp in base_res.explanation_report.explanations:
                    if exp.outcome in (
                        "PTP_CONFLICT",
                        "NEEDS_MODIFIER_VALIDATION",
                        "MUE_MAI1_EXCEEDED",
                        "MUE_MAI2_EXCEEDED",
                        "MUE_MAI3_EXCEEDED",
                        "MISSING_UNITS",
                        "MISSING_GROUPING_INFO",
                    ):
                        cms_fired_sigs.add((
                            exp.edit_type,
                            tuple(exp.procedure_codes),
                            tuple(exp.affected_line_ids),
                            exp.outcome,
                        ))

            claim_new_conflicts = 0
            claim_new_unres = 0
            claim_line_hits: set[str] = set()
            for cf in custom_findings:
                base_edit_type = "PTP" if cf["edit_type"] == "CUSTOM_PTP" else "MUE"
                sig = (base_edit_type, tuple(cf["procedure_codes"]), tuple(cf["affected_line_ids"]), cf["outcome"])
                if sig in cms_fired_sigs:
                    continue  # already fired by CMS baseline — do NOT double-count as new impact!
                if cf["outcome"] in ("PTP_CONFLICT", "MUE_MAI1_EXCEEDED", "MUE_MAI2_EXCEEDED", "MUE_MAI3_EXCEEDED"):
                    claim_new_conflicts += 1
                    claim_line_hits.update(cf["affected_line_ids"])
                elif cf["outcome"] in ("NEEDS_MODIFIER_VALIDATION", "MISSING_UNITS", "MISSING_GROUPING_INFO"):
                    claim_new_unres += 1
                    claim_line_hits.update(cf["affected_line_ids"])

            unchanged_edits += base_cms_edits
            newly_detected += claim_new_conflicts
            newly_unresolved += claim_new_unres

            prop_conflicts = base_conflicts + claim_new_conflicts
            prop_unres = base_unres + claim_new_unres
            prop_status = _derive_combined_status(prop_conflicts, base_bypassed, prop_unres)

            proposed_counts[f"status:{prop_status}"] += 1
            proposed_counts["total_conflicts"] += prop_conflicts
            proposed_counts["total_unresolved"] += prop_unres

            if prop_status != base_status or claim_new_conflicts > 0 or claim_new_unres > 0:
                affected_claims += 1
                if prop_status != base_status:
                    changed_outcomes += 1
                for lid in claim_line_hits:
                    affected_line_ids.add((base_res.claim_id, lid))

            per_claim_summaries.append({
                "claim_id": base_res.claim_id,
                "baseline_status": base_status,
                "proposed_status": prop_status,
                "unchanged_cms_edits": base_cms_edits,
                "custom_new_edits": claim_new_conflicts,
                "custom_new_unresolved": claim_new_unres,
                "custom_findings": [
                    {
                        "rule_id": cf["rule_id"],
                        "outcome": cf["outcome"],
                        "affected_line_ids": list(cf["affected_line_ids"]),
                        "provenance": cf["provenance"],
                    }
                    for cf in custom_findings
                ],
            })

        return DetailedImpactSimulationReport(
            simulation_id=sim_id,
            rule_key=record.rule_key,
            version_id=record.version_id,
            cms_snapshot_id=cms_snap_id,
            quarter=record.quarter,
            category=category,
            claims_evaluated=baseline_batch.total_claims,
            lines_evaluated=baseline_batch.total_input_lines,
            failed_claims=baseline_batch.invalid_or_failed_count,
            baseline_counts=dict(sorted(baseline_counts.items())),
            proposed_counts=dict(sorted(proposed_counts.items())),
            newly_detected_edits=newly_detected,
            removed_edits=removed_edits,
            unchanged_edits=unchanged_edits,
            changed_outcomes=changed_outcomes,
            newly_unresolved_evaluations=newly_unresolved,
            affected_claims=affected_claims,
            affected_lines=len(affected_line_ids),
            per_claim_summaries=tuple(per_claim_summaries),
            warnings=tuple(warnings),
            limitations=tuple(limitations),
            is_simulated=True,
            simulated_at_utc=utc_now_iso(),
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 3),
        )
