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

_OWNERSHIP_PATTERN = re.compile(
    r"(股东|持股|股权|持有人|shareholder|holder|ownership|stake)",
    re.I,
)
_CONCENTRATION_PATTERN = re.compile(r"(concentration|集中度)", re.I)
_TOP_N_PATTERN = re.compile(
    r"(top[_\s-]*(?:5|10)|前[五5](?:大|名)?|前[十10]+(?:大|名))",
    re.I,
)
# 历史英文指标名（如 top_5_concentration_pct）约定即前 N 大股东集中度；
# 仅接受 topN_concentration 连写形式，避免匹配 top5_customer_concentration。
_LEGACY_TOP_N_CONCENTRATION_PATTERN = re.compile(
    r"top[_\s-]*(?:5|10)[_\s-]*concentration",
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

# 变动/差值类表述：这类 ref 是集中度"变化量"而非水平值，
# 不适用"按股数相除"的水平值规则（V-020）。
_CHANGE_PATTERN = re.compile(
    r"(变动|变化|增减|涨跌|上升|下降|下跌|增长|减少|百分点"
    r"|change|delta|increase|decrease|rise|fall)",
    re.I,
)


def _is_ownership_concentration_metric(metric: str) -> bool:
    """Return True only for shareholder/ownership concentration metrics.

    A bare ``前5`` / ``top5`` / ``concentration`` token is not enough: bond
    coupon metrics such as ``资本债前5年票面利率`` or ``永续债前5大票面利率``
    contain the same prefix but have nothing to do with ownership.
    """
    text = str(metric or "").strip()
    if not text:
        return False
    has_ownership = bool(_OWNERSHIP_PATTERN.search(text))
    has_concentration = bool(_CONCENTRATION_PATTERN.search(text))
    has_top_n = bool(_TOP_N_PATTERN.search(text))
    if has_ownership and (has_concentration or has_top_n):
        return True
    return bool(_LEGACY_TOP_N_CONCENTRATION_PATTERN.search(text))


def check(ctx: RuleContext) -> list[ValidationIssue]:
    fields = getattr(ctx.output, "fields", {}) or {}
    refs = fields.get("data_refs") or []
    issues: list[ValidationIssue] = []
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        metric = str(ref.get("metric") or "")
        unit = str(ref.get("unit") or "")
        if not _is_ownership_concentration_metric(metric):
            continue
        if "%" not in unit and "percent" not in unit.lower():
            continue
        # 直接的证据字段可以通过 source_path 验证，不需要套用派生公式规则。
        if str(ref.get("source_path") or "").strip():
            continue
        formula = str(ref.get("formula") or "").strip()
        quote = str(ref.get("quote") or "").strip()
        period = str(ref.get("period") or "")
        # V-020: 变动/差值类集中度（metric/period/quote 含变动语义或负变动值）
        # 不是"相加百分比冒充集中度水平"，没有派生公式时不适用本规则。
        # 真实相加式（19.52+8.01...=44.39%）仍保留 formula/quote 中的运算，
        # 不受此豁免影响。
        if not formula and (
            _CHANGE_PATTERN.search(metric)
            or _CHANGE_PATTERN.search(quote)
            or _CHANGE_PATTERN.search(period)
            or (isinstance(ref.get("value"), (int, float)) and ref["value"] < 0)
        ):
            continue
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
