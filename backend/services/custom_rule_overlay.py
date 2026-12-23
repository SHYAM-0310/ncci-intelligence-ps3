"""Independent immutable custom-rule overlay & atomic publication manager (Stage 10D).

Design guarantees:
- Official CMS RuleRepository remains 100% read-only and authoritative.
- Custom rules live in a separate immutable CustomRuleOverlaySnapshot with
  provenance locked to `custom_user_authored`, monotonically increasing versions,
  parent snapshot references, and deterministic SHA-256 content hashes.
- Atomic single-reference swap with lock-free reads and batch snapshot pinning.
- Rollback creates a NEW publication snapshot referencing the restored snapshot;
  prior history is never deleted or overwritten.
- Persists publication metadata to the existing Stage 10B `published_custom_snapshots`
  SQLite table via parameterized SQL using CustomRuleStore's existing connection
  helper (without altering Stage 10B code or database schema).
"""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator, Literal, Sequence

from backend.models.claim_schema import CanonicalClaimLine
from backend.models.custom_rule_models import (
    CUSTOM_RULE_PROVENANCE,
    CustomRuleStatus,
    CustomRuleType,
    CustomRuleVersionRecord,
    MUECustomPayload,
    PTPCustomPayload,
    canonical_json_dumps,
    utc_now_iso,
)
from backend.services.custom_rule_store import CustomRuleStore
from backend.services.custom_rule_validator import CustomRuleValidator, date_spans_overlap
from backend.services.ptp_evaluator import NCCI_ASSOCIATED_MODIFIERS

OverlayEventType = Literal["INITIAL_EMPTY", "PUBLISHED", "ROLLED_BACK"]


class OverlayPublicationError(RuntimeError):
    """Raised when a custom-rule overlay fails validation or cannot be published."""


def _compute_overlay_sha256(rules: Sequence[CustomRuleVersionRecord]) -> str:
    canonical = canonical_json_dumps({
        "rules": [
            {
                "rule_key": r.rule_key,
                "version_id": r.version_id,
                "payload_sha256": r.payload_sha256,
            }
            for r in sorted(rules, key=lambda x: (x.rule_key, x.version_id))
        ]
    })
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _date_in_span(dos: str, eff: str, dele: str | None) -> bool:
    if dos < eff:
        return False
    if dele is not None and dos > dele:
        return False
    return True


