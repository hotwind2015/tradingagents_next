"""Detect 10x scale errors in report fund-flow and margin claims.

Amounts are normalized to 亿元 before comparison, so a correct upstream
``59031.21 万元`` ref can catch a report claim of ``-59 亿元`` and a correct
``230 亿元`` ref can catch ``230 billion CNY`` in an English report. Same-role
refs that share a normalized metric are also summed, which covers a report that
quotes a multi-day total at 10x even when no single ref matches.
"""

from __future__ import annotations

import re

from tradingagents.evidence.data_refs import amount_unit_multiplier
from tradingagents.validation.models import RuleContext, ValidationIssue

RULE_ID = "report_numeric_scale"
ENABLED = True
STAGE = "report_final"
ROLES = ["*"]
SEVERITY = "error"
BLOCKING = True
PRIORITY = 20
DESCRIPTION = (
    "Compare report fund-flow/margin amounts with verified upstream data refs "
    "and reject 10x scale errors."
)

_NUMBER_UNIT_PATTERN = re.compile(
    r"(?<![,\d.])"
    r"([-+]?\d+(?:\.\d+)?)\s*"
    r"(亿元|亿元?|万元|千元|元|"
    r"billion\s+(?:CNY|RMB)|(?:CNY|RMB)\s+billion|"
    r"million\s+(?:CNY|RMB)|(?:CNY|RMB)\s+million)"
    r"(?!/股|／股)",
    re.IGNORECASE,
)
# Known amount units whose multiplier is defined in the shared unit table.
_KNOWN_UNITS = {
    "元",
    "cny",
    "rmb",
    "千元",
    "万元",
    "亿",
    "亿元",
    "billion cny",
    "cny billion",
    "billion rmb",
    "rmb billion",
    "million cny",
    "cny million",
    "million rmb",
    "rmb million",
}
# A value quoted only to correct an earlier mistake ("非173.2亿元") is not the
# report's own claim and must not be rewritten.
_CORRECTION_PREFIX = re.compile(
    r"(?:非|并非|而非|不是|不为|误(?:写|报|值)?|错误(?:值)?|"
    r"应为|应改为|改为|修正为|调整为|实际为)\s*$"
)
_CORRECTION_SUFFIX = re.compile(r"^(?:（错误|\(错误|为误|系误)")
_FLOW_MARKERS = (
    "流出",
    "流入",
    "净流出",
    "净流入",
    "资金",
    "融资余额",
    "减少",
    "outflow",
    "inflow",
    "margin",
    "decline",
)
_DATE_MARKER_PATTERN = re.compile(
    r"[（(]?\d{1,4}\s*(?:年|月|日|-|/)\s*\d{0,4}\s*(?:月|日)?[)）]?"
)
_TRAILING_DIGITS_PATTERN = re.compile(r"[\s_\-]*\d+$")
# 同一分句/数值短语的边界：跨分句、证据标记或列举符时不得用远端资金词着色。
_CLAUSE_BOUNDARY_PATTERN = re.compile(
    r"[。；;，,、!?！？\n]|(?:\.(?=\s|$))|\[ev-\d+\]",
    re.IGNORECASE,
)


def _flow_clause(text: str, start: int, end: int) -> str:
    """Return the local clause around an amount, without crossing separators."""
    left = 0
    for boundary in _CLAUSE_BOUNDARY_PATTERN.finditer(text, 0, start):
        left = boundary.end()
    boundary = _CLAUSE_BOUNDARY_PATTERN.search(text, end)
    right = boundary.start() if boundary else len(text)
    return text[left:right]


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_yi(unit: str) -> float | None:
    """Return the multiplier that converts ``unit`` amounts to 亿元."""
    key = re.sub(r"\s+", " ", str(unit or "").strip()).casefold()
    if key not in _KNOWN_UNITS:
        return None
    multiplier = amount_unit_multiplier(key)
    if multiplier <= 0:
        return None
    return multiplier / 1e8


def _metric_group_key(text: str) -> str:
    """Normalize a metric label so per-day variants group for total checks."""
    cleaned = _DATE_MARKER_PATTERN.sub("", str(text or ""))
    cleaned = _TRAILING_DIGITS_PATTERN.sub("", cleaned)
    return re.sub(r"[\s_\-]+", "", cleaned).casefold()


