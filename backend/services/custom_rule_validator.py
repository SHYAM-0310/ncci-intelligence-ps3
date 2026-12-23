"""Read-only custom-rule validator, duplicate detector & conflict detector (Stage 10C).

Checks proposed custom PTP/MUE drafts against:
1. Schema & domain rules (strict payload types, codes, modifier indicators, MAI, dates).
2. Official CMS RuleRepository (STRICTLY READ-ONLY; missing historical quarters are
   flagged as unavailable blockers rather than assumed safe).
3. Existing custom rules and historical versions in CustomRuleStore (STRICTLY READ-ONLY).

Does NOT approve, publish, simulate, modify, or execute any rules.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from backend.models.custom_rule_models import (
    CustomRuleDraft,
    CustomRuleStatus,
    CustomRuleType,
    CustomRuleVersionRecord,
    MUECustomPayload,
    PTPCustomPayload,
    RuleConflictFinding,
)
from backend.services.custom_rule_store import CustomRuleStore
from backend.services.rule_repository import RuleRepository

ValidationStatus = Literal["VALID", "VALID_WITH_WARNINGS", "INVALID"]


def date_spans_overlap(
    eff_a: str | None,
    del_a: str | None,
    eff_b: str | None,
    del_b: str | None,
) -> bool:
    """Return True iff two inclusive [eff, del] date spans overlap (None = open bound)."""
    if eff_a is not None and del_b is not None and eff_a > del_b:
        return False
    if eff_b is not None and del_a is not None and eff_b > del_a:
        return False
    return True


@dataclass(frozen=True, slots=True)
class CustomRuleValidationResult:
    """Immutable structured validation, duplicate, and conflict detection report."""

    validation_status: ValidationStatus
    is_valid: bool
    schema_errors: tuple[str, ...]
    exact_duplicates: tuple[RuleConflictFinding, ...]
    conflicts: tuple[RuleConflictFinding, ...]
    warnings: tuple[RuleConflictFinding, ...]
    checked_cms_snapshot_id: str | None
    historical_data_available: bool
    summary: str

    @property
    def all_findings(self) -> tuple[RuleConflictFinding, ...]:
        return self.exact_duplicates + self.conflicts + self.warnings

    def to_dict(self) -> dict[str, object]:
        return {
            "validation_status": self.validation_status,
            "is_valid": self.is_valid,
            "schema_errors": list(self.schema_errors),
            "exact_duplicates": [f.to_dict() for f in self.exact_duplicates],
            "conflicts": [f.to_dict() for f in self.conflicts],
            "warnings": [f.to_dict() for f in self.warnings],
            "checked_cms_snapshot_id": self.checked_cms_snapshot_id,
            "historical_data_available": self.historical_data_available,
            "summary": self.summary,
        }


class CustomRuleValidator:
    """Read-only validator checking custom drafts against CMS rules and SQLite store."""

    def __init__(
        self,
        repository: RuleRepository | None = None,
        store: CustomRuleStore | None = None,
    ) -> None:
        self._repository = repository
        self._store = store

    def validate(
        self,
        draft: CustomRuleDraft,
        *,
        exclude_rule_key: str | None = None,
        exclude_version_id: str | None = None,
    ) -> CustomRuleValidationResult:
        """Validate a CustomRuleDraft without mutating CMS tables or SQLite state."""
        schema_errors: list[str] = []
        exact_dups: list[RuleConflictFinding] = []
        conflicts: list[RuleConflictFinding] = []
        warnings: list[RuleConflictFinding] = []

        if not isinstance(draft, CustomRuleDraft):
            return CustomRuleValidationResult(
                validation_status="INVALID",
                is_valid=False,
                schema_errors=("Expected a CustomRuleDraft instance.",),
                exact_duplicates=(),
                conflicts=(),
                warnings=(),
                checked_cms_snapshot_id=None,
                historical_data_available=False,
                summary="Validation failed: input is not a CustomRuleDraft.",
            )

        payload = draft.payload
        cms_snap_id: str | None = None
        historical_available = True

        # 1. Check CMS repository (strictly read-only)
        if self._repository is not None and self._repository.is_loaded:
            snap = self._repository.snapshot
            cms_snap_id = snap.snapshot_id

            if payload.quarter not in snap.loaded_quarters:
                historical_available = False
                conflicts.append(
                    RuleConflictFinding(
                        conflict_type="MISSING_CMS_QUARTER_DATA",
                        severity="BLOCKER",
                        message=(
                            f"Official CMS rule data for quarter {payload.quarter!r} is not available "
                            f"in snapshot {snap.snapshot_id!r}. Missing historical data is NOT evidence "
                            "that this rule is valid or conflict-free."
                        ),
                        existing_rule_source="cms_repository",
                        existing_rule_ref=f"SNAPSHOT:{snap.snapshot_id}:{payload.quarter}",
                        details={"loaded_quarters": list(snap.loaded_quarters)},
                    )
                )
            else:
                q_start, q_end = snap.quarter_windows[payload.quarter]
                if payload.effective_date >= q_end or (
                    payload.deletion_date is not None and payload.deletion_date < q_start
                ):
                    warnings.append(
                        RuleConflictFinding(
                            conflict_type="DATE_OUTSIDE_RELEASE_WINDOW",
                            severity="WARNING",
                            message=(
                                f"Proposed rule dates [{payload.effective_date}, "
                                f"{payload.deletion_date or 'OPEN'}] fall outside quarter "
                                f"{payload.quarter} window [{q_start}, {q_end})."
                            ),
                            existing_rule_source="cms_repository",
                            existing_rule_ref=f"WINDOW:{payload.quarter}",
                        )
                    )

                if isinstance(payload, PTPCustomPayload):
                    self._check_cms_ptp(payload, exact_dups, conflicts, warnings)
                else:
                    self._check_cms_mue(payload, q_start, q_end, exact_dups, conflicts, warnings)

        # 2. Check existing custom rules and versions in SQLite store (strictly read-only)
        if self._store is not None:
            self._check_custom_store(
                draft,
                exact_dups,
                conflicts,
                warnings,
                exclude_rule_key=exclude_rule_key,
                exclude_version_id=exclude_version_id,
            )

        has_blockers = bool(
            schema_errors
            or exact_dups
            or any(f.severity == "BLOCKER" for f in conflicts)
        )
        if has_blockers:
            status: ValidationStatus = "INVALID"
            summary = (
                f"Validation failed: {len(schema_errors)} schema error(s), "
                f"{len(exact_dups)} exact duplicate(s), "
                f"{sum(1 for f in conflicts if f.severity == 'BLOCKER')} blocking conflict(s)."
            )
        elif warnings:
            status = "VALID_WITH_WARNINGS"
            summary = f"Validation passed with {len(warnings)} warning(s)."
        else:
            status = "VALID"
            summary = "Validation passed with no duplicates, conflicts, or warnings."

        return CustomRuleValidationResult(
            validation_status=status,
            is_valid=not has_blockers,
            schema_errors=tuple(schema_errors),
            exact_duplicates=tuple(exact_dups),
            conflicts=tuple(conflicts),
            warnings=tuple(warnings),
            checked_cms_snapshot_id=cms_snap_id,
            historical_data_available=historical_available,
            summary=summary,
        )

    def _check_cms_ptp(
        self,
        p: PTPCustomPayload,
        exact_dups: list[RuleConflictFinding],
        conflicts: list[RuleConflictFinding],
        warnings: list[RuleConflictFinding],
    ) -> None:
        assert self._repository is not None
        try:
            same_dir = self._repository.get_ptp_history(p.quarter, p.category, p.column_1, p.column_2)
        except KeyError:
            return

        for rule in same_dir:
            ref = f"PTP:{rule.quarter}:{rule.category}:{rule.column_1}:{rule.column_2}:{rule.effective_date or 'UNKNOWN'}:{rule.deletion_date or 'ACTIVE'}"
            if (
                rule.effective_date == p.effective_date
                and rule.deletion_date == p.deletion_date
                and rule.modifier_indicator == p.modifier_indicator
            ):
                exact_dups.append(
                    RuleConflictFinding(
                        conflict_type="EXACT_DUPLICATE_CMS",
                        severity="BLOCKER",
                        message=(
                            f"Exact duplicate of official CMS PTP rule ({p.column_1}, {p.column_2}) "
                            f"in {p.quarter}/{p.category} with modifier indicator {p.modifier_indicator}."
                        ),
                        existing_rule_source="cms_ptp",
                        existing_rule_ref=ref,
                        details={"source_filename": rule.source_filename, "source_sha256": rule.source_sha256},
                    )
                )
            elif date_spans_overlap(p.effective_date, p.deletion_date, rule.effective_date, rule.deletion_date):
                if rule.modifier_indicator != p.modifier_indicator:
                    conflicts.append(
                        RuleConflictFinding(
                            conflict_type="CONTRADICTORY_MODIFIER_INDICATOR_CMS",
                            severity="BLOCKER",
                            message=(
                                f"Conflicts with official CMS PTP rule ({p.column_1}, {p.column_2}) "
                                f"in {p.quarter}/{p.category}: CMS specifies modifier indicator "
                                f"{rule.modifier_indicator!r}, while draft proposes {p.modifier_indicator!r}."
                            ),
                            existing_rule_source="cms_ptp",
                            existing_rule_ref=ref,
                            details={
                                "cms_modifier_indicator": rule.modifier_indicator,
                                "proposed_modifier_indicator": p.modifier_indicator,
                                "cms_effective_date": rule.effective_date,
                                "cms_deletion_date": rule.deletion_date,
                            },
                        )
                    )
                else:
                    warnings.append(
                        RuleConflictFinding(
                            conflict_type="DATE_OVERLAP_CMS",
                            severity="WARNING",
                            message=(
                                f"Overlaps official CMS PTP rule ({p.column_1}, {p.column_2}) "
                                f"[{rule.effective_date}, {rule.deletion_date or 'ACTIVE'}] "
                                "with the same modifier indicator."
                            ),
                            existing_rule_source="cms_ptp",
                            existing_rule_ref=ref,
                        )
                    )

        # Check reversed pair orientation (WARNING only — never auto-reject!)
        rev_dir = self._repository.get_ptp_history(p.quarter, p.category, p.column_2, p.column_1)
        for rule in rev_dir:
            if date_spans_overlap(p.effective_date, p.deletion_date, rule.effective_date, rule.deletion_date):
                ref = f"PTP:{rule.quarter}:{rule.category}:{rule.column_1}:{rule.column_2}:{rule.effective_date or 'UNKNOWN'}:{rule.deletion_date or 'ACTIVE'}"
                warnings.append(
                    RuleConflictFinding(
                        conflict_type="REVERSED_PAIR_CMS",
                        severity="WARNING",
                        message=(
                            f"Reversed pair exists in official CMS PTP: CMS lists "
                            f"({rule.column_1}, {rule.column_2}) overlapping [{p.effective_date}, "
                            f"{p.deletion_date or 'ACTIVE'}], while draft proposes ({p.column_1}, {p.column_2})."
                        ),
                        existing_rule_source="cms_ptp",
                        existing_rule_ref=ref,
                        details={"cms_modifier_indicator": rule.modifier_indicator},
                    )
                )

    def _check_cms_mue(
        self,
        p: MUECustomPayload,
        q_start: str,
        q_end: str,
        exact_dups: list[RuleConflictFinding],
        conflicts: list[RuleConflictFinding],
        warnings: list[RuleConflictFinding],
    ) -> None:
        assert self._repository is not None
        try:
            rule = self._repository.get_mue_rule(p.quarter, p.category, p.procedure_code)
        except KeyError:
            return
        if rule is None:
            return

        # CMS MUE covers [effective_date, quarter_end_exclusive)
        cms_del_inc = None
        if q_end:
            from datetime import date, timedelta

            cms_del_inc = (date.fromisoformat(q_end) - timedelta(days=1)).isoformat()

        if not date_spans_overlap(p.effective_date, p.deletion_date, rule.effective_date, cms_del_inc):
            return

        ref = f"MUE:{rule.quarter}:{rule.category}:{rule.procedure_code}:MAI{rule.mai_code}"
        if rule.mue_value == p.mue_value and rule.mai_code == p.mai_code:
            exact_dups.append(
                RuleConflictFinding(
                    conflict_type="EXACT_DUPLICATE_CMS",
                    severity="BLOCKER",
                    message=(
                        f"Exact duplicate of official CMS MUE rule for {p.procedure_code} "
                        f"in {p.quarter}/{p.category}: MUE={rule.mue_value}, MAI={rule.mai_code}."
                    ),
                    existing_rule_source="cms_mue",
                    existing_rule_ref=ref,
                    details={"source_filename": rule.source_filename, "source_sha256": rule.source_sha256},
                )
            )
        else:
            conflicts.append(
                RuleConflictFinding(
                    conflict_type="CONTRADICTORY_MUE_RULE_CMS",
                    severity="BLOCKER",
                    message=(
                        f"Conflicts with official CMS MUE rule for {p.procedure_code} "
                        f"in {p.quarter}/{p.category}: CMS specifies MUE={rule.mue_value} "
                        f"(MAI {rule.mai_code}), while draft proposes MUE={p.mue_value} (MAI {p.mai_code})."
                    ),
                    existing_rule_source="cms_mue",
                    existing_rule_ref=ref,
                    details={
                        "cms_mue_value": rule.mue_value,
                        "cms_mai_code": rule.mai_code,
                        "proposed_mue_value": p.mue_value,
                        "proposed_mai_code": p.mai_code,
                    },
                )
            )

    def _check_custom_store(
        self,
        draft: CustomRuleDraft,
        exact_dups: list[RuleConflictFinding],
        conflicts: list[RuleConflictFinding],
        warnings: list[RuleConflictFinding],
        *,
        exclude_rule_key: str | None,
        exclude_version_id: str | None,
    ) -> None:
        assert self._store is not None
        p = draft.payload
        existing_rules = self._store.list_rules(
            rule_type=draft.rule_type,
            quarter=p.quarter,
            category=p.category,
        )

        # Inspect both current versions and historical versions of matching rules
        for cur in existing_rules:
            if exclude_rule_key is not None and cur.rule_key == exclude_rule_key:
                continue
            history = self._store.get_version_history(cur.rule_key)
            for ver in history:
                if exclude_version_id is not None and ver.version_id == exclude_version_id:
                    continue
                if ver.status in (CustomRuleStatus.REJECTED, CustomRuleStatus.ROLLED_BACK):
                    continue
                if isinstance(p, PTPCustomPayload) and isinstance(ver.payload, PTPCustomPayload):
                    self._compare_custom_ptp(p, ver, exact_dups, conflicts, warnings)
                elif isinstance(p, MUECustomPayload) and isinstance(ver.payload, MUECustomPayload):
                    self._compare_custom_mue(p, ver, exact_dups, conflicts)

    @staticmethod
    def _compare_custom_ptp(
        p: PTPCustomPayload,
        ver: CustomRuleVersionRecord,
        exact_dups: list[RuleConflictFinding],
        conflicts: list[RuleConflictFinding],
        warnings: list[RuleConflictFinding],
    ) -> None:
        ep = ver.payload
        assert isinstance(ep, PTPCustomPayload)
        ref = f"CUSTOM:{ver.rule_key}:{ver.version_id}:{ver.status.value}"

        if ep.column_1 == p.column_1 and ep.column_2 == p.column_2:
            if (
                ep.effective_date == p.effective_date
                and ep.deletion_date == p.deletion_date
                and ep.modifier_indicator == p.modifier_indicator
            ):
                exact_dups.append(
                    RuleConflictFinding(
                        conflict_type="EXACT_DUPLICATE_CUSTOM",
                        severity="BLOCKER",
                        message=(
                            f"Exact duplicate of existing custom PTP rule {ver.rule_key} "
                            f"(version {ver.version_id}, status {ver.status.value})."
                        ),
                        existing_rule_source="custom_store",
                        existing_rule_ref=ref,
                    )
                )
            elif date_spans_overlap(p.effective_date, p.deletion_date, ep.effective_date, ep.deletion_date):
                if ep.modifier_indicator != p.modifier_indicator:
                    conflicts.append(
                        RuleConflictFinding(
                            conflict_type="CONTRADICTORY_CUSTOM_RULE",
                            severity="BLOCKER",
                            message=(
                                f"Opposing modifier indicator against custom PTP rule {ver.rule_key} "
                                f"({ver.version_id}): existing={ep.modifier_indicator!r}, "
                                f"proposed={p.modifier_indicator!r}."
                            ),
                            existing_rule_source="custom_store",
                            existing_rule_ref=ref,
                        )
                    )
                else:
                    warnings.append(
                        RuleConflictFinding(
                            conflict_type="DATE_OVERLAP_CUSTOM",
                            severity="WARNING",
                            message=(
                                f"Overlaps custom PTP rule {ver.rule_key} ({ver.version_id}) "
                                f"date span [{ep.effective_date}, {ep.deletion_date or 'ACTIVE'}]."
                            ),
                            existing_rule_source="custom_store",
                            existing_rule_ref=ref,
                        )
                    )
        elif ep.column_1 == p.column_2 and ep.column_2 == p.column_1:
            if date_spans_overlap(p.effective_date, p.deletion_date, ep.effective_date, ep.deletion_date):
                warnings.append(
                    RuleConflictFinding(
                        conflict_type="REVERSED_PAIR_CUSTOM",
                        severity="WARNING",
                        message=(
                            f"Reversed pair overlaps custom PTP rule {ver.rule_key} ({ver.version_id}): "
                            f"existing ({ep.column_1}, {ep.column_2}) vs proposed ({p.column_1}, {p.column_2})."
                        ),
                        existing_rule_source="custom_store",
                        existing_rule_ref=ref,
                    )
                )

    @staticmethod
    def _compare_custom_mue(
        p: MUECustomPayload,
        ver: CustomRuleVersionRecord,
        exact_dups: list[RuleConflictFinding],
        conflicts: list[RuleConflictFinding],
    ) -> None:
        ep = ver.payload
        assert isinstance(ep, MUECustomPayload)
        if ep.procedure_code != p.procedure_code:
            return
        if not date_spans_overlap(p.effective_date, p.deletion_date, ep.effective_date, ep.deletion_date):
            return

        ref = f"CUSTOM:{ver.rule_key}:{ver.version_id}:{ver.status.value}"
        if (
            ep.effective_date == p.effective_date
            and ep.deletion_date == p.deletion_date
            and ep.mue_value == p.mue_value
            and ep.mai_code == p.mai_code
        ):
            exact_dups.append(
                RuleConflictFinding(
                    conflict_type="EXACT_DUPLICATE_CUSTOM",
                    severity="BLOCKER",
                    message=(
                        f"Exact duplicate of existing custom MUE rule {ver.rule_key} "
                        f"(version {ver.version_id}, status {ver.status.value})."
                    ),
                    existing_rule_source="custom_store",
                    existing_rule_ref=ref,
                )
            )
        elif ep.mue_value != p.mue_value or ep.mai_code != p.mai_code:
            conflicts.append(
                RuleConflictFinding(
                    conflict_type="CONTRADICTORY_CUSTOM_RULE",
                    severity="BLOCKER",
                    message=(
                        f"Conflicts with existing custom MUE rule {ver.rule_key} ({ver.version_id}): "
                        f"existing MUE={ep.mue_value}/MAI={ep.mai_code}, "
                        f"proposed MUE={p.mue_value}/MAI={p.mai_code}."
                    ),
                    existing_rule_source="custom_store",
                    existing_rule_ref=ref,
                )
            )
