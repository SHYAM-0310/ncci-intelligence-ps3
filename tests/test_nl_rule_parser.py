"""Unit tests for Stage 10C deterministic plain-language NLRuleParser."""

from __future__ import annotations

import pytest

from backend.models.custom_rule_models import CustomRuleType, MUECustomPayload, PTPCustomPayload
from backend.services.nl_rule_parser import NLRuleParser


@pytest.fixture
def parser() -> NLRuleParser:
    return NLRuleParser()


def test_parse_valid_ptp_templates(parser: NLRuleParser) -> None:
    texts = [
        "Do not allow procedure 12345 with procedure 67890 in practitioner for 2027 Q1 modifier indicator 0 effective 2027-01-01",
        "Procedure 12345 cannot be billed with procedure 67890 in hospital for 2027_Q1 mod 1 effective 2027-01-01 through 2027-03-31",
        "Block procedure 0008U when billed with procedure 0531U in practitioner for Q1 2027 modifier indicator 1 effective 2027-01-01",
    ]
    for txt in texts:
        res = parser.parse(txt, author="tester")
        assert res.status == "PARSED", res.explanation
        assert res.rule_type is CustomRuleType.PTP_CUSTOM
        assert res.draft is not None
        assert isinstance(res.draft.payload, PTPCustomPayload)

    last = parser.parse(texts[1])
    assert isinstance(last.draft.payload, PTPCustomPayload)  # type: ignore[union-attr]
    assert last.draft.payload.deletion_date == "2027-03-31"
    assert last.draft.payload.modifier_indicator == "1"


def test_parse_valid_mue_templates(parser: NLRuleParser) -> None:
    r1 = parser.parse("Limit procedure 99486 to 4 units MAI 1 in practitioner for 2027 Q1 effective 2027-01-01")
    assert r1.status == "PARSED"
    assert isinstance(r1.draft.payload, MUECustomPayload)  # type: ignore[union-attr]
    assert r1.draft.payload.mue_value == 4 and r1.draft.payload.mai_code == 1

    r2 = parser.parse("Procedure L6034 has a maximum of 5 units per day MAI 3 in dme for 2027_Q1 effective 2027-01-01")
    assert r2.status == "PARSED"
    assert isinstance(r2.draft.payload, MUECustomPayload)  # type: ignore[union-attr]
    assert r2.draft.payload.category == "dme" and r2.draft.payload.mai_code == 3


def test_no_fabricated_defaults_when_fields_missing(parser: NLRuleParser) -> None:
    res = parser.parse("Do not allow procedure 12345 with procedure 67890.")
    assert res.status == "NEEDS_CLARIFICATION"
    assert res.draft is None
    assert res.extracted_fields["column_1"] == "12345"
    assert res.extracted_fields["column_2"] == "67890"
    assert set(res.missing_fields) == {"modifier_indicator", "category", "quarter", "effective_date"}

    mue = parser.parse("Limit procedure 12345 to 4 units.")
    assert mue.status == "NEEDS_CLARIFICATION"
    assert mue.draft is None
    assert mue.extracted_fields["procedure_code"] == "12345"
    assert mue.extracted_fields["mue_value"] == 4
    assert set(mue.missing_fields) == {"mai_code", "category", "quarter", "effective_date"}


def test_ambiguous_instructions_return_needs_clarification(parser: NLRuleParser) -> None:
    assert parser.parse("Limit this procedure to a few units.").status == "NEEDS_CLARIFICATION"
    assert parser.parse("Block these two procedures.").status == "NEEDS_CLARIFICATION"
    r_q = parser.parse("Apply this rule from next quarter.")
    assert r_q.status == "NEEDS_CLARIFICATION" and any("next quarter" in a for a in r_q.ambiguities)
    r_dir = parser.parse("Do not allow 12345 and 67890 together.")
    assert r_dir.status == "NEEDS_CLARIFICATION"
    assert any("ambiguous" in a.lower() for a in r_dir.ambiguities)


def test_invalid_values_and_unsupported_inputs(parser: NLRuleParser) -> None:
    # Invalid negative units fails validation -> NEEDS_CLARIFICATION
    r_neg = parser.parse("Limit procedure 99486 to -2 units MAI 1 in practitioner for 2027 Q1 effective 2027-01-01")
    assert r_neg.status == "NEEDS_CLARIFICATION" and r_neg.draft is None

    # Invalid DME PTP fails validation -> NEEDS_CLARIFICATION
    r_dme_ptp = parser.parse("Block procedure 12345 with 67890 in dme for 2027 Q1 mod 0 effective 2027-01-01")
    assert r_dme_ptp.status == "NEEDS_CLARIFICATION" and r_dme_ptp.draft is None

    # Executable / SQL / empty / gibberish -> UNSUPPORTED
    assert parser.parse("").status == "UNSUPPORTED"
    assert parser.parse(None).status == "UNSUPPORTED"
    assert parser.parse("DROP TABLE custom_rules;").status == "UNSUPPORTED"
    assert parser.parse("eval('1+1')").status == "UNSUPPORTED"
    assert parser.parse("Hello world, nice weather today.").status == "UNSUPPORTED"
