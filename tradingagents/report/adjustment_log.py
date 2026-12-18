"""根据 ``manual_adjustments`` 与 PM 审核结果生成报告修订记录附录。

附录只由代码生成，不调用 LLM。正文校验仍针对报告正文；附录通过固定 marker
隔离，``validate_report`` 等校验入口会先剥离该块，避免旧值、证据 ID 或说明
文字触发引用/禁用词误报。
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterable

ADJUSTMENT_LOG_START = "<!-- adjustment-log:start -->"
ADJUSTMENT_LOG_END = "<!-- adjustment-log:end -->"

_ADJUSTMENT_LOG_PATTERN = re.compile(
    re.escape(ADJUSTMENT_LOG_START)
    + r".*?"
    + re.escape(ADJUSTMENT_LOG_END),
    re.DOTALL,
)

_LABELS = {
    "zh": {
        "title": "附：报告修订记录",
        "attempt": "报告尝试：第 {attempt} 次（review_id: {review_id}）",
        "verdict": "审核结论：{verdict}",
        "validation_passed": (
            "最终校验：通过；引用 {citations} 条；人工复核 {manual_review} 项"
        ),
        "validation_only": (
            "最终校验：仅记录 {errors} 项（validation-only）；引用 {citations} 条"
        ),
        "generated_at": "生成时间：{generated_at}",
        "sep": "；",
        "no_rows": "本次报告未应用系统或人工修订。",
        "truncated": "另有 {count} 项修订未列出。",
        "columns": ["修订方式", "角色", "对象", "原内容", "修订后内容", "修订原因"],
        "system": "系统",
        "manual": "人工",
        "manual_exempt": "人工确认豁免",
        "exemption_reason": "人工确认豁免（原拒绝 {failure_kind}）：{reason}",
        "unchanged": "未修改（保留原值）",
        "section": "章节 {section}",
        "section_appended": "新增章节 {section}",
        "section_reason": "PM 审核章节修订",
        "literal_reason": "PM 审核字面替换",
        "report_text": "报告全文",
        "section_text": "章节 {section}",
        "merged_steps": "（合并 {count} 次修订）",
        "none": "—",
    },
    "en": {
        "title": "Appendix: Report Revision Log",
        "attempt": "Report attempt: {attempt} (review_id: {review_id})",
        "verdict": "Review verdict: {verdict}",
        "validation_passed": (
            "Final validation: passed; {citations} citation(s); "
            "{manual_review} manual-review item(s)"
        ),
        "validation_only": (
            "Final validation: {errors} issue(s) recorded (validation-only); "
            "{citations} citation(s)"
        ),
        "generated_at": "Generated at: {generated_at}",
        "sep": "; ",
        "no_rows": "No system or manual revisions were applied to this report.",
        "truncated": "{count} additional revision(s) were not listed.",
        "columns": ["Type", "Role", "Target", "Original", "Revised", "Reason"],
        "system": "System",
        "manual": "Manual",
        "manual_exempt": "Manual exemption",
        "exemption_reason": "Manual exemption (original rejection {failure_kind}): {reason}",
        "unchanged": "Unchanged (original kept)",
        "section": "Section {section}",
        "section_appended": "Appended section {section}",
        "section_reason": "PM review section revision",
        "literal_reason": "PM review literal replacement",
        "report_text": "Full report",
        "section_text": "Section {section}",
        "merged_steps": " ({count} revisions merged)",
        "none": "—",
    },
}


def _lang_key(lang: str | None) -> str:
    return "zh" if str(lang or "").lower().startswith("zh") else "en"


def strip_adjustment_log(text: str) -> str:
    """Remove the generated revision appendix, including its markers."""
    if not text:
        return text or ""
    return _ADJUSTMENT_LOG_PATTERN.sub("", text)


def append_adjustment_log(report: str, block: str) -> str:
    """Append the revision block once, replacing any previous block."""
    body = strip_adjustment_log(report or "").rstrip()
    block = (block or "").strip()
    if not block:
        return body
    if not body:
        return block + "\n"
    return body + "\n\n" + block + "\n"


def _as_bool(value: Any, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "on"}
    return bool(value)


def _is_manual_adjustment(adjustment: dict[str, Any]) -> bool:
    if _as_bool(adjustment.get("confirmed"), default=False):
        return True
    if str(adjustment.get("source") or "").lower() == "cli":
        return True
    if str(adjustment.get("status") or "").lower() == "manual_override":
        return True
    return False


def _is_exemption(adjustment: dict[str, Any]) -> bool:
    return str(adjustment.get("status") or "").lower() == "manual_override"


def _exemption_failure_kind(adjustment: dict[str, Any]) -> str:
    rejection = adjustment.get("original_rejection")
    if not isinstance(rejection, dict):
        rejected = (adjustment.get("validation") or {}).get("rejected")
        if isinstance(rejected, list):
            ref_id = str(adjustment.get("ref_id") or "")
            rejection = next(
                (
                    item
                    for item in rejected
                    if isinstance(item, dict)
                    and str(item.get("ref_id") or "") == ref_id
                ),
                None,
            )
    if isinstance(rejection, dict):
        kind = rejection.get("failure_kind") or rejection.get("reason")
        if kind:
            return str(kind)
    return ""


def _display_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _value_with_unit(
    adjustment: dict[str, Any],
    value_key: str,
    unit_key: str,
    field: str,
) -> str:
    value = _display_value(adjustment.get(value_key))
    if field == "value":
        unit = _display_value(adjustment.get(unit_key))
        if value and unit:
            return f"{value} {unit}".strip()
        return value
    return value


def _cell(value: Any) -> str:
    text = re.sub(r"\s+", " ", _display_value(value)).strip()
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = text.replace("`", "'").replace("|", "\\|")
    return text or "—"


def _issue_reason(issues: Iterable[dict[str, Any]], section: str) -> str:
    target = section.strip().casefold()
    if not target:
        return ""
    reasons: list[str] = []
    for issue in issues:
        location = str(issue.get("location") or "").casefold()
        if not location:
            continue
        if target in location or location in target:
            reason = str(issue.get("problem") or issue.get("required_fix") or "").strip()
            if reason:
                reasons.append(reason)
    return "; ".join(reasons[:2])


def _issue_reason_for_ids(
    issues: Iterable[dict[str, Any]],
    issue_ids: Iterable[str],
) -> str:
    wanted = {str(item) for item in issue_ids}
    if not wanted:
        return ""
    reasons: list[str] = []
    for issue in issues:
        if str(issue.get("issue_id") or "") in wanted:
            reason = str(issue.get("problem") or issue.get("required_fix") or "").strip()
            if reason:
                reasons.append(reason)
    return "; ".join(reasons[:2])


def collect_manual_adjustments(prior_outputs: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Collect role-level ``manual_adjustments`` with the owning role id."""
    rows: list[dict[str, Any]] = []
    for role_id, output in sorted((prior_outputs or {}).items()):
        fields = getattr(output, "fields", {}) or {}
        for adjustment in fields.get("manual_adjustments") or []:
            if not isinstance(adjustment, dict):
                continue
            row = dict(adjustment)
            row.setdefault("role_id", role_id)
            rows.append(row)
    rows.sort(
        key=lambda item: (
            str(item.get("created_at") or ""),
            str(item.get("adjustment_id") or ""),
            str(item.get("role_id") or ""),
        )
    )
    return rows


