"""selftest 子命令：运行离线流程回归并输出格式化报告。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tradingagents.run.flow_selftest import render_markdown, run_flow_suite
from tradingagents.utils import I18n


def add_selftest_subparser(
    subparsers: argparse._SubParsersAction,
    i18n: I18n,
) -> None:
    node = "cli.subcommands.selftest"
    n = lambda key: f"{node}.{key}"

    parser = subparsers.add_parser(
        "selftest",
        help=i18n.t(n("help")),
        description=i18n.t(n("help")),
    )
    parser.add_argument(
        "--suite",
        choices=["flow"],
        default="flow",
        help=i18n.t(n("suite_help")),
    )
    parser.add_argument(
        "--format",
        choices=["markdown", "json"],
        default="markdown",
        help=i18n.t(n("format_help")),
    )
    parser.add_argument("--output", help=i18n.t(n("output_help")))
    parser.add_argument("--workdir", help=i18n.t(n("workdir_help")))


def run_selftest_command(args: argparse.Namespace, i18n: I18n) -> int:
    node = "cli.subcommands.selftest"
    n = lambda key: f"{node}.{key}"
    if args.suite != "flow":
        print(i18n.t(n("unknown_suite"), suite=args.suite), file=sys.stderr)
        return 1
    result = run_flow_suite(workdir=args.workdir)
    if args.format == "json":
        text = json.dumps(result.to_dict(), ensure_ascii=False, indent=2)
    else:
        text = render_markdown(result)

    summary = result.summary
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(text, encoding="utf-8")
        print(i18n.t(n("saved"), path=output_path))
    else:
        print(text)

    if summary["failed"]:
        print(
            i18n.t(
                n("failed"),
                failed=summary["failed"],
                total=summary["total"],
            ),
            file=sys.stderr,
        )
        return 1
    print(i18n.t(n("passed"), total=summary["total"]))
    return 0
