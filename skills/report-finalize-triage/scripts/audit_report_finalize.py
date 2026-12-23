#!/usr/bin/env python3
"""Audit final-report validation errors and propose draft text corrections.

This script is read-only. It reads the latest report review attempt, counts
literal replacements against the actual draft, and writes:

- report_fix_audit_<timestamp>.json
- fix_report_<timestamp>.json

The correction file uses the existing ``adjust --file`` schema and is intended
for human review and ``adjust --dry-run`` before applying.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

_LEFT_OUTSIDE = re.compile(
    r"left (\d+) occurrence\(s\) of '([^']+)' outside its scope"
)
_FAILED_NOT_FOUND = re.compile(
    r"literal replacement (\S+) failed: old text not found"
)
_ANALYSIS_GATE = "analysis-impacting review issues"


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _latest_attempt(run_dir: Path, attempt: int | None) -> tuple[int, Path] | None:
    attempts_dir = run_dir / "report" / "attempts"
    if not attempts_dir.is_dir():
        return None
    candidates = sorted(
        (int(child.name), child)
        for child in attempts_dir.iterdir()
        if child.is_dir()
        and child.name.isdigit()
        and (child / "review.json").is_file()
    )
    if attempt is not None:
        candidates = [item for item in candidates if item[0] == attempt]
    if not candidates:
        return None
    return candidates[-1]


_TOP_LEVEL_AUDIT_KEYS = (
    "review_id",
    "id",
    "validation",
    "validation_errors",
    "literal_replacements",
    "manual_review",
    "status",
)


def _review_payload(review_file: Path) -> dict[str, Any]:
    data = _load_json(review_file)
    if not isinstance(data, dict):
        return {}
    review = data.get("review")
    if isinstance(review, dict):
        merged = dict(review)
        # attempt 布局把 PM 审核放在 review 节点，而 finalize 的 validation /
        # validation_errors / literal_replacements / review_id 在顶层；不能只取
        # 内层而丢弃顶层的终检错误，否则会误报 status=fixable fixes=0。
        for key in _TOP_LEVEL_AUDIT_KEYS:
            if key not in data or data[key] is None:
                continue
            if key == "literal_replacements":
                inner = merged.get("literal_replacements")
                outer = data[key]
                merged[key] = [
                    *(inner if isinstance(inner, list) else []),
                    *(outer if isinstance(outer, list) else []),
                ]
            else:
                merged[key] = data[key]
        return merged
    return data


def _output_draft(run_dir: Path) -> tuple[str | None, str]:
    path = run_dir / "outputs" / "report_generator.json"
    data = _load_json(path)
    if not isinstance(data, dict):
        return None, str(path)
    fields = data.get("fields") or {}
    draft = fields.get("draft_report")
    if not isinstance(draft, str) or not draft:
        return None, str(path)
    return draft, str(path)


def _replacement_key(replacement: dict[str, Any]) -> tuple[str, str]:
    return str(replacement.get("old") or ""), str(replacement.get("new") or "")


def _replacement_reason(replacement: dict[str, Any]) -> str:
    reason = str(replacement.get("reason") or "").strip()
    if reason:
        return reason
    return "Apply report review literal correction globally in the draft"


def audit_run(
    run_dir: Path,
    attempt: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    run_dir = Path(run_dir)
    latest = _latest_attempt(run_dir, attempt)
    if latest is None:
        raise FileNotFoundError("no report review attempt with review.json found")
    number, attempt_dir = latest
    review_file = attempt_dir / "review.json"
    draft_path = attempt_dir / "draft.md"
    review = _review_payload(review_file)
    attempt_draft = (
        draft_path.read_text(encoding="utf-8") if draft_path.is_file() else ""
    )
    output_draft, output_path = _output_draft(run_dir)
    target_draft = output_draft if output_draft is not None else attempt_draft
    draft_source = output_path if output_draft is not None else str(draft_path)

    validation = review.get("validation") or {}
    errors: list[Any] = []
    seen_errors: set[str] = set()
    # attempt 布局中 validation.after 与顶层 validation_errors 常复述同一批错误；
    # 去重后展示，避免把 11 条终检错误重复统计成 22 条。
    for error in [*(validation.get("after") or []), *(review.get("validation_errors") or [])]:
        text = str(error)
        if text in seen_errors:
            continue
        seen_errors.add(text)
        errors.append(error)
    replacements = review.get("literal_replacements") or []
    if not isinstance(replacements, list):
        replacements = []

    # Group by (old, new) so repeated section entries become one draft edit.
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for item in replacements:
        if not isinstance(item, dict):
            continue
        old, new = _replacement_key(item)
        if not old or not new or old == new:
            continue
        key = (old, new)
        entry = grouped.setdefault(
            key,
            {
                "old": old,
                "new": new,
                "scopes": [],
                "count_in_output_draft": target_draft.count(old),
                "count_in_attempt_draft": attempt_draft.count(old),
                "new_already_present": new in target_draft,
                "reasons": [],
            },
        )
        scope = item.get("scope")
        if isinstance(scope, dict):
            entry["scopes"].append(scope)
        reason = _replacement_reason(item)
        if reason and reason not in entry["reasons"]:
            entry["reasons"].append(reason)

    analyses: list[dict[str, Any]] = []
    manual: list[str] = []
    for error in errors:
        text = str(error)
        if _ANALYSIS_GATE in text:
            analyses.append({"kind": "analysis", "message": text})
            continue
        match = _LEFT_OUTSIDE.search(text)
        if match:
            old = match.group(2)
            if not any(item["old"] == old for item in grouped.values()):
                manual.append(text)
            continue
        match = _FAILED_NOT_FOUND.search(text)
        if match:
            manual.append(text)
            continue
        if any(
            marker in text
            for marker in (
                "missing required section",
                "unrecognized citation format",
                "unknown evidence citations",
                "report contains trading-advice language",
                "report is missing required disclosure",
            )
        ):
            manual.append(text)
            continue
        manual.append(text)

    conflicts: list[dict[str, Any]] = []
    by_old: dict[str, list[tuple[str, str]]] = {}
    for old, new in grouped:
        by_old.setdefault(old, []).append((old, new))
    for old, items in by_old.items():
        if len(items) > 1:
            conflicts.append(
                {
                    "old": old,
                    "new_values": [new for _, new in items],
                    "reason": "same old text maps to multiple new values",
                }
            )

    fixes: list[dict[str, Any]] = []
    if not analyses:
        for entry in grouped.values():
            if entry["count_in_output_draft"] <= 0:
                manual.append(
                    f"old text not found in outputs/report_generator.json draft: {entry['old']!r}"
                )
                continue
            if any(conflict["old"] == entry["old"] for conflict in conflicts):
                continue
            fixes.append(
                {
                    "role": "report_generator",
                    "field": "draft_report",
                    "old_text": entry["old"],
                    "new_value": entry["new"],
                    "reason": " | ".join(entry["reasons"])
                    or "Apply report review literal correction globally in the draft",
                    "source": "report-finalize-triage",
                }
            )

    audit = {
        "run_id": run_dir.name,
        "attempt": number,
        "review_id": review.get("review_id") or review.get("id"),
        "draft_source": draft_source,
        "attempt_draft_path": str(draft_path),
        "validation": {
            "status": validation.get("status"),
            "errors": errors,
            "manual_review": validation.get("manual_review") or [],
        },
        "literal_replacements": list(grouped.values()),
        "conflicts": conflicts,
        "analysis_issues": analyses,
        "manual_review": manual,
        "status": (
            "needs_reanalysis"
            if analyses
            else "manual_review"
            if manual
            else "fixable"
        ),
    }
    fix_file = {
        "schema_version": "1",
        "run_id": run_dir.name,
        "adjustments": fixes,
    }
    return audit, fix_file


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", help="Run directory, for example runs/<run_id>")
    parser.add_argument(
        "--attempt",
        type=int,
        help="Report review attempt number (default: latest)",
    )
    parser.add_argument(
        "--output-dir",
        help="Directory for audit/fix JSON (default: run directory)",
    )
    args = parser.parse_args()

    run_dir = Path(args.run_dir)
    audit, fix_file = audit_run(run_dir, args.attempt)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = Path(args.output_dir) if args.output_dir else run_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    audit_path = output_dir / f"report_fix_audit_{timestamp}.json"
    fix_path = output_dir / f"fix_report_{timestamp}.json"
    audit_path.write_text(
        json.dumps(audit, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    fix_path.write_text(
        json.dumps(fix_file, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(f"Report finalize audit written to: {audit_path}")
    print(f"Candidate correction file written to: {fix_path}")
    print(
        f"status={audit['status']} fixes={len(fix_file['adjustments'])} "
        f"manual={len(audit['manual_review'])} "
        f"analysis={len(audit['analysis_issues'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
