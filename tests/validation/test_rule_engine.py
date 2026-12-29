"""动态校验规则加载与执行测试。"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from tradingagents.validation import RuleContext, RuleEngine, load_rules


class FakeOutput:
    def __init__(self, **fields):
        self.fields = fields
        self.narrative = fields.pop("narrative", "")


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def test_load_rules_includes_builtin_and_skips_disabled(tmp_path):
    _write(
        tmp_path / "require_narrative.yaml",
        """
id: require_narrative
enabled: true
stage: analyst_output
roles: ["*"]
type: required_fields
options:
  fields: ["narrative"]
""",
    )
    _write(
        tmp_path / "disabled.yaml",
        """
id: disabled_rule
enabled: false
type: required_fields
options:
  fields: ["narrative"]
""",
    )
    rules = load_rules(extra_dirs=[tmp_path])
    by_id = {rule.rule_id: rule for rule in rules}
    assert "data_refs" in by_id
    assert by_id["require_narrative"].enabled is True
    assert by_id["disabled_rule"].enabled is False


def test_yaml_rule_scope_filters_roles(tmp_path):
    _write(
        tmp_path / "news_only.yaml",
        """
id: news_only
enabled: true
stage: analyst_output
roles: ["news_analyst"]
severity: error
type: required_fields
options:
  fields: ["missing"]
""",
    )
    rules = load_rules(extra_dirs=[tmp_path])
    output = FakeOutput(narrative="ok")
    engine = RuleEngine(rules)

    news_issues = engine.run(
        "analyst_output",
        RuleContext(stage="analyst_output", role_id="news_analyst", output=output),
    )
    market_issues = engine.run(
        "analyst_output",
        RuleContext(stage="analyst_output", role_id="market_analyst", output=output),
    )

    assert any(issue.rule_id == "news_only" for issue in news_issues)
    assert not any(issue.rule_id == "news_only" for issue in market_issues)


def test_python_rules_run_in_priority_then_id_order(tmp_path):
    _write(
        tmp_path / "late.py",
        """
from tradingagents.validation.models import ValidationIssue

RULE_ID = "late_rule"
PRIORITY = 20
STAGE = "analyst_output"
ROLES = ["*"]

def check(ctx):
    return [ValidationIssue(rule_id="", severity="warning", message="late")]
""",
    )
    _write(
        tmp_path / "early.py",
        """
from tradingagents.validation.models import ValidationIssue

RULE_ID = "early_rule"
PRIORITY = 5
STAGE = "analyst_output"
ROLES = ["*"]

def check(ctx):
    return [ValidationIssue(rule_id="", severity="warning", message="early")]
""",
    )
    rules = load_rules(extra_dirs=[tmp_path], disabled_ids=["data_refs"])
    engine = RuleEngine(rules)
    issues = engine.run(
        "analyst_output",
        RuleContext(
            stage="analyst_output",
            role_id="market_analyst",
            output=FakeOutput(narrative="ok"),
        ),
    )
    messages = [issue.message for issue in issues]
    assert messages.index("early") < messages.index("late")
