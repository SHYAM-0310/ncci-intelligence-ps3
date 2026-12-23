"""Deterministic, template-based plain-language rule parser (Stage 10C).

Safety guarantees:
- Pure Python standard library (zero LLM, external API, eval, exec, or SQL).
- Extracts ONLY information explicitly stated in user text; never fabricates
  missing quarter, category, effective date, MAI code, or modifier indicator.
- Ambiguous instructions return `NEEDS_CLARIFICATION` with exact missing fields.
- Unsupported or unsafe instructions return `UNSUPPORTED`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from backend.models.custom_rule_models import (
    CustomRuleDraft,
    CustomRuleType,
    MUECustomPayload,
    PTPCustomPayload,
)

ParseStatus = Literal["PARSED", "NEEDS_CLARIFICATION", "UNSUPPORTED"]

_MAX_INPUT_LEN = 4000

# Reject obviously unsafe / executable payloads
_UNSAFE_PATTERN = re.compile(
    r"\b(?:eval|exec|__import__|import|subprocess|os\.system|drop\s+table|delete\s+from|insert\s+into|update\s+\w+\s+set|select\s+.+\s+from)\b",
    re.IGNORECASE,
)

# Clear ordered PTP patterns
_PTP_ORDERED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:do\s+not\s+allow|disallow|block|prohibit)\s+(?:procedure|code|cpt|hcpcs)?\s*([A-Za-z0-9]{4,7})\s+"
        r"(?:when\s+billed\s+)?with\s+(?:procedure|code|cpt|hcpcs)?\s*([A-Za-z0-9]{4,7})\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:procedure|code|cpt|hcpcs)?\s*([A-Za-z0-9]{4,7})\s+cannot\s+be\s+billed\s+with\s+"
        r"(?:procedure|code|cpt|hcpcs)?\s*([A-Za-z0-9]{4,7})\b",
        re.IGNORECASE,
    ),
)

# Ambiguous unordered PTP pattern ("do not allow 12345 and 67890 together")
_PTP_UNORDERED_PATTERN = re.compile(
    r"\b(?:do\s+not\s+allow|block|prohibit|disallow)\s+(?:procedure|code|cpt|hcpcs)?\s*([A-Za-z0-9]{4,7})\s+"
    r"and\s+(?:procedure|code|cpt|hcpcs)?\s*([A-Za-z0-9]{4,7})\s+together\b",
    re.IGNORECASE,
)

# Vague PTP phrasing missing codes
_PTP_VAGUE_PATTERN = re.compile(
    r"\b(?:block|disallow|do\s+not\s+allow|prohibit)\s+(?:these\s+two\s+procedures|two\s+procedures|those\s+codes)\b",
    re.IGNORECASE,
)

# Clear MUE patterns
_MUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\blimit\s+(?:procedure|code|cpt|hcpcs)?\s*([A-Za-z0-9]{4,7})\s+to\s+(-?\d+)\s+units?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:procedure|code|cpt|hcpcs)?\s*([A-Za-z0-9]{4,7})\s+has\s+a\s+(?:maximum|max)\s+of\s+(-?\d+)\s+units?(?:\s+per\s+(?:day|line))?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:maximum|max)\s+of\s+(-?\d+)\s+units?\s+for\s+(?:procedure|code|cpt|hcpcs)?\s*([A-Za-z0-9]{4,7})\b",
        re.IGNORECASE,
    ),
)

# Vague MUE phrasing ("limit this procedure to a few units")
_MUE_VAGUE_PATTERN = re.compile(
    r"\b(?:limit|maximum|max)\b.*\b(?:a\s+few|some|several|this\s+procedure|few)\s*(?:units?|times?)?\b",
    re.IGNORECASE,
)

# Optional explicit field extractors (never invent defaults when absent)
_MOD_IND_RE = re.compile(
    r"\b(?:modifier\s+indicator|mod\s+ind|mod)\s*[:=]?\s*([0-9])\b",
    re.IGNORECASE,
)
_MAI_RE = re.compile(r"\bMAI\s*[:=]?\s*([0-9])\b", re.IGNORECASE)
_CATEGORY_RE = re.compile(
    r"\b(?:outpatient\s+hospital|hospital|practitioner|dme)\b",
    re.IGNORECASE,
)
_QUARTER_RE = re.compile(
    r"\b(\d{4})[_\s]+Q([1-4])\b|\bQ([1-4])[_\s]+(\d{4})\b",
    re.IGNORECASE,
)
_VAGUE_QUARTER_RE = re.compile(
    r"\b(?:next|this|current|last|previous)\s+quarter\b",
    re.IGNORECASE,
)
_EFF_DATE_RE = re.compile(
    r"\b(?:effective(?:\s+date)?|starting|from)\s*[:=]?\s*(\d{4}-\d{2}-\d{2})\b",
    re.IGNORECASE,
)
_DEL_DATE_RE = re.compile(
    r"\b(?:deletion(?:\s+date)?|deleted|through|until|ending|to)\s*[:=]?\s*(\d{4}-\d{2}-\d{2})\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class NLParseResult:
    """Immutable structured result returned by NLRuleParser."""

    status: ParseStatus
    rule_type: CustomRuleType | None
    extracted_fields: dict[str, Any] = field(default_factory=dict)
    missing_fields: tuple[str, ...] = ()
    ambiguities: tuple[str, ...] = ()
    explanation: str = ""
    draft: CustomRuleDraft | None = None
    raw_text: str = ""
    confidence: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "rule_type": self.rule_type.value if self.rule_type else None,
            "extracted_fields": dict(self.extracted_fields),
            "missing_fields": list(self.missing_fields),
            "ambiguities": list(self.ambiguities),
            "explanation": self.explanation,
            "has_draft": self.draft is not None,
            "confidence": self.confidence,
        }


def _extract_common_metadata(text: str) -> tuple[dict[str, Any], list[str]]:
    fields: dict[str, Any] = {}
    ambiguities: list[str] = []

    cat_match = _CATEGORY_RE.search(text)
    if cat_match:
        raw_cat = cat_match.group(0).lower()
        if "hospital" in raw_cat:
            fields["category"] = "hospital"
        elif "practitioner" in raw_cat:
            fields["category"] = "practitioner"
        elif "dme" in raw_cat:
            fields["category"] = "dme"

    q_match = _QUARTER_RE.search(text)
    if q_match:
        if q_match.group(1) and q_match.group(2):
            fields["quarter"] = f"{q_match.group(1)}_Q{q_match.group(2)}"
        else:
            fields["quarter"] = f"{q_match.group(4)}_Q{q_match.group(3)}"
    elif _VAGUE_QUARTER_RE.search(text):
        ambiguities.append(
            "Relative quarter phrasing detected (e.g., 'next quarter'); specify an explicit quarter such as '2027_Q1'."
        )

    eff_match = _EFF_DATE_RE.search(text)
    if eff_match:
        fields["effective_date"] = eff_match.group(1)

    del_match = _DEL_DATE_RE.search(text)
    if del_match:
        fields["deletion_date"] = del_match.group(1)

    return fields, ambiguities


class NLRuleParser:
    """Deterministic template-based parser converting plain English into typed drafts."""

    def parse(self, text: Any, *, author: str = "nl_parser_user") -> NLParseResult:
        if not isinstance(text, str) or not text.strip():
            return NLParseResult(
                status="UNSUPPORTED",
                rule_type=None,
                explanation="Instruction must be a non-empty plain-language string.",
                raw_text="" if not isinstance(text, str) else text,
                confidence=0.0,
            )

        cleaned = " ".join(text.strip().split())
        if len(cleaned) > _MAX_INPUT_LEN:
            return NLParseResult(
                status="UNSUPPORTED",
                rule_type=None,
                explanation=f"Instruction exceeds maximum length of {_MAX_INPUT_LEN} characters.",
                raw_text=cleaned[:200],
                confidence=0.0,
            )

        if _UNSAFE_PATTERN.search(cleaned):
            return NLParseResult(
                status="UNSUPPORTED",
                rule_type=None,
                explanation="Executable code, imports, or SQL statements are not permitted in rule instructions.",
                raw_text=cleaned,
                confidence=0.0,
            )

        common, ambiguities = _extract_common_metadata(cleaned)

        # 1. Check clear ordered PTP patterns
        for pat in _PTP_ORDERED_PATTERNS:
            m = pat.search(cleaned)
            if m:
                c1, c2 = m.group(1).upper(), m.group(2).upper()
                fields: dict[str, Any] = {
                    **common,
                    "column_1": c1,
                    "column_2": c2,
                }
                mod_m = _MOD_IND_RE.search(cleaned)
                if mod_m:
                    fields["modifier_indicator"] = mod_m.group(1)
                return self._finalize_ptp(fields, ambiguities, cleaned, author)

        # 2. Check ambiguous unordered PTP ("do not allow 12345 and 67890 together")
        mu = _PTP_UNORDERED_PATTERN.search(cleaned)
        if mu:
            c1, c2 = mu.group(1).upper(), mu.group(2).upper()
            fields = {**common, "column_1_candidate": c1, "column_2_candidate": c2}
            ambiguities.append(
                f"Direction between {c1} and {c2} is ambiguous. Specify which code is Column 1 "
                "and which is Column 2 (e.g., 'Do not allow procedure 12345 with procedure 67890')."
            )
            missing = tuple(
                k for k in ("column_1", "column_2", "modifier_indicator", "category", "quarter", "effective_date")
                if k not in fields
            )
            return NLParseResult(
                status="NEEDS_CLARIFICATION",
                rule_type=CustomRuleType.PTP_CUSTOM,
                extracted_fields=fields,
                missing_fields=missing,
                ambiguities=tuple(ambiguities),
                explanation=" ".join(ambiguities),
                raw_text=cleaned,
                confidence=0.4,
            )

        # 3. Check vague PTP missing codes
        if _PTP_VAGUE_PATTERN.search(cleaned):
            ambiguities.append("Procedure codes were not specified for the PTP rule.")
            return NLParseResult(
                status="NEEDS_CLARIFICATION",
                rule_type=CustomRuleType.PTP_CUSTOM,
                extracted_fields=common,
                missing_fields=("column_1", "column_2", "modifier_indicator", "category", "quarter", "effective_date"),
                ambiguities=tuple(ambiguities),
                explanation="Cannot build a PTP rule without explicit Column 1 and Column 2 procedure codes.",
                raw_text=cleaned,
                confidence=0.1,
            )

        # 4. Check clear MUE patterns
        for idx, pat in enumerate(_MUE_PATTERNS):
            m = pat.search(cleaned)
            if m:
                if idx == 2:
                    raw_units, raw_code = m.group(1), m.group(2)
                else:
                    raw_code, raw_units = m.group(1), m.group(2)
                fields = {
                    **common,
                    "procedure_code": raw_code.upper(),
                    "mue_value": int(raw_units),
                }
                mai_m = _MAI_RE.search(cleaned)
                if mai_m:
                    fields["mai_code"] = int(mai_m.group(1))
                return self._finalize_mue(fields, ambiguities, cleaned, author)

        # 5. Check vague MUE phrasing ("limit this procedure to a few units")
        if _MUE_VAGUE_PATTERN.search(cleaned):
            ambiguities.append(
                "MUE instruction is missing an explicit procedure code and/or numeric unit limit."
            )
            missing = tuple(
                k for k in ("procedure_code", "mue_value", "mai_code", "category", "quarter", "effective_date")
                if k not in common
            )
            return NLParseResult(
                status="NEEDS_CLARIFICATION",
                rule_type=CustomRuleType.MUE_CUSTOM,
                extracted_fields=common,
                missing_fields=missing,
                ambiguities=tuple(ambiguities),
                explanation=" ".join(ambiguities),
                raw_text=cleaned,
                confidence=0.15,
            )

        # 6. Check if instruction mentions a relative quarter only
        if ambiguities:
            return NLParseResult(
                status="NEEDS_CLARIFICATION",
                rule_type=None,
                extracted_fields=common,
                missing_fields=("rule_type", "procedure_code", "quarter", "category", "effective_date"),
                ambiguities=tuple(ambiguities),
                explanation=" ".join(ambiguities),
                raw_text=cleaned,
                confidence=0.1,
            )

        return NLParseResult(
            status="UNSUPPORTED",
            rule_type=None,
            extracted_fields=common,
            explanation=(
                "Instruction did not match any supported PTP or MUE template. Use explicit forms such as "
                "'Do not allow procedure 12345 with procedure 67890' or 'Limit procedure 12345 to 4 units'."
            ),
            raw_text=cleaned,
            confidence=0.0,
        )

    def _finalize_ptp(
        self,
        fields: dict[str, Any],
        ambiguities: list[str],
        cleaned: str,
        author: str,
    ) -> NLParseResult:
        required = ("column_1", "column_2", "modifier_indicator", "category", "quarter", "effective_date")
        missing = [k for k in required if k not in fields]
        if missing or ambiguities:
            parts: list[str] = []
            if missing:
                parts.append(f"Missing required PTP field(s): {', '.join(missing)}.")
            parts.extend(ambiguities)
            return NLParseResult(
                status="NEEDS_CLARIFICATION",
                rule_type=CustomRuleType.PTP_CUSTOM,
                extracted_fields=fields,
                missing_fields=tuple(missing),
                ambiguities=tuple(ambiguities),
                explanation=" ".join(parts),
                raw_text=cleaned,
                confidence=0.6 if not ambiguities else 0.4,
            )

        try:
            payload = PTPCustomPayload(
                column_1=fields["column_1"],
                column_2=fields["column_2"],
                modifier_indicator=fields["modifier_indicator"],
                category=fields["category"],
                quarter=fields["quarter"],
                effective_date=fields["effective_date"],
                deletion_date=fields.get("deletion_date"),
                rationale=f"Parsed from plain-language instruction: {cleaned[:200]}",
            )
            draft = CustomRuleDraft(
                rule_type=CustomRuleType.PTP_CUSTOM,
                payload=payload,
                author=author,
                plain_language_text=cleaned,
                change_note="Parsed via deterministic NLRuleParser",
            )
        except ValueError as exc:
            return NLParseResult(
                status="NEEDS_CLARIFICATION",
                rule_type=CustomRuleType.PTP_CUSTOM,
                extracted_fields=fields,
                ambiguities=(str(exc),),
                explanation=f"Extracted PTP fields failed validation: {exc}",
                raw_text=cleaned,
                confidence=0.5,
            )

        return NLParseResult(
            status="PARSED",
            rule_type=CustomRuleType.PTP_CUSTOM,
            extracted_fields=fields,
            explanation="Successfully parsed structured PTP custom-rule draft.",
            draft=draft,
            raw_text=cleaned,
            confidence=0.95,
        )

    def _finalize_mue(
        self,
        fields: dict[str, Any],
        ambiguities: list[str],
        cleaned: str,
        author: str,
    ) -> NLParseResult:
        required = ("procedure_code", "mue_value", "mai_code", "category", "quarter", "effective_date")
        missing = [k for k in required if k not in fields]
        if missing or ambiguities:
            parts: list[str] = []
            if missing:
                parts.append(f"Missing required MUE field(s): {', '.join(missing)}.")
            parts.extend(ambiguities)
            return NLParseResult(
                status="NEEDS_CLARIFICATION",
                rule_type=CustomRuleType.MUE_CUSTOM,
                extracted_fields=fields,
                missing_fields=tuple(missing),
                ambiguities=tuple(ambiguities),
                explanation=" ".join(parts),
                raw_text=cleaned,
                confidence=0.6 if not ambiguities else 0.4,
            )

        try:
            payload = MUECustomPayload(
                procedure_code=fields["procedure_code"],
                mue_value=fields["mue_value"],
                mai_code=fields["mai_code"],
                category=fields["category"],
                quarter=fields["quarter"],
                effective_date=fields["effective_date"],
                deletion_date=fields.get("deletion_date"),
                rationale=f"Parsed from plain-language instruction: {cleaned[:200]}",
            )
            draft = CustomRuleDraft(
                rule_type=CustomRuleType.MUE_CUSTOM,
                payload=payload,
                author=author,
                plain_language_text=cleaned,
                change_note="Parsed via deterministic NLRuleParser",
            )
        except ValueError as exc:
            return NLParseResult(
                status="NEEDS_CLARIFICATION",
                rule_type=CustomRuleType.MUE_CUSTOM,
                extracted_fields=fields,
                ambiguities=(str(exc),),
                explanation=f"Extracted MUE fields failed validation: {exc}",
                raw_text=cleaned,
                confidence=0.5,
            )

        return NLParseResult(
            status="PARSED",
            rule_type=CustomRuleType.MUE_CUSTOM,
            extracted_fields=fields,
            explanation="Successfully parsed structured MUE custom-rule draft.",
            draft=draft,
            raw_text=cleaned,
            confidence=0.95,
        )
