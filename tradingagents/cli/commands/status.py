"""status 子命令：只读展示 run 的流程阶段、失败点和下一步。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tradingagents.config.settings import get_env_settings
from tradingagents.run.flow_status import RunFlowStatus, inspect_run
from tradingagents.utils import I18n


def add_status_subparser(
    subparsers: argparse._SubParsersAction,
    i18n: I18n,
) -> None:
    node = "cli.subcommands.status"
    n = lambda key: f"{node}.{key}"

    parser = subparsers.add_parser(
        "status",
        help=i18n.t(n("help")),
        description=i18n.t(n("help")),
    )
    parser.add_argument("--run-id", required=True, help=i18n.t(n("run_id_help")))
    parser.add_argument("--runs-dir", help=i18n.t(n("runs_dir_help")))
    parser.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help=i18n.t(n("format_help")),
    )
    parser.add_argument("--output", help=i18n.t(n("output_help")))


def _label(i18n: I18n, prefix: str, code: object) -> str:
    value = str(code or "unknown")
    return i18n.t(f"cli.subcommands.status.{prefix}_{value}")


def _format_text(status: RunFlowStatus, i18n: I18n) -> str:
    node = "cli.subcommands.status"
    n = lambda key: f"{node}.{key}"
    completed = sum(1 for item in status.roles.values() if item.get("present"))
    lines = [
        i18n.t(n("title"), run_id=status.run_id),
        i18n.t(n("line_run_id"), run_id=status.run_id),
        i18n.t(n("line_ticker"), ticker=status.ticker or "-"),
        i18n.t(n("line_phase"), phase=_label(i18n, "phase", status.phase)),
        i18n.t(n("line_status"), status=_label(i18n, "status", status.status)),
        i18n.t(
            n("line_evidence"),
            state=i18n.t(
                n("state_ready") if status.evidence.get("ready") else n("state_missing")
            ),
            count=status.evidence.get("count", 0),
        ),
        i18n.t(
            n("line_analysts"),
            done=completed,
            total=len(status.roles),
        ),
        i18n.t(
            n("line_reporter"),
            state=i18n.t(
                n("state_ready")
                if status.reporter.get("ready")
                else n("state_missing")
            ),
        ),
        i18n.t(
            n("line_review"),
            state=i18n.t(
                n("state_ready") if status.review.get("ready") else n("state_missing")
            ),
            verdict=status.review.get("verdict") or "-",
        ),
        i18n.t(
            n("line_final"),
            state=i18n.t(
                n("state_ready") if status.final.get("ready") else n("state_missing")
            ),
            path=status.final.get("path") or "-",
        ),
        i18n.t(
            n("line_attempts"),
            count=status.attempts.get("count", 0),
            latest=status.attempts.get("latest_status") or "-",
        ),
        i18n.t(
            n("line_next_action"),
            action=_label(i18n, "next", status.next_action),
        ),
    ]
    if status.last_error:
        lines.append(i18n.t(n("line_last_error"), error=status.last_error))
    if status.blocked_roles:
        lines.append(
            i18n.t(n("line_blocked"), roles=", ".join(status.blocked_roles))
        )
    return "\n".join(lines)


def run_status_command(args: argparse.Namespace, i18n: I18n) -> int:
    node = "cli.subcommands.status"
    n = lambda key: f"{node}.{key}"
    runs_dir = Path(args.runs_dir) if args.runs_dir else get_env_settings().runs_dir
    run_dir = runs_dir / args.run_id
    if not run_dir.exists():
        print(i18n.t(n("run_missing"), run_id=args.run_id), file=sys.stderr)
        return 1
    try:
        status = inspect_run(run_dir)
    except Exception as exc:
        print(i18n.t(n("failed"), error=exc), file=sys.stderr)
        return 1

    if args.format == "json":
        text = json.dumps(status.to_dict(), ensure_ascii=False, indent=2)
    else:
        text = _format_text(status, i18n)

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(text, encoding="utf-8")
        print(i18n.t(n("saved"), path=output_path))
    else:
        print(text)
    return 0
