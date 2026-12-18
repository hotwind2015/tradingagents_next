"""adjust 子命令：人工修正分析师 data_refs 并失效下游缓存。"""

from __future__ import annotations

import argparse
import sys

from tradingagents.config.settings import get_env_settings
from tradingagents.run.adjustments import (
    TEXT_FIELDS,
    apply_adjustment_file,
    apply_data_ref_adjustment,
    apply_text_adjustment,
)
from tradingagents.run.run_lock import (
    RunLock,
    RunLockedError,
    append_run_log,
)
from tradingagents.utils import I18n


def add_adjust_subparser(
    subparsers: argparse._SubParsersAction,
    i18n: I18n,
) -> None:
    node = "cli.subcommands.adjust"
    n = lambda key: f"{node}.{key}"

    parser = subparsers.add_parser(
        "adjust",
        help=i18n.t(n("help")),
        description=i18n.t(n("help")),
    )
    parser.add_argument("--run-id", required=True, help=i18n.t(n("run_id_help")))
    parser.add_argument("--file", help=i18n.t(n("file_help")))
    parser.add_argument("--role", help=i18n.t(n("role_help")))
    parser.add_argument("--ref-id", help=i18n.t(n("ref_id_help")))
    parser.add_argument(
        "--field",
        choices=[
            "value",
            "unit",
            "period",
            "basis",
            "metric",
            "evidence_ids",
            "quote",
            "source_path",
            "formula",
            "inputs",
            "narrative",
            "research_conclusion",
            "bull_case",
            "bear_case",
            "risk_assessment",
            "aggressive_view",
            "conservative_view",
            "neutral_view",
            "market_outlook",
            "draft_report",
        ],
        help=i18n.t(n("field_help")),
    )
    parser.add_argument("--new-value", help=i18n.t(n("new_value_help")))
    parser.add_argument("--new-unit", help=i18n.t(n("new_unit_help")))
    parser.add_argument("--old-text", help=i18n.t(n("old_text_help")))
    parser.add_argument("--reason", help=i18n.t(n("reason_help")))
    parser.add_argument(
        "--evidence-id",
        action="append",
        default=[],
        help=i18n.t(n("evidence_id_help")),
    )
    parser.add_argument("--author", default="user", help=i18n.t(n("author_help")))
    parser.add_argument(
        "--allow-unverified",
        action="store_true",
        help=i18n.t(n("allow_unverified_help")),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=i18n.t(n("dry_run_help")),
    )


def run_adjust_command(args: argparse.Namespace, i18n: I18n) -> int:
    node = "cli.subcommands.adjust"
    n = lambda key: f"{node}.{key}"
    try:
        run_dir = get_env_settings().runs_dir / args.run_id
        lock = RunLock(run_dir)
        if run_dir.exists():
            try:
                lock.acquire()
            except RunLockedError as exc:
                message = i18n.t(
                    n("run_active"),
                    run_id=args.run_id,
                    holder=exc.describe_holder() or "-",
                )
                append_run_log(run_dir, message)
                print(message, file=sys.stderr)
                return 1
        try:
            if args.file:
                result = apply_adjustment_file(
                    run_dir=run_dir,
                    file_path=args.file,
                    author=args.author,
                    dry_run=args.dry_run,
                )
                message_key = "batch_dry_run" if result["dry_run"] else "batch_applied"
                print(
                    i18n.t(
                        n(message_key),
                        count=len(result["results"]),
                        path=result["source_file"],
                    )
                )
                for index, item in enumerate(result["results"], start=1):
                    adjustment = item["adjustment"]
                    print(
                        i18n.t(
                            n("batch_item"),
                            index=index,
                            adjustment_id=adjustment["adjustment_id"],
                            role_id=adjustment["role_id"],
                            field=adjustment["field"],
                            old=adjustment["old"],
                            new=adjustment["new"],
                        )
                    )
                    removed = item.get("removed_outputs") or []
                    if removed:
                        print(i18n.t(n("invalidated"), roles=", ".join(removed)))
                return 0

            if not args.role or not args.field or not args.new_value or not args.reason:
                raise ValueError(
                    "--role, --field, --new-value and --reason are required"
                )
            if args.field in TEXT_FIELDS:
                if not args.old_text:
                    raise ValueError("--old-text is required for text fields")
                result = apply_text_adjustment(
                    run_dir=run_dir,
                    role_id=args.role,
                    field=args.field,
                    old_text=args.old_text,
                    new_text=args.new_value,
                    reason=args.reason,
                    author=args.author,
                    dry_run=args.dry_run,
                )
                adjustment = result["adjustment"]
                message_key = (
                    "text_dry_run" if result["dry_run"] else "text_applied"
                )
                print(
                    i18n.t(
                        n(message_key),
                        adjustment_id=adjustment["adjustment_id"],
                        role_id=adjustment["role_id"],
                        field=adjustment["field"],
                        occurrences=adjustment["occurrences"],
                        old=adjustment["old"],
                        new=adjustment["new"],
                    )
                )
            else:
                if not args.ref_id:
                    raise ValueError("--ref-id is required for data_ref fields")
                result = apply_data_ref_adjustment(
                    run_dir=run_dir,
                    role_id=args.role,
                    ref_id=args.ref_id,
                    field=args.field,
                    new_value=args.new_value,
                    reason=args.reason,
                    evidence_ids=args.evidence_id or None,
                    author=args.author,
                    allow_unverified=args.allow_unverified,
                    dry_run=args.dry_run,
                    confirmed=bool(args.allow_unverified),
                    new_unit=args.new_unit,
                )
                adjustment = result["adjustment"]
                message_key = "dry_run" if result["dry_run"] else "applied"
                print(
                    i18n.t(
                        n(message_key),
                        adjustment_id=adjustment["adjustment_id"],
                        role_id=adjustment["role_id"],
                        ref_id=adjustment["ref_id"],
                        field=adjustment["field"],
                        old=adjustment["old"],
                        new=adjustment["new"],
                    )
                )
            removed = result.get("removed_outputs") or []
            if removed:
                print(i18n.t(n("invalidated"), roles=", ".join(removed)))
            return 0
        finally:
            lock.release()
    except Exception as exc:
        print(i18n.t(n("failed"), error=exc), file=sys.stderr)
        return 1
