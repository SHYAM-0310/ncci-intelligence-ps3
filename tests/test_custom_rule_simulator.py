"""Tests for Stage 10D read-only CustomRuleSimulator."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.models.claim_schema import CanonicalClaimLine
from backend.models.custom_rule_models import (
    CUSTOM_RULE_PROVENANCE,
    CustomRuleDraft,
    CustomRuleType,
    MUECustomPayload,
    PTPCustomPayload,
)
from backend.services.claim_pipeline import ClaimProcessingPipeline
from backend.services.custom_rule_simulator import CustomRuleSimulator
from backend.services.custom_rule_store import CustomRuleStore
from backend.services.custom_rule_validator import CustomRuleValidator
from backend.services.explanation_builder import ExplanationBuilder
from backend.services.mue_evaluator import MUEEvaluator
from backend.services.ptp_evaluator import PTPEvaluator
from backend.services.quarter_resolver import QuarterResolver
from backend.services.rule_repository import RuleRepository


@pytest.fixture(scope="module")
def real_env() -> tuple[RuleRepository, ClaimProcessingPipeline]:
    repo = RuleRepository()
    repo.load_all()
    pipeline = ClaimProcessingPipeline(
        repository=repo,
        quarter_resolver=QuarterResolver(repo),
        ptp_evaluator=PTPEvaluator(repo),
        mue_evaluator=MUEEvaluator(repo),
        explanation_builder=ExplanationBuilder(),
    )
    return repo, pipeline


def _line(
    cid: str,
    lid: str,
    code: str,
    *,
    units: int | None = 1,
    dos: str = "2027-01-15",
    mod1: str | None = None,
) -> CanonicalClaimLine:
    return CanonicalClaimLine(
        claim_id=cid,
        claim_line_id=lid,
        beneficiary_id="B1",
        provider_id="P1",
        date_of_service=dos,
        procedure_code=code,
        claim_type="carrier",
        source_dataset="sim_test",
        units=units,
        modifier_1=mod1,
    )


def _ptp(c1: str, c2: str, mod: str = "0") -> CustomRuleDraft:
    return CustomRuleDraft(
        rule_type=CustomRuleType.PTP_CUSTOM,
        payload=PTPCustomPayload(
            column_1=c1, column_2=c2, modifier_indicator=mod,
            category="practitioner", quarter="2027_Q1",
            effective_date="2027-01-01", rationale="Custom PTP sim test",
        ),
        author="sim_user",
    )


def _mue(code: str, val: int, mai: int = 1) -> CustomRuleDraft:
    return CustomRuleDraft(
        rule_type=CustomRuleType.MUE_CUSTOM,
        payload=MUECustomPayload(
            procedure_code=code, mue_value=val, mai_code=mai,
            category="practitioner", quarter="2027_Q1",
            effective_date="2027-01-01", deletion_date="2027-03-31",
            rationale="Custom MUE sim test",
        ),
        author="sim_user",
    )


@pytest.mark.licensed_data
def test_ptp_mue_no_impact_and_cms_unchanged(real_env: tuple[RuleRepository, ClaimProcessingPipeline]) -> None:
    repo, pipeline = real_env
    sim = CustomRuleSimulator(pipeline, validator=CustomRuleValidator(repository=repo))

    claims = [
        [_line("C-CMS", "L1", "49592"), _line("C-CMS", "L2", "49591")],     # CMS conflict already
        [_line("C-NEW", "L1", "Z1001"), _line("C-NEW", "L2", "Z1002")],     # Custom PTP hits here
        [_line("C-CLN", "L1", "99213", units=1)],                            # Unaffected clean
    ]

    # 1. No-impact rule
    r_none = sim.simulate(_ptp("Z8888", "Z9999"), claims, "practitioner")
    assert r_none.affected_claims == 0
    assert r_none.newly_detected_edits == 0
    assert r_none.unchanged_edits == 1  # C-CMS stays unchanged!

    # 2. Custom PTP detects new conflict without disturbing CMS edit count
    r_ptp = sim.simulate(_ptp("Z1001", "Z1002", "0"), claims, "practitioner")
    assert r_ptp.claims_evaluated == 3
    assert r_ptp.affected_claims == 1
    assert r_ptp.newly_detected_edits == 1
    assert r_ptp.unchanged_edits == 1
    assert r_ptp.changed_outcomes == 1
    assert r_ptp.per_claim_summaries[1]["proposed_status"] == "EDITS_DETECTED"
    assert r_ptp.per_claim_summaries[1]["custom_findings"][0]["provenance"] == CUSTOM_RULE_PROVENANCE

    # 3. Deterministic repeat simulation produces equivalent counters
    r_ptp_2 = sim.simulate(_ptp("Z1001", "Z1002", "0"), claims, "practitioner")
    assert r_ptp_2.newly_detected_edits == r_ptp.newly_detected_edits
    assert r_ptp_2.unchanged_edits == r_ptp.unchanged_edits
    assert r_ptp_2.baseline_counts == r_ptp.baseline_counts
    assert r_ptp_2.proposed_counts == r_ptp.proposed_counts

    # 4. Custom MUE detects missing units as unresolved & high units as violation
    mue_claims = [
        [_line("M-HIT", "L1", "Z7001", units=3)],
        [_line("M-MISS", "L1", "Z7001", units=None)],
        [_line("M-HIST", "L1", "Z7001", units=5, dos="2009-06-15")],
    ]
    r_mue = sim.simulate(_mue("Z7001", val=2, mai=1), mue_claims, "practitioner")
    assert r_mue.newly_detected_edits == 1
    assert r_mue.newly_unresolved_evaluations == 1
    assert r_mue.failed_claims == 1  # historical DOS isolated cleanly


@pytest.mark.licensed_data
def test_duplicate_rule_rejected_and_store_unchanged(
    real_env: tuple[RuleRepository, ClaimProcessingPipeline], tmp_path: Path
) -> None:
    repo, pipeline = real_env
    store = CustomRuleStore(tmp_path / "sim_store.db")
    rec = store.create_rule(_ptp("Z1111", "Z2222"), rule_key="CR-S1", version_id="VER-S1")
    audit_len = len(store.get_audit_history("CR-S1"))

    sim = CustomRuleSimulator(pipeline, validator=CustomRuleValidator(repository=repo, store=store))

    # Simulating an exact CMS duplicate is rejected cleanly
    with pytest.raises(ValueError, match="Cannot simulate invalid"):
        sim.simulate(_ptp("49592", "49591", "0"), [[_line("C1", "L1", "49592")]], "practitioner")

    # Simulating the stored record itself (excluded by key/version) succeeds without mutating store
    rep = sim.simulate(rec, [[_line("C1", "L1", "Z1111"), _line("C1", "L2", "Z2222")]], "practitioner")
    assert rep.newly_detected_edits == 1
    assert len(store.get_version_history("CR-S1")) == 1
    assert len(store.get_audit_history("CR-S1")) == audit_len