@dataclass(frozen=True, slots=True)
class CustomRuleOverlaySnapshot:
    """Immutable published custom-rule overlay snapshot with pre-indexed lookups."""

    snapshot_id: str
    version: int
    parent_snapshot_id: str | None
    quarter_scope: tuple[str, ...]
    rules: tuple[CustomRuleVersionRecord, ...]
    content_sha256: str
    published_at_utc: str
    published_by: str
    event_type: OverlayEventType
    restored_from_snapshot_id: str | None = None
    note: str | None = None
    provenance: str = CUSTOM_RULE_PROVENANCE
    _ptp_index: dict[tuple[str, str, str, str], tuple[CustomRuleVersionRecord, ...]] = field(
        default_factory=dict, repr=False, compare=False
    )
    _mue_index: dict[tuple[str, str, str], tuple[CustomRuleVersionRecord, ...]] = field(
        default_factory=dict, repr=False, compare=False
    )

    @classmethod
    def build(
        cls,
        *,
        snapshot_id: str,
        version: int,
        parent_snapshot_id: str | None,
        rules: Sequence[CustomRuleVersionRecord],
        published_by: str,
        event_type: OverlayEventType,
        published_at_utc: str | None = None,
        restored_from_snapshot_id: str | None = None,
        note: str | None = None,
    ) -> "CustomRuleOverlaySnapshot":
        sorted_rules = tuple(sorted(rules, key=lambda r: (r.rule_key, r.version_id)))
        quarters = tuple(sorted({r.quarter for r in sorted_rules}))
        ptp_tmp: dict[tuple[str, str, str, str], list[CustomRuleVersionRecord]] = {}
        mue_tmp: dict[tuple[str, str, str], list[CustomRuleVersionRecord]] = {}

        for rec in sorted_rules:
            if isinstance(rec.payload, PTPCustomPayload):
                p = rec.payload
                ptp_tmp.setdefault((p.quarter, p.category, p.column_1, p.column_2), []).append(rec)
            elif isinstance(rec.payload, MUECustomPayload):
                m = rec.payload
                mue_tmp.setdefault((m.quarter, m.category, m.procedure_code), []).append(rec)

        return cls(
            snapshot_id=snapshot_id,
            version=version,
            parent_snapshot_id=parent_snapshot_id,
            quarter_scope=quarters,
            rules=sorted_rules,
            content_sha256=_compute_overlay_sha256(sorted_rules),
            published_at_utc=published_at_utc or utc_now_iso(),
            published_by=published_by,
            event_type=event_type,
            restored_from_snapshot_id=restored_from_snapshot_id,
            note=note,
            _ptp_index={k: tuple(v) for k, v in ptp_tmp.items()},
            _mue_index={k: tuple(v) for k, v in mue_tmp.items()},
        )

    def get_applicable_ptp(
        self,
        quarter: str,
        category: str,
        column_1: str,
        column_2: str,
        dos: str,
    ) -> tuple[CustomRuleVersionRecord, ...]:
        recs = self._ptp_index.get((quarter, category, column_1.upper(), column_2.upper()), ())
        return tuple(
            r for r in recs
            if isinstance(r.payload, PTPCustomPayload)
            and r.payload.modifier_indicator != "9"
            and _date_in_span(dos, r.payload.effective_date, r.payload.deletion_date)
        )

    def get_applicable_mue(
        self,
        quarter: str,
        category: str,
        procedure_code: str,
        dos: str,
    ) -> tuple[CustomRuleVersionRecord, ...]:
        recs = self._mue_index.get((quarter, category, procedure_code.upper()), ())
        return tuple(
            r for r in recs
            if isinstance(r.payload, MUECustomPayload)
            and _date_in_span(dos, r.payload.effective_date, r.payload.deletion_date)
        )

    def evaluate_claim(
        self,
        claim_lines: Sequence[CanonicalClaimLine],
        quarter: str,
        category: str,
        dos: str,
    ) -> tuple[dict[str, Any], ...]:
        """Evaluate custom PTP & MUE overlay rules for a single claim (read-only)."""
        if not self.rules or not claim_lines:
            return ()

        findings: list[dict[str, Any]] = []
        by_code: dict[str, list[CanonicalClaimLine]] = {}
        for ln in claim_lines:
            if ln.procedure_code:
                code = ln.procedure_code.strip().upper()
                by_code.setdefault(code, []).append(ln)

        # Custom PTP checks (ordered pair matching, never reversed)
        if category in ("practitioner", "hospital"):
            codes = sorted(by_code.keys())
            for c1 in codes:
                for c2 in codes:
                    for rec in self.get_applicable_ptp(quarter, category, c1, c2, dos):
                        p = rec.payload
                        assert isinstance(p, PTPCustomPayload)
                        for l1 in by_code[c1]:
                            for l2 in by_code[c2]:
                                if l1.claim_line_id == l2.claim_line_id:
                                    continue
                                mods = {
                                    m.strip().upper()
                                    for m in (l2.modifier_1, l2.modifier_2, l2.modifier_3, l2.modifier_4,
                                              l1.modifier_1, l1.modifier_2, l1.modifier_3, l1.modifier_4)
                                    if m
                                }
                                ncci_mods = sorted(m for m in mods if m in NCCI_ASSOCIATED_MODIFIERS)
                                if p.modifier_indicator == "0":
                                    outcome = "PTP_CONFLICT"
                                elif p.modifier_indicator == "1" and ncci_mods:
                                    outcome = "NEEDS_MODIFIER_VALIDATION"
                                else:
                                    outcome = "PTP_CONFLICT"
                                findings.append({
                                    "edit_type": "CUSTOM_PTP",
                                    "rule_key": rec.rule_key,
                                    "version_id": rec.version_id,
                                    "rule_id": f"CUSTOM_PTP:{rec.rule_key}:{rec.version_id}:{p.column_1}:{p.column_2}",
                                    "claim_id": l1.claim_id,
                                    "affected_line_ids": (l1.claim_line_id, l2.claim_line_id),
                                    "procedure_codes": (c1, c2),
                                    "modifier_indicator": p.modifier_indicator,
                                    "outcome": outcome,
                                    "provenance": CUSTOM_RULE_PROVENANCE,
                                    "payload_sha256": rec.payload_sha256,
                                    "rationale": p.rationale,
                                })

        # Custom MUE checks (MAI 1 per-line, MAI 2/3 DOS claim-scoped)
        for code, lines in sorted(by_code.items()):
            for rec in self.get_applicable_mue(quarter, category, code, dos):
                p = rec.payload
                assert isinstance(p, MUECustomPayload)
                if p.mai_code == 1:
                    for ln in lines:
                        if ln.units is None:
                            outcome = "MISSING_UNITS"
                        elif ln.units > p.mue_value:
                            outcome = "MUE_MAI1_EXCEEDED"
                        else:
                            continue
                        findings.append({
                            "edit_type": "CUSTOM_MUE",
                            "rule_key": rec.rule_key,
                            "version_id": rec.version_id,
                            "rule_id": f"CUSTOM_MUE:{rec.rule_key}:{rec.version_id}:{code}:MAI1",
                            "claim_id": ln.claim_id,
                            "affected_line_ids": (ln.claim_line_id,),
                            "procedure_codes": (code,),
                            "mue_value": p.mue_value,
                            "mai_code": 1,
                            "reported_units": ln.units,
                            "outcome": outcome,
                            "provenance": CUSTOM_RULE_PROVENANCE,
                            "payload_sha256": rec.payload_sha256,
                            "rationale": p.rationale,
                        })
                else:
                    # MAI 2 / MAI 3: group by (bene, prov, dos, code)
                    groups: dict[tuple[str, str, str], list[CanonicalClaimLine]] = {}
                    for ln in lines:
                        if ln.units is None:
                            findings.append({
                                "edit_type": "CUSTOM_MUE",
                                "rule_key": rec.rule_key,
                                "version_id": rec.version_id,
                                "rule_id": f"CUSTOM_MUE:{rec.rule_key}:{rec.version_id}:{code}:MAI{p.mai_code}",
                                "claim_id": ln.claim_id,
                                "affected_line_ids": (ln.claim_line_id,),
                                "procedure_codes": (code,),
                                "mue_value": p.mue_value,
                                "mai_code": p.mai_code,
                                "outcome": "MISSING_UNITS",
                                "provenance": CUSTOM_RULE_PROVENANCE,
                                "payload_sha256": rec.payload_sha256,
                                "rationale": p.rationale,
                            })
                        elif not ln.beneficiary_id or not ln.provider_id:
                            findings.append({
                                "edit_type": "CUSTOM_MUE",
                                "rule_key": rec.rule_key,
                                "version_id": rec.version_id,
                                "rule_id": f"CUSTOM_MUE:{rec.rule_key}:{rec.version_id}:{code}:MAI{p.mai_code}",
                                "claim_id": ln.claim_id,
                                "affected_line_ids": (ln.claim_line_id,),
                                "procedure_codes": (code,),
                                "mue_value": p.mue_value,
                                "mai_code": p.mai_code,
                                "outcome": "MISSING_GROUPING_INFO",
                                "provenance": CUSTOM_RULE_PROVENANCE,
                                "payload_sha256": rec.payload_sha256,
                                "rationale": p.rationale,
                            })
                        else:
                            gkey = (ln.beneficiary_id, ln.provider_id, dos)
                            groups.setdefault(gkey, []).append(ln)
                    for g_lines in groups.values():
                        total_u = sum(x.units for x in g_lines if x.units is not None)
                        if total_u > p.mue_value:
                            out_name = "MUE_MAI2_EXCEEDED" if p.mai_code == 2 else "MUE_MAI3_EXCEEDED"
                            findings.append({
                                "edit_type": "CUSTOM_MUE",
                                "rule_key": rec.rule_key,
                                "version_id": rec.version_id,
                                "rule_id": f"CUSTOM_MUE:{rec.rule_key}:{rec.version_id}:{code}:MAI{p.mai_code}",
                                "claim_id": g_lines[0].claim_id,
                                "affected_line_ids": tuple(x.claim_line_id for x in g_lines),
                                "procedure_codes": (code,),
                                "mue_value": p.mue_value,
                                "mai_code": p.mai_code,
                                "aggregated_units": total_u,
                                "outcome": out_name,
                                "provenance": CUSTOM_RULE_PROVENANCE,
                                "payload_sha256": rec.payload_sha256,
                                "rationale": p.rationale,
                            })
        return tuple(findings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot_id": self.snapshot_id,
            "version": self.version,
            "parent_snapshot_id": self.parent_snapshot_id,
            "quarter_scope": list(self.quarter_scope),
            "rule_count": len(self.rules),
            "version_ids": [r.version_id for r in self.rules],
            "content_sha256": self.content_sha256,
            "published_at_utc": self.published_at_utc,
            "published_by": self.published_by,
            "event_type": self.event_type,
            "restored_from_snapshot_id": self.restored_from_snapshot_id,
            "note": self.note,
            "provenance": self.provenance,
        }


