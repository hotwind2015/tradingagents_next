"""校验仅报告模式（不拦截下游）的开关测试。"""

from __future__ import annotations

from types import SimpleNamespace

from tradingagents.validation import RuleContext, RuleEngine
from tradingagents.validation.engine import blocking_enforced
from tradingagents.validation.models import RuleDefinition, ValidationIssue


def _blocking_rule() -> RuleDefinition:
    def check(ctx):
        return [
            ValidationIssue(
                rule_id="blocking_rule",
                severity="error",
                message="always fails",
                blocking=True,
            )
        ]

    return RuleDefinition(
        rule_id="blocking_rule",
        check=check,
        stage="analyst_output",
        roles={"*"},
        severity="error",
        blocking=True,
    )


def _ctx(fields=None):
    return RuleContext(
        stage="analyst_output",
        role_id="market_analyst",
        output=SimpleNamespace(fields=fields or {}, narrative=""),
    )


def test_blocking_enforced_reads_env(monkeypatch):
    monkeypatch.setenv("TRADINGAGENTS_VALIDATION_BLOCKING", "1")
    assert blocking_enforced() is True
    monkeypatch.setenv("TRADINGAGENTS_VALIDATION_BLOCKING", "0")
    assert blocking_enforced() is False
    monkeypatch.setenv("TRADINGAGENTS_VALIDATION_BLOCKING", "false")
    assert blocking_enforced() is False


def test_engine_can_report_without_blocking():
    enforcing = RuleEngine([_blocking_rule()], enforce_blocking=True).run(
        "analyst_output", _ctx()
    )
    reporting_only = RuleEngine(
        [_blocking_rule()], enforce_blocking=False
    ).run("analyst_output", _ctx())

    assert enforcing[0].blocking is True
    assert reporting_only[0].blocking is False
    assert reporting_only[0].severity == "error"
