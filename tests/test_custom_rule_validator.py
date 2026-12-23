"""Unit & CMS integration tests for Stage 10C CustomRuleValidator."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.models.custom_rule_models import (
    CustomRuleDraft,
    CustomRuleType,
    MUECustomPayload,
    PTPCustomPayload,
)
from backend.services.custom_rule_store import CustomRuleStore
from backend.services.custom_rule_validator import CustomRuleValidator, date_spans_overlap
from backend.services.rule_repository import RuleRepository


@pytest.fixture(scope="module")
def real_repo() -> RuleRepository:
    repo = RuleRepository()
    repo.load_all()
    return repo


def _ptp(
    c1: str,
    c2: str,
    mod_ind: str = "0",
    *,
    quarter: str = "2027_Q1",
    category: str = "practitioner",
    eff: str = "2027-01-01",
    dele: str | None = None,
) -> CustomRuleDraft:
    return CustomRuleDraft(
        rule_type=CustomRuleType.PTP_CUSTOM,
        payload=PTPCustomPayload(
            column_1=c1,
            column_2=c2,
            modifier_indicator=mod_ind,
            category=category,
            quarter=quarter,
            effective_date=eff,
            deletion_date=dele,
            rationale="Validator test PTP",
        ),
        author="validator_tester",
    )


def _mue(
    code: str,
    val: int,
    mai: int,
    *,
    quarter: str = "2027_Q1",
    category: str = "practitioner",
    eff: str = "2027-01-01",
    dele: str | None = "2027-03-31",
) -> CustomRuleDraft:
    return CustomRuleDraft(
        rule_type=CustomRuleType.MUE_CUSTOM,
        payload=MUECustomPayload(
            procedure_code=code,
            mue_value=val,
            mai_code=mai,
            category=category,
            quarter=quarter,
            effective_date=eff,
            deletion_date=dele,
            rationale="Validator test MUE",
        ),
        author="validator_tester",
    )


def test_date_span_overlap_inclusive_bounds() -> None:
    assert date_spans_overlap("2027-01-01", "2027-01-31", "2027-01-31", "2027-02-28") is True
    assert date_spans_overlap("2027-01-01", "2027-01-31", "2027-02-01", "2027-02-28") is False
    assert date_spans_overlap("2027-01-01", None, "2027-06-01", "2027-12-31") is True
    assert date_spans_overlap("2027-01-01", "2027-03-31", "2027-04-01", None) is False


@pytest.mark.licensed_data
def test_cms_duplicates_conflicts_and_reversed_pair_warning(real_repo: RuleRepository) -> None:
    validator = CustomRuleValidator(repository=real_repo)

    # Exact duplicate of real CMS PTP ('49592', '49591', eff 2027-01-01, active, mod=0)
    r_dup = validator.validate(_ptp("49592", "49591", "0", eff="2027-01-01", dele=None))
    assert r_dup.is_valid is False
    assert any(f.conflict_type == "EXACT_DUPLICATE_CMS" for f in r_dup.exact_duplicates)

    # Opposing modifier indicator (CMS has '0', draft proposes '1') -> BLOCKER conflict
    r_opp = validator.validate(_ptp("49592", "49591", "1", eff="2027-01-01", dele=None))
    assert r_opp.is_valid is False
    assert any(f.conflict_type == "CONTRADICTORY_MODIFIER_INDICATOR_CMS" for f in r_opp.conflicts)

    # Reversed orientation ('49591', '49592') in 2027_Q1 -> WARNING only (not auto-rejected!)
    r_rev = validator.validate(_ptp("49591", "49592", "0", eff="2027-01-01", dele=None))
    assert r_rev.is_valid is True
    assert r_rev.validation_status == "VALID_WITH_WARNINGS"
    assert any(f.conflict_type == "REVERSED_PAIR_CMS" for f in r_rev.warnings)

    # Valid brand-new custom rule (no CMS conflict)
    r_clean = validator.validate(_ptp("Z0001", "Z0002", "0", eff="2027-01-01", dele=None))
    assert r_clean.is_valid is True and r_clean.validation_status == "VALID"


@pytest.mark.licensed_data
def test_cms_mue_duplicate_and_conflict(real_repo: RuleRepository) -> None:
    validator = CustomRuleValidator(repository=real_repo)

    # Exact duplicate of CMS 99486 (MUE 4, MAI 1) in 2027_Q1 practitioner
    r_dup = validator.validate(_mue("99486", 4, 1))
    assert r_dup.is_valid is False
    assert any(f.conflict_type == "EXACT_DUPLICATE_CMS" for f in r_dup.exact_duplicates)

    # Conflicting limit (CMS 4 vs draft 2) -> BLOCKER
    r_conf = validator.validate(_mue("99486", 2, 1))
    assert r_conf.is_valid is False
    assert any(f.conflict_type == "CONTRADICTORY_MUE_RULE_CMS" for f in r_conf.conflicts)


@pytest.mark.licensed_data
def test_missing_historical_quarter_rejected_as_blocker(real_repo: RuleRepository) -> None:
    validator = CustomRuleValidator(repository=real_repo)
    r_hist = validator.validate(_mue("99486", 4, 1, quarter="2009_Q2", eff="2009-04-01", dele="2009-06-30"))
    assert r_hist.is_valid is False
    assert r_hist.historical_data_available is False
    assert any(f.conflict_type == "MISSING_CMS_QUARTER_DATA" for f in r_hist.conflicts)


@pytest.mark.licensed_data
def test_custom_store_duplicates_conflicts_and_non_overlapping_dates(
    real_repo: RuleRepository, tmp_path: Path
) -> None:
    store = CustomRuleStore(tmp_path / "val_store.db")
    store.create_rule(
        _ptp("Z1000", "Z2000", "0", eff="2027-01-01", dele="2027-01-31"),
        rule_key="CR-VAL-1",
        version_id="VER-VAL-1",
    )
    audit_before = len(store.get_audit_history("CR-VAL-1"))
    validator = CustomRuleValidator(repository=real_repo, store=store)

    # Exact duplicate against SQLite store
    r_dup = validator.validate(_ptp("Z1000", "Z2000", "0", eff="2027-01-01", dele="2027-01-31"))
    assert r_dup.is_valid is False
    assert any(f.conflict_type == "EXACT_DUPLICATE_CUSTOM" for f in r_dup.exact_duplicates)

    # Opposing mod indicator overlapping date
    r_opp = validator.validate(_ptp("Z1000", "Z2000", "1", eff="2027-01-15", dele="2027-02-15"))
    assert r_opp.is_valid is False
    assert any(f.conflict_type == "CONTRADICTORY_CUSTOM_RULE" for f in r_opp.conflicts)

    # Non-overlapping span passes cleanly
    r_ok = validator.validate(_ptp("Z1000", "Z2000", "1", eff="2027-02-01", dele="2027-03-31"))
    assert r_ok.is_valid is True and r_ok.validation_status == "VALID"

    # Reversed custom pair -> warning only
    r_rev = validator.validate(_ptp("Z2000", "Z1000", "0", eff="2027-01-10", dele="2027-01-20"))
    assert r_rev.is_valid is True and r_rev.validation_status == "VALID_WITH_WARNINGS"
    assert any(f.conflict_type == "REVERSED_PAIR_CUSTOM" for f in r_rev.warnings)

    # Store and audit history remain completely unmodified
    assert len(store.get_version_history("CR-VAL-1")) == 1
    assert len(store.get_audit_history("CR-VAL-1")) == audit_before