def _validate_overlay_internal_consistency(rules: Sequence[CustomRuleVersionRecord]) -> None:
    """Reject empty-ID, tampered, rejected, or mutually conflicting rules in a candidate overlay."""
    seen_ver_ids: set[str] = set()
    for i, rec in enumerate(rules):
        if not isinstance(rec, CustomRuleVersionRecord):
            raise OverlayPublicationError("Candidate overlay contains a non-CustomRuleVersionRecord entry.")
        if rec.version_id in seen_ver_ids:
            raise OverlayPublicationError(f"Duplicate version_id in candidate overlay: {rec.version_id!r}.")
        seen_ver_ids.add(rec.version_id)
        if rec.status in (CustomRuleStatus.REJECTED, CustomRuleStatus.ROLLED_BACK):
            raise OverlayPublicationError(
                f"Cannot publish rule {rec.rule_key} ({rec.version_id}) with status {rec.status.value!r}."
            )
        if not rec.verify_sha256():
            raise OverlayPublicationError(
                f"Integrity check failed (SHA-256 mismatch) for rule {rec.rule_key} ({rec.version_id})."
            )
        # Check pairwise conflicts inside candidate overlay
        for other in rules[i + 1 :]:
            if rec.rule_type is not other.rule_type or rec.quarter != other.quarter or rec.category != other.category:
                continue
            p1, p2 = rec.payload, other.payload
            if not date_spans_overlap(p1.effective_date, p1.deletion_date, p2.effective_date, p2.deletion_date):
                continue
            if isinstance(p1, PTPCustomPayload) and isinstance(p2, PTPCustomPayload):
                if p1.column_1 == p2.column_1 and p1.column_2 == p2.column_2 and p1.modifier_indicator != p2.modifier_indicator:
                    raise OverlayPublicationError(
                        f"Conflicting PTP rules in candidate overlay: {rec.version_id} vs {other.version_id}."
                    )
            elif isinstance(p1, MUECustomPayload) and isinstance(p2, MUECustomPayload):
                if p1.procedure_code == p2.procedure_code and (p1.mue_value != p2.mue_value or p1.mai_code != p2.mai_code):
                    raise OverlayPublicationError(
                        f"Conflicting MUE rules in candidate overlay: {rec.version_id} vs {other.version_id}."
                    )