def _collect_refs(prior_outputs):
    refs = []
    grouped: dict[tuple[str, str], list[dict]] = {}
    for role_id, output in (prior_outputs or {}).items():
        fields = getattr(output, "fields", {}) or {}
        validation = fields.get("data_ref_validation") or {}
        if validation.get("downstream_allowed") is False:
            continue
        # 只有精确核实的 data_ref 才能作为 10x 硬拒绝依据：partial（含阈值
        # lower/upper 边界、情景假设与 V-005 人工豁免）不得被当成 verified。
        verified_ids = validation.get("verified")
        allowed_ids = (
            {str(ref_id) for ref_id in verified_ids}
            if isinstance(verified_ids, list)
            else None
        )
        excluded_ids: set[str] = set()
        for ref_id in validation.get("partial") or []:
            excluded_ids.add(str(ref_id))
        for key in ("threshold_claims", "scenario_claims"):
            for claim in validation.get(key) or []:
                if isinstance(claim, dict) and claim.get("ref_id"):
                    excluded_ids.add(str(claim["ref_id"]))
        for ref in fields.get("data_refs") or []:
            ref_id = str(ref.get("ref_id") or "")
            if ref_id in excluded_ids:
                continue
            if allowed_ids is not None and ref_id not in allowed_ids:
                continue
            to_yi = _to_yi(ref.get("unit"))
            if to_yi is None:
                continue
            metric = str(ref.get("metric") or "")
            basis = str(ref.get("basis") or "")
            haystack = f"{metric} {basis}".casefold()
            if not any(marker.casefold() in haystack for marker in _FLOW_MARKERS):
                continue
            value = _to_float(ref.get("value"))
            if value is None or value == 0:
                continue
            entry = {
                "role_id": role_id,
                "ref_id": ref.get("ref_id"),
                "metric": metric or basis,
                "value_yi": value * to_yi,
                "evidence_ids": list(ref.get("evidence_ids") or []),
            }
            refs.append(entry)
            group_key = _metric_group_key(entry["metric"])
            if group_key:
                grouped.setdefault((role_id, group_key), []).append(entry)

    for (role_id, group_key), items in grouped.items():
        if len(items) < 2:
            continue
        total = sum(item["value_yi"] for item in items)
        if not total:
            continue
        evidence_ids: list[str] = []
        for item in items:
            for evidence_id in item["evidence_ids"]:
                if evidence_id not in evidence_ids:
                    evidence_ids.append(evidence_id)
        refs.append(
            {
                "role_id": role_id,
                "ref_id": f"aggregate:{group_key}",
                "metric": f"{group_key} (sum of {len(items)} refs)",
                "value_yi": total,
                "evidence_ids": evidence_ids,
            }
        )
    return refs


def _numbers_match(left: float, right: float) -> bool:
    """Relative 1% match without an additive floor in 亿元 space.

    A fixed 0.01 亿元 floor (= 100 万元) made every tiny amount match a small
    scaled ref (e.g. ``0.1 亿元 / 10 = 0.01 亿元``), so thousand-separator
    tails and share prices were misclassified as 10x errors.
    """
    scale = max(abs(left), abs(right))
    if scale == 0:
        return True
    return abs(left - right) <= max(scale * 0.01, 1e-9)


def check(ctx: RuleContext) -> list[ValidationIssue]:
    report_text = ctx.report_text or ""
    if not report_text:
        return []
    refs = _collect_refs((ctx.config or {}).get("prior_outputs"))
    if not refs:
        return []

    issues: list[ValidationIssue] = []
    emitted: dict[tuple[str, str], ValidationIssue] = {}
    for match in _NUMBER_UNIT_PATTERN.finditer(report_text):
        number = _to_float(match.group(1))
        to_yi = _to_yi(match.group(2))
        if number is None or number == 0 or to_yi is None:
            continue
        reported = abs(number * to_yi)
        prefix = report_text[max(0, match.start() - 24) : match.start()]
        if _CORRECTION_PREFIX.search(prefix):
            continue
        suffix = report_text[match.end() : match.end() + 12]
        if _CORRECTION_SUFFIX.match(suffix):
            continue
        clause = _flow_clause(report_text, match.start(), match.end())
        if not any(marker in clause for marker in _FLOW_MARKERS):
            continue
        if any(_numbers_match(reported, abs(ref["value_yi"])) for ref in refs):
            continue
        for ref in refs:
            ref_magnitude = abs(ref["value_yi"])
            hit = False
            for scaled, label in (
                (ref_magnitude * 10, "10x too large"),
                (ref_magnitude / 10, "10x too small"),
            ):
                if not _numbers_match(reported, scaled):
                    continue
                old = match.group(0)
                correct_number = (scaled / 10 if "too large" in label else scaled * 10)
                correct_number = correct_number / to_yi
                if number < 0:
                    correct_number = -abs(correct_number)
                separator = old[len(match.group(1)) : len(old) - len(match.group(2))]
                new = f"{correct_number:g}{separator}{match.group(2)}"
                ref_display = ref_magnitude / to_yi
                key = (old, new)
                if key in emitted:
                    entry = emitted[key]
                    entry.details["occurrences"] = (
                        int(entry.details["occurrences"]) + 1
                    )
                    hit = True
                    break
                issue = ValidationIssue(
                    rule_id=RULE_ID,
                    severity="error",
                    message=(
                        f"report amount {old} looks {label}; "
                        f"verified {ref['role_id']}/{ref['ref_id']} "
                        f"({ref['metric']}) is {ref_display:g} {match.group(2)}"
                    ),
                    location="report",
                    evidence_ids=list(ref.get("evidence_ids") or []),
                    blocking=True,
                    details={
                        "old": old,
                        "new": new,
                        "occurrences": 1,
                        "scale": scaled / ref_magnitude if ref_magnitude else None,
                        "context_before": report_text[
                            max(0, match.start() - 40) : match.start()
                        ],
                        "context_after": report_text[
                            match.end() : match.end() + 40
                        ],
                        "ref_id": ref.get("ref_id"),
                        "role_id": ref.get("role_id"),
                        "metric": ref.get("metric"),
                        "evidence_ids": list(ref.get("evidence_ids") or []),
                    },
                )
                emitted[key] = issue
                issues.append(issue)
                hit = True
                break
            if hit:
                break
    return issues