def _manual_adjustment_rows(
    adjustments: Iterable[dict[str, Any]], labels: dict[str, str]
) -> list[dict[str, str]]:
    """Render manual adjustments as net changes per data_ref field.

    A run may correct the same field several times (for example when a wrong
    unit is fixed twice). Readers only need the net change, so consecutive
    corrections whose ``old`` equals the previous ``new`` collapse into one
    row; the full step history stays in the role output. Entries that leave the
    displayed value untouched are dropped.
    """
    rows: list[dict[str, str]] = []
    chained: dict[tuple[str, str, str], dict[str, Any]] = {}
    for adjustment in adjustments:
        if not isinstance(adjustment, dict):
            continue
        role_id = str(adjustment.get("role_id") or adjustment.get("role") or "unknown")
        field = str(adjustment.get("field") or "")
        ref_id = str(adjustment.get("ref_id") or "")
        old = _value_with_unit(adjustment, "old", "old_unit", field) or labels["none"]
        new = _value_with_unit(adjustment, "new", "new_unit", field) or labels["none"]
        if _is_exemption(adjustment):
            human_reason = str(adjustment.get("reason") or "").strip()
            failure_kind = _exemption_failure_kind(adjustment) or labels["none"]
            rows.append(
                {
                    "kind": labels["manual_exempt"],
                    "role": role_id,
                    "object": (
                        f"{ref_id} / {field}"
                        if ref_id
                        else field or labels["none"]
                    ),
                    "old": old,
                    "new": labels["unchanged"],
                    "reason": labels["exemption_reason"].format(
                        failure_kind=failure_kind,
                        reason=human_reason or labels["none"],
                    ),
                    "_steps": 1,
                }
            )
            continue
        if old == new:
            continue
        kind = (
            labels["manual"] if _is_manual_adjustment(adjustment) else labels["system"]
        )
        reason = str(adjustment.get("reason") or "").strip() or labels["none"]
        key = (role_id, ref_id, field)
        row = chained.get(key)
        if row is not None and row["new"] == old:
            row["new"] = new
            row["reason"] = reason
            row["_steps"] += 1
            if kind == labels["manual"]:
                row["kind"] = kind
            continue
        row = {
            "kind": kind,
            "role": role_id,
            "object": f"{ref_id} / {field}" if ref_id else field or labels["none"],
            "old": old,
            "new": new,
            "reason": reason,
            "_steps": 1,
        }
        chained[key] = row
        rows.append(row)

    result: list[dict[str, str]] = []
    for row in rows:
        steps = int(row.pop("_steps", 1))
        if row["old"] == row["new"] and row.get("kind") != labels["manual_exempt"]:
            # The chain ends where it started; nothing to disclose.
            continue
        if steps > 1:
            row["reason"] = row["reason"] + labels["merged_steps"].format(count=steps)
        result.append(row)
    return result