class CustomRuleOverlayManager:
    """Thread-safe atomic manager for independent custom-rule overlay snapshots."""

    def __init__(
        self,
        *,
        store: CustomRuleStore | None = None,
        validator: CustomRuleValidator | None = None,
    ) -> None:
        self._store = store
        self._validator = validator
        self._lock = threading.RLock()
        self._history: list[CustomRuleOverlaySnapshot] = []
        self._active_snapshot: CustomRuleOverlaySnapshot = CustomRuleOverlaySnapshot.build(
            snapshot_id="CRO-0000-EMPTY",
            version=0,
            parent_snapshot_id=None,
            rules=(),
            published_by="system",
            event_type="INITIAL_EMPTY",
            note="Initial empty custom-rule overlay snapshot.",
        )
        self._history.append(self._active_snapshot)
        if store is not None:
            self._load_persisted_snapshots(store)

    def acquire_active_snapshot(self) -> CustomRuleOverlaySnapshot:
        """Lock-free atomic read of the currently active immutable overlay snapshot."""
        return self._active_snapshot

    @contextmanager
    def pin_snapshot(self) -> Iterator[CustomRuleOverlaySnapshot]:
        """Pin the active overlay snapshot for the complete lifetime of a batch."""
        snap = self._active_snapshot
        yield snap

    @property
    def active_snapshot(self) -> CustomRuleOverlaySnapshot:
        return self._active_snapshot

    @property
    def history(self) -> tuple[CustomRuleOverlaySnapshot, ...]:
        with self._lock:
            return tuple(self._history)

    def _persist_snapshot(self, store: CustomRuleStore, snap: CustomRuleOverlaySnapshot) -> None:
        """Persist snapshot metadata via public CustomRuleStore snapshot API."""
        quarter_col = ",".join(snap.quarter_scope) if snap.quarter_scope else "NONE"
        version_refs = [
            {"rule_key": r.rule_key, "version_id": r.version_id} for r in snap.rules
        ]
        meta = {
            "version": snap.version,
            "parent_snapshot_id": snap.parent_snapshot_id,
            "content_sha256": snap.content_sha256,
            "published_by": snap.published_by,
            "event_type": snap.event_type,
            "restored_from_snapshot_id": snap.restored_from_snapshot_id,
            "note": snap.note,
            "provenance": snap.provenance,
        }
        store.save_published_snapshot(
            snapshot_id=snap.snapshot_id,
            quarter=quarter_col,
            version_refs=version_refs,
            created_at_utc=snap.published_at_utc,
            metadata=meta,
        )

    def _load_persisted_snapshots(self, store: CustomRuleStore) -> None:
        """Rehydrate immutable publication history via public CustomRuleStore snapshot API."""
        rows = store.list_published_snapshots()
        for row in rows:
            meta = row["metadata"]
            refs = row["version_refs"]
            loaded_rules: list[CustomRuleVersionRecord] = [
                store.get_version(ref["rule_key"], ref["version_id"]) for ref in refs
            ]
            snap = CustomRuleOverlaySnapshot.build(
                snapshot_id=str(row["snapshot_id"]),
                version=int(meta["version"]),
                parent_snapshot_id=meta.get("parent_snapshot_id"),
                rules=loaded_rules,
                published_by=str(meta.get("published_by", "system")),
                event_type=meta.get("event_type", "PUBLISHED"),
                published_at_utc=str(row["created_at_utc"]),
                restored_from_snapshot_id=meta.get("restored_from_snapshot_id"),
                note=meta.get("note"),
            )
            self._history.append(snap)
            self._active_snapshot = snap

    def publish(
        self,
        rules: Sequence[CustomRuleVersionRecord],
        *,
        actor: str,
        note: str | None = None,
    ) -> CustomRuleOverlaySnapshot:
        """Validate, persist, and atomically activate a new immutable overlay snapshot."""
        if not actor or not actor.strip():
            raise OverlayPublicationError("actor is required to publish a custom-rule overlay.")

        _validate_overlay_internal_consistency(rules)

        if self._validator is not None:
            from backend.models.custom_rule_models import CustomRuleDraft

            for rec in rules:
                draft = CustomRuleDraft(
                    rule_type=rec.rule_type,
                    payload=rec.payload,
                    author=rec.author,
                    plain_language_text=rec.plain_language_text,
                    change_note=rec.change_note,
                )
                vres = self._validator.validate(
                    draft,
                    exclude_rule_key=rec.rule_key,
                    exclude_version_id=rec.version_id,
                )
                if not vres.is_valid:
                    raise OverlayPublicationError(
                        f"Rule {rec.rule_key} ({rec.version_id}) failed validation: {vres.summary}"
                    )

        with self._lock:
            prev = self._active_snapshot
            next_version = prev.version + 1
            digest_prefix = _compute_overlay_sha256(rules)[:8].upper()
            snap_id = f"CRO-{next_version:04d}-{digest_prefix}-{uuid.uuid4().hex[:4].upper()}"
            candidate = CustomRuleOverlaySnapshot.build(
                snapshot_id=snap_id,
                version=next_version,
                parent_snapshot_id=prev.snapshot_id,
                rules=rules,
                published_by=actor.strip(),
                event_type="PUBLISHED",
                note=note,
            )
            if self._store is not None:
                self._persist_snapshot(self._store, candidate)
            self._history.append(candidate)
            # Atomic reference swap — concurrent readers see strictly old OR strictly new snapshot
            self._active_snapshot = candidate
            return candidate

    def rollback(
        self,
        target_snapshot_id: str,
        *,
        actor: str,
        reason: str,
    ) -> CustomRuleOverlaySnapshot:
        """Atomically restore a previously published snapshot as a new immutable version."""
        if not actor or not actor.strip():
            raise OverlayPublicationError("actor is required to roll back a custom-rule overlay.")
        if not reason or not reason.strip():
            raise OverlayPublicationError("reason is required to roll back a custom-rule overlay.")

        with self._lock:
            target = next((s for s in self._history if s.snapshot_id == target_snapshot_id), None)
            if target is None:
                raise OverlayPublicationError(
                    f"Target snapshot {target_snapshot_id!r} was not found in publication history."
                )
            prev = self._active_snapshot
            next_version = prev.version + 1
            snap_id = f"CRO-{next_version:04d}-RB-{uuid.uuid4().hex[:6].upper()}"
            restored = CustomRuleOverlaySnapshot.build(
                snapshot_id=snap_id,
                version=next_version,
                parent_snapshot_id=prev.snapshot_id,
                rules=target.rules,
                published_by=actor.strip(),
                event_type="ROLLED_BACK",
                restored_from_snapshot_id=target.snapshot_id,
                note=reason.strip(),
            )
            if self._store is not None:
                self._persist_snapshot(self._store, restored)
            self._history.append(restored)
            self._active_snapshot = restored
            return restored
