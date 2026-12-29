"""plan CLI 测试。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from tradingagents.cli.commands.plan import run_plan_command
from tradingagents.utils import I18n


def test_plan_command_writes_derived_plan(tmp_path):
    output = tmp_path / "plan.json"
    args = SimpleNamespace(
        config=Path("config/default.yaml"),
        plugin_dir=[],
        set=["roles.project_manager.args.orchestration.analyst_mode=auto"],
        format="json",
        output=str(output),
    )

    code = run_plan_command(args, I18n("en-US"))

    assert code == 0
    plan = json.loads(output.read_text(encoding="utf-8"))
    assert plan["mode"] == "auto"
    assert plan["initial_ready"] == [
        "market_analyst",
        "sentiment_analyst",
        "news_analyst",
        "fundamentals_analyst",
    ]
    assert plan["dependencies"]["risk_manager"] == [
        "fundamentals_analyst",
        "market_analyst",
        "news_analyst",
        "research_manager",
        "sentiment_analyst",
        "trader",
    ]
