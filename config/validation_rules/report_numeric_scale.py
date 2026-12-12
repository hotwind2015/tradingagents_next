"""Detect 10x scale errors in report fund-flow and margin claims."""

from __future__ import annotations

import re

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

_NUMBER_UNIT_PATTERN = re.compile(r"([-+]?\d+(?:\.\d+)?)\s*(亿元|亿)")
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
    "融资余额",
    "减少",
    "outflow",
    "inflow",
    "margin",
    "decline",
)


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _collect_refs(prior_outputs):
    refs = []
    for role_id, output in (prior_outputs or {}).items():
        fields = getattr(output, "fields", {}) or {}
        validation = fields.get("data_ref_validation") or {}
        if validation.get("downstream_allowed") is False:
            continue
        for ref in fields.get("data_refs") or []:
            unit = str(ref.get("unit") or "")
            if unit not in {"亿元", "亿"}:
                continue
            metric = str(ref.get("metric") or "")
            basis = str(ref.get("basis") or "")
            haystack = f"{metric} {basis}".casefold()
            if not any(marker.casefold() in haystack for marker in _FLOW_MARKERS):
                continue
            value = _to_float(ref.get("value"))
            if value is None:
                continue
            refs.append(
                {
                    "role_id": role_id,
                    "ref_id": ref.get("ref_id"),
                    "metric": metric,
                    "value": value,
                    "evidence_ids": list(ref.get("evidence_ids") or []),
                }
            )
    return refs


def _numbers_match(left: float, right: float) -> bool:
    if right == 0:
        return abs(left) <= 0.01
    return abs(left - right) <= max(abs(right) * 0.01, 0.01)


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
        if number is None or number == 0:
            continue
        magnitude = abs(number)
        prefix = report_text[max(0, match.start() - 24) : match.start()]
        if _CORRECTION_PREFIX.search(prefix):
            continue
        suffix = report_text[match.end() : match.end() + 12]
        if _CORRECTION_SUFFIX.match(suffix):
            continue
        window = report_text[max(0, match.start() - 50) : match.end() + 50]
        if not any(marker in window for marker in _FLOW_MARKERS):
            continue
        if any(_numbers_match(magnitude, ref["value"]) for ref in refs):
            continue
        for ref in refs:
            hit = False
            for scaled, label in (
                (ref["value"] * 10, "10x too large"),
                (ref["value"] / 10, "10x too small"),
            ):
                if not _numbers_match(magnitude, scaled):
                    continue
                unit_label = match.group(2)
                old = match.group(0)
                new = f"{ref['value']:g}{unit_label}"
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
                        f"({ref['metric']}) is {ref['value']:g} {unit_label}"
                    ),
                    location="report",
                    evidence_ids=list(ref.get("evidence_ids") or []),
                    blocking=True,
                    details={
                        "old": old,
                        "new": new,
                        "occurrences": 1,
                        "scale": scaled / ref["value"] if ref["value"] else None,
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