def _build_rows(
    *,
    lang: str,
    section_patch_results: Iterable[dict[str, Any]],
    replacement_results: Iterable[dict[str, Any]],
    manual_adjustments: Iterable[dict[str, Any]],
    issues: Iterable[dict[str, Any]],
) -> list[dict[str, str]]:
    labels = _LABELS[lang]
    rows: list[dict[str, str]] = []

    for result in section_patch_results:
        section = str(result.get("section") or "").strip()
        if not section:
            continue
        status = str(result.get("status") or "")
        object_label = (
            labels["section_appended"] if status == "appended" else labels["section"]
        ).format(section=section)
        old = str(result.get("old_excerpt") or "").strip()
        new = str(result.get("new_excerpt") or "").strip()
        reason = _issue_reason(issues, section) or labels["section_reason"]
        rows.append(
            {
                "kind": labels["system"],
                "role": "project_manager",
                "object": object_label,
                "old": old or labels["none"],
                "new": new or labels["none"],
                "reason": reason,
            }
        )

    for result in replacement_results:
        if str(result.get("status") or "") != "applied":
            continue
        scope = str(result.get("scope") or "report")
        section = str(result.get("section") or "").strip()
        if scope == "section" and section:
            object_label = labels["section_text"].format(section=section)
        else:
            object_label = labels["report_text"]
        reason = (
            str(result.get("reason") or "").strip()
            or _issue_reason_for_ids(issues, result.get("fixes_issues") or [])
            or labels["literal_reason"]
        )
        rows.append(
            {
                "kind": labels["system"],
                "role": "project_manager",
                "object": object_label,
                "old": str(result.get("old") or ""),
                "new": str(result.get("new") or ""),
                "reason": reason,
            }
        )

    rows.extend(_manual_adjustment_rows(manual_adjustments, labels))

    return rows


def _table(rows: list[dict[str, str]], columns: list[str]) -> str:
    header = "| " + " | ".join(columns) + " |"
    separator = "| " + " | ".join("---" for _ in columns) + " |"
    body = [
        "| "
        + " | ".join(
            _cell(row.get(key, ""))
            for key in ("kind", "role", "object", "old", "new", "reason")
        )
        + " |"
        for row in rows
    ]
    return "\n".join([header, separator, *body])


def build_adjustment_log(
    *,
    lang: str,
    attempt: int,
    review_id: str,
    verdict: str | None,
    validation_errors: Iterable[str],
    validation_only: bool = False,
    citation_count: int = 0,
    manual_review_count: int = 0,
    section_patch_results: Iterable[dict[str, Any]] = (),
    replacement_results: Iterable[dict[str, Any]] = (),
    manual_adjustments: Iterable[dict[str, Any]] = (),
    issues: Iterable[dict[str, Any]] = (),
    generated_at: str = "",
    max_rows: int = 50,
) -> tuple[str, int]:
    """Build the revision appendix and return ``(block, total_row_count)``."""
    lang_key = _lang_key(lang)
    labels = _LABELS[lang_key]
    issue_list = [issue for issue in issues if isinstance(issue, dict)]
    rows = _build_rows(
        lang=lang_key,
        section_patch_results=section_patch_results,
        replacement_results=replacement_results,
        manual_adjustments=manual_adjustments,
        issues=issue_list,
    )
    total_rows = len(rows)
    displayed = rows[: max(0, max_rows)]
    errors = list(validation_errors)

    lines = [
        ADJUSTMENT_LOG_START,
        "---",
        f"## {labels['title']}",
        "",
    ]
    attempt_line = labels["attempt"].format(attempt=attempt, review_id=review_id)
    if verdict:
        attempt_line += labels["sep"] + labels["verdict"].format(verdict=verdict)
    lines.append(f"- {attempt_line}")

    if validation_only:
        validation_line = labels["validation_only"].format(
            errors=len(errors), citations=citation_count
        )
    else:
        validation_line = labels["validation_passed"].format(
            citations=citation_count,
            manual_review=manual_review_count,
        )
    if generated_at:
        validation_line += labels["sep"] + labels["generated_at"].format(
            generated_at=generated_at
        )
    lines.append(f"- {validation_line}")
    lines.append("")

    if displayed:
        lines.append(_table(displayed, labels["columns"]))
        if total_rows > len(displayed):
            lines.append("")
            lines.append(
                f"- {labels['truncated'].format(count=total_rows - len(displayed))}"
            )
    else:
        lines.append(f"- {labels['no_rows']}")

    lines.append(ADJUSTMENT_LOG_END)
    return "\n".join(lines), total_rows
