"""Reject top-N ownership concentration computed by summing percentages."""

from __future__ import annotations

import re

from tradingagents.validation.models import RuleContext, ValidationIssue

RULE_ID = "holder_concentration_method"
ENABLED = True
STAGE = "analyst_output"
ROLES = ["fundamentals_analyst", "research_manager"]
SEVERITY = "error"
BLOCKING = True
PRIORITY = 35
DESCRIPTION = (
    "Reject top-N ownership concentration formulas that add hold_ratio "
    "percentages instead of dividing summed hold_shares by total shares."
)

_METRIC_PATTERN = re.compile(
    r"(top[_\s-]*(5|10)|concentration|前五|前5|前十大|集中度)",
    re.I,
)
_SHARE_TOKENS = (
    "hold_shares",
    "share_count",
    "total_shares",
    "share_capital",
    "总股本",
    "股本",
)
_RATIO_TOKENS = ("hold_ratio", "持股比例", "比例")


def check(ctx: RuleContext) -> list[ValidationIssue]:
    fields = getattr(ctx.output, "fields", {}) or {}
    refs = fields.get("data_refs") or []
    issues: list[ValidationIssue] = []
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        metric = str(ref.get("metric") or "")
        unit = str(ref.get("unit") or "")
        if not _METRIC_PATTERN.search(metric):
            continue
        if "%" not in unit and "percent" not in unit.lower():
            continue
        # 直接的证据字段可以通过 source_path 验证，不需要套用派生公式规则。
        if str(ref.get("source_path") or "").strip():
            continue
        formula = str(ref.get("formula") or "").strip()
        quote = str(ref.get("quote") or "").strip()
        text = f"{formula} {quote}".strip()
        if not text:
            continue
        text_lower = text.lower()
        has_share_input = any(
            token.lower() in text_lower for token in _SHARE_TOKENS
        )
        has_ratio_input = any(
            token.lower() in text_lower for token in _RATIO_TOKENS
        ) or "%" in text
        has_division = "/" in formula or "÷" in formula
        if not has_division or (has_ratio_input and not has_share_input):
            issues.append(
                ValidationIssue(
                    rule_id=RULE_ID,
                    severity="error",
                    message=(
                        f"{ref.get('ref_id', 'data_ref')}: top-N ownership "
                        "concentration must divide summed hold_shares by total "
                        "shares; do not add hold_ratio percentages or omit the "
                        "division; provide share-count inputs and total shares"
                    ),
                    location="data_refs",
                    evidence_ids=list(ref.get("evidence_ids") or []),
                    blocking=True,
                    details={"ref_id": ref.get("ref_id"), "formula": formula},
                )
            )
    return issues
