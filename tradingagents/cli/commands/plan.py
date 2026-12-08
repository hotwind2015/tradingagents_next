"""只读展示 PM 分析师编排计划。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from tradingagents.cli.commands.run import parse_set_args
from tradingagents.roles.project_manager import ProjectManager
from tradingagents.run.orchestrator import load_config
from tradingagents.run.plugin_manager import PluginManager
from tradingagents.run.role_contracts import fill_role_contracts
from tradingagents.utils import I18n


def add_plan_subparser(
    subparsers: argparse._SubParsersAction,
    i18n: I18n,
) -> None:
    """注册 plan 子命令。"""
    node = "cli.subcommands.plan"
    n = lambda k: f"{node}.{k}"

    parser = subparsers.add_parser(
        "plan",
        help=i18n.t(n("help")),
        description=i18n.t(n("help")),
    )
    parser.add_argument("--config", type=Path, help=i18n.t(n("config_help")))
    parser.add_argument(
        "--plugin-dir",
        action="append",
        default=[],
        help=i18n.t("cli.plugin_dir_help"),
    )
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help=i18n.t("cli.set_help"),
    )
    parser.add_argument(
        "--format",
        choices=["table", "json"],
        default="table",
        help=i18n.t(n("format_help")),
    )
    parser.add_argument("--output", help=i18n.t(n("output_help")))


def run_plan_command(args: argparse.Namespace, i18n: I18n) -> int:
    """加载配方并展示推导出的分析师编排计划。"""
    node = "cli.subcommands.plan"
    n = lambda k: f"{node}.{k}"

    try:
        overrides = parse_set_args(args.set, i18n)
        config = load_config(args.config, overrides)
        plugin_manager = PluginManager()
        plugin_manager.discover_all(
            [Path(directory) for directory in (args.plugin_dir or [])]
        )
        fill_role_contracts(config, plugin_manager)
    except Exception as exc:
        print(i18n.t(n("load_failed"), error=exc), file=sys.stderr)
        return 1

    pm_id = config.team.project_manager
    pm_spec = config.roles.get(pm_id)
    if pm_spec is None:
        print(i18n.t(n("pm_missing"), role_id=pm_id), file=sys.stderr)
        return 1

    manager = ProjectManager()
    try:
        manager.configure(pm_spec.args)
    except Exception as exc:
        print(i18n.t(n("load_failed"), error=exc), file=sys.stderr)
        return 1
    orchestration = manager.orchestration
    plan = ProjectManager.build_orchestration_plan(
        config,
        orchestration.analyst_mode,
        orchestration.max_parallel,
        orchestration.respect_dependencies,
    )

    rendered = (
        json.dumps(plan, ensure_ascii=False, indent=2, default=str)
        if args.format == "json"
        else _render_plan(plan, i18n)
    )
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf-8")
        print(i18n.t(n("report_saved"), path=output_path))
    else:
        print(rendered)
    return 0


def _render_plan(plan: dict[str, Any], i18n: I18n) -> str:
    n = lambda k: f"cli.subcommands.plan.{k}"
    lines = [
        i18n.t(n("title")),
        i18n.t(n("mode"), mode=plan["mode"]),
        i18n.t(n("max_parallel"), value=plan["max_parallel"]),
        i18n.t(
            n("respect_dependencies"),
            value=plan["respect_dependencies"],
        ),
        i18n.t(
            n("analyst_order"),
            roles=", ".join(plan.get("analyst_order") or []) or "-",
        ),
        i18n.t(
            n("initial_ready"),
            roles=", ".join(plan.get("initial_ready") or []) or "-",
        ),
    ]

    lines.append("")
    lines.append(i18n.t(n("dependency_levels")))
    for index, level in enumerate(plan.get("dependency_levels") or [], start=1):
        lines.append(f"  {index}. {', '.join(level)}")

    dependencies = {
        role_id: deps
        for role_id, deps in (plan.get("dependencies") or {}).items()
        if deps
    }
    lines.append("")
    lines.append(i18n.t(n("dependencies")))
    if dependencies:
        for role_id, deps in dependencies.items():
            lines.append(f"  {role_id} <- {', '.join(deps)}")
    else:
        lines.append(f"  {i18n.t(n('no_dependencies'))}")
    return "\n".join(lines)
