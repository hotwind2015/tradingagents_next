from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tradingagents.cli.commands.adjust import add_adjust_subparser, run_adjust_command
from tradingagents.cli.commands.evidence import add_evidence_subparser, run_evidence_command
from tradingagents.cli.commands.feedback import (
    add_feedback_subparser,
    run_feedback_command,
)
from tradingagents.cli.commands.plan import add_plan_subparser, run_plan_command
from tradingagents.cli.commands.run import add_run_subparser, run_run_command
from tradingagents.cli.commands.selftest import (
    add_selftest_subparser,
    run_selftest_command,
)
from tradingagents.cli.commands.status import (
    add_status_subparser,
    run_status_command,
)
from tradingagents.cli.commands.validation import (
    add_validation_subparser,
    run_validation_command,
)
from tradingagents.config.languages import normalize_language
from tradingagents.config.settings import get_env_settings
from tradingagents.run.orchestrator import Orchestrator
from tradingagents.utils import I18n, get_i18n, set_i18n
from tradingagents.utils.debug import set_debug, is_debug


def _requested_language(argv: list[str]) -> str:
    """解析 CLI/环境变量中的语言参数，归一为 canonical 码；未知语言显式报错。"""
    for index, item in enumerate(argv):
        if item == "--lang" and index + 1 < len(argv):
            return normalize_language(argv[index + 1])
        if item.startswith("--lang="):
            return normalize_language(item.partition("=")[2])
    return normalize_language(get_env_settings().lang)


def _build_parser(i18n: I18n) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=i18n.t("cli.description"))
    parser.add_argument("--lang", help=i18n.t("cli.lang_help"))
    parser.add_argument("--debug", action="store_true", help=i18n.t("cli.debug_help"))
    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
        title=i18n.t("cli.commands"),
    )

    # run 子命令
    add_run_subparser(subparsers, i18n)

    # evidence 子命令组
    add_evidence_subparser(subparsers, i18n)

    # 跨 run 数据反馈汇总
    add_feedback_subparser(subparsers, i18n)

    # 分析师编排计划
    add_plan_subparser(subparsers, i18n)

    # 人工修正分析师 data_refs
    add_adjust_subparser(subparsers, i18n)

    # 校验结果汇总与修正建议
    add_validation_subparser(subparsers, i18n)

    # 只读流程状态
    add_status_subparser(subparsers, i18n)

    # 离线流程回归
    add_selftest_subparser(subparsers, i18n)

    return parser


def main():
    argv = sys.argv[1:]
    try:
        requested_lang = _requested_language(argv)
    except ValueError as exc:
        # 与 argparse 参数错误一致的退出码（2），未知语言不静默回退。
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
    set_i18n(requested_lang)
    i18n = get_i18n()
    parser = _build_parser(i18n)
    args = parser.parse_args(argv)

    # Set global debug flag
    set_debug(args.debug)

    if args.command == "run":
        sys.exit(run_run_command(args, i18n))
    elif args.command == "evidence":
        sys.exit(run_evidence_command(args, i18n))
    elif args.command == "feedback":
        sys.exit(run_feedback_command(args, i18n))
    elif args.command == "plan":
        sys.exit(run_plan_command(args, i18n))
    elif args.command == "adjust":
        sys.exit(run_adjust_command(args, i18n))
    elif args.command == "validation":
        sys.exit(run_validation_command(args, i18n))
    elif args.command == "status":
        sys.exit(run_status_command(args, i18n))
    elif args.command == "selftest":
        sys.exit(run_selftest_command(args, i18n))


if __name__ == "__main__":
    main()