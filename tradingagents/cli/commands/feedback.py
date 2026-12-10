"""跨 run 数据反馈汇总命令。"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Any

from tradingagents.utils import I18n


def add_feedback_subparser(
    subparsers: argparse._SubParsersAction,
    i18n: I18n,
) -> None:
    """注册 feedback 子命令。"""
    node = "cli.subcommands.feedback"
    n = lambda k: f"{node}.{k}"

    parser = subparsers.add_parser(
        "feedback",
        help=i18n.t(n("help")),
        description=i18n.t(n("help")),
    )
    parser.add_argument(
        "--runs-dir",
        default="runs",
        help=i18n.t(n("runs_dir_help")),
    )
    parser.add_argument("--since", help=i18n.t(n("since_help")))
    parser.add_argument("--until", help=i18n.t(n("until_help")))
    parser.add_argument(
        "--include-unread",
        action="store_true",
        help=i18n.t(n("include_unread_help")),
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help=i18n.t(n("limit_help")),
    )
    parser.add_argument(
        "--format",
        choices=["table", "markdown", "json"],
        default="table",
        help=i18n.t(n("format_help")),
    )
    parser.add_argument("--output", help=i18n.t(n("output_help")))


def run_feedback_command(args: argparse.Namespace, i18n: I18n) -> int:
    """执行跨 run 数据反馈汇总。"""
    node = "cli.subcommands.feedback"
    n = lambda k: f"{node}.{k}"

    try:
        since = _parse_date(args.since) if args.since else None
        until = _parse_date(args.until) if args.until else None
    except ValueError as exc:
        print(i18n.t(n("invalid_date"), value=str(exc)), file=sys.stderr)
        return 1
    if since and until and since > until:
        print(i18n.t(n("invalid_date"), value=f"{since} > {until}"), file=sys.stderr)
        return 1

    documents, scanned = _load_feedback_documents(
        Path(args.runs_dir),
        since,
        until,
        i18n,
    )
    if not documents:
        print(i18n.t(n("no_feedback")), file=sys.stderr)
        return 1

    report = _aggregate_feedback(
        documents,
        scanned=scanned,
        include_unread=args.include_unread,
        limit=max(args.limit, 1),
    )
    rendered = _render_feedback_report(report, i18n, args.format)

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf-8")
        print(i18n.t(n("report_saved"), path=output_path))
    else:
        print(rendered)
    return 0


def _parse_date(value: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(value) from None


def _load_feedback_documents(
    runs_dir: Path,
    since: date | None,
    until: date | None,
    i18n: I18n,
) -> tuple[list[tuple[str, dict[str, Any]]], int]:
    documents: list[tuple[str, dict[str, Any]]] = []
    scanned = 0
    if not runs_dir.is_dir():
        return documents, scanned

    for run_dir in sorted(path for path in runs_dir.iterdir() if path.is_dir()):
        feedback_path = run_dir / "outputs" / "data_feedback.json"
        run_date = _run_date(run_dir.name, feedback_path)
        if since and run_date and run_date < since:
            continue
        if until and run_date and run_date > until:
            continue
        scanned += 1
        if not feedback_path.is_file():
            continue
        try:
            data = json.loads(feedback_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(
                i18n.t(
                    "cli.subcommands.feedback.invalid_feedback",
                    path=feedback_path,
                    error=exc,
                ),
                file=sys.stderr,
            )
            continue
        if not isinstance(data, dict):
            print(
                i18n.t(
                    "cli.subcommands.feedback.invalid_feedback",
                    path=feedback_path,
                    error="root must be a JSON object",
                ),
                file=sys.stderr,
            )
            continue
        documents.append((run_dir.name, data))
    return documents, scanned


def _run_date(run_id: str, feedback_path: Path) -> date | None:
    try:
        return datetime.strptime(run_id[:8], "%Y%m%d").date()
    except ValueError:
        try:
            return datetime.fromtimestamp(feedback_path.stat().st_mtime).date()
        except OSError:
            return None


def _aggregate_feedback(
    documents: list[tuple[str, dict[str, Any]]],
    *,
    scanned: int,
    include_unread: bool,
    limit: int,
) -> dict[str, Any]:
    status_counts: Counter[str] = Counter()
    priority_counts: Counter[str] = Counter()
    targets: dict[str, dict[str, Any]] = {}
    total = 0
    excluded_unread = 0

    for run_id, document in documents:
        items = document.get("items")
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            status = str(item.get("status") or "unknown")
            if status == "unread_existing" and not include_unread:
                excluded_unread += 1
                continue
            total += 1
            status_counts[status] += 1
            priority = str(item.get("priority") or "medium")
            priority_counts[priority] += 1
            target = str(
                item.get("resolved_evidence_type")
                or item.get("suggested_evidence_type")
                or item.get("category")
                or "other"
            )
            record = targets.setdefault(
                target,
                {
                    "target": target,
                    "count": 0,
                    "high_priority": 0,
                    "run_ids": set(),
                    "source_roles": set(),
                    "sample": "",
                },
            )
            record["count"] += 1
            if priority == "high":
                record["high_priority"] += 1
            record["run_ids"].add(run_id)
            for role in item.get("source_roles") or []:
                record["source_roles"].add(str(role))
            if not record["sample"]:
                record["sample"] = str(item.get("suggestion") or "")

    target_rows = sorted(
        targets.values(),
        key=lambda row: (
            -row["high_priority"],
            -row["count"],
            row["target"].casefold(),
        ),
    )[:limit]
    for row in target_rows:
        row["run_ids"] = sorted(row["run_ids"])
        row["source_roles"] = sorted(row["source_roles"])

    return {
        "runs_scanned": scanned,
        "runs_with_feedback": len(documents),
        "items_total": total,
        "items_excluded_unread": excluded_unread,
        "by_status": dict(status_counts),
        "by_priority": dict(priority_counts),
        "targets": target_rows,
    }


def _render_feedback_report(
    report: dict[str, Any],
    i18n: I18n,
    output_format: str,
) -> str:
    if output_format == "json":
        return json.dumps(report, ensure_ascii=False, indent=2, default=str)

    n = lambda k: f"cli.subcommands.feedback.{k}"
    lines = [
        i18n.t(n("title")),
        i18n.t(n("runs_scanned"), count=report["runs_scanned"]),
        i18n.t(n("runs_with_feedback"), count=report["runs_with_feedback"]),
        i18n.t(n("items_total"), count=report["items_total"]),
    ]
    if report["items_excluded_unread"]:
        lines.append(
            i18n.t(
                n("items_excluded_unread"),
                count=report["items_excluded_unread"],
            )
        )
    if report["by_status"]:
        status_order = {
            "missing_capability": 0,
            "insufficient_fields": 1,
            "unread_existing": 2,
        }
        lines.append(
            i18n.t(n("by_status"))
            + ": "
            + ", ".join(
                f"{_status_label(i18n, status)}={count}"
                for status, count in sorted(
                    report["by_status"].items(),
                    key=lambda item: status_order.get(item[0], 99),
                )
            )
        )
    if report["by_priority"]:
        priority_order = {"high": 0, "medium": 1, "low": 2}
        lines.append(
            i18n.t(n("by_priority"))
            + ": "
            + ", ".join(
                f"{_priority_label(i18n, priority)}={count}"
                for priority, count in sorted(
                    report["by_priority"].items(),
                    key=lambda item: priority_order.get(item[0], 99),
                )
            )
        )

    headers = [
        i18n.t(n("col_target")),
        i18n.t(n("col_count")),
        i18n.t(n("col_high")),
        i18n.t(n("col_runs")),
        i18n.t(n("col_roles")),
        i18n.t(n("col_sample")),
    ]
    rows = [
        [
            row["target"],
            str(row["count"]),
            str(row["high_priority"]),
            ", ".join(row["run_ids"]),
            ", ".join(row["source_roles"]),
            _truncate(row["sample"], 80),
        ]
        for row in report["targets"]
    ]

    lines.append("")
    lines.append(i18n.t(n("targets_title")))
    if output_format == "markdown":
        lines.append("")
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("|" + "|".join("---" for _ in headers) + "|")
        for row in rows:
            cells = [cell.replace("|", "\\|") for cell in row]
            lines.append("| " + " | ".join(cells) + " |")
    else:
        lines.extend(_table_lines(headers, rows))
    return "\n".join(lines)


def _status_label(i18n: I18n, status: str) -> str:
    key = f"cli.subcommands.feedback.status_{status}"
    translated = i18n.t(key)
    return translated if translated != key else status


def _priority_label(i18n: I18n, priority: str) -> str:
    key = f"cli.subcommands.feedback.priority_{priority}"
    translated = i18n.t(key)
    return translated if translated != key else priority


def _truncate(value: str, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _table_lines(headers: list[str], rows: list[list[str]]) -> list[str]:
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(str(cell)))
    lines = [
        " | ".join(header.ljust(width) for header, width in zip(headers, widths)),
        "-+-".join("-" * width for width in widths),
    ]
    lines.extend(
        " | ".join(str(cell).ljust(width) for cell, width in zip(row, widths))
        for row in rows
    )
    return lines
