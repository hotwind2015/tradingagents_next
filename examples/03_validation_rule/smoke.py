"""Offline smoke test for the example validation rule."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rules.no_guaranteed_returns import check  # noqa: E402
from tradingagents.validation.models import RuleContext  # noqa: E402


def main() -> None:
    output = SimpleNamespace(narrative="这只股票必涨，零风险，可以稳赚。")
    issues = check(RuleContext(stage="analyst_output", role_id="example", output=output))
    assert len(issues) == 1
    assert issues[0].rule_id == "no_guaranteed_returns"
    assert issues[0].blocking is True
    print("ok: guaranteed-return language was rejected")

    clean = SimpleNamespace(narrative="基本面稳健，但仍存在估值和需求风险。")
    assert check(RuleContext(stage="analyst_output", role_id="example", output=clean)) == []
    print("ok: normal analytical language passed")


if __name__ == "__main__":
    main()
