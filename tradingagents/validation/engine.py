"""校验规则执行引擎。"""

from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Any, Iterable

from tradingagents.validation.loader import load_rules
from tradingagents.validation.models import RuleContext, RuleDefinition, ValidationIssue

logger = logging.getLogger(__name__)


class RuleEngine:
    """Run enabled rules in priority then rule_id order."""

    def __init__(self, rules: Iterable[RuleDefinition]):
        self.rules = list(rules)

    def _selected(self, stage: str, role_id: str) -> list[RuleDefinition]:
        selected = [
            rule
            for rule in self.rules
            if rule.enabled
            and rule.stage == stage
            and ("*" in rule.roles or role_id in rule.roles)
        ]
        selected.sort(key=lambda rule: (rule.priority, rule.rule_id))
        return selected

    def run(self, stage: str, ctx: RuleContext) -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []
        for rule in self._selected(stage, ctx.role_id):
            try:
                results = rule.check(ctx) or []
            except Exception as exc:
                logger.error(
                    "Validation rule %s failed for %s: %s",
                    rule.rule_id,
                    ctx.role_id,
                    exc,
                )
                issues.append(
                    ValidationIssue(
                        rule_id=rule.rule_id,
                        severity="error",
                        message=f"rule failed: {exc}",
                        blocking=False,
                    )
                )
                continue
            for issue in results:
                if not issue.rule_id:
                    issue.rule_id = rule.rule_id
                if not issue.severity:
                    issue.severity = rule.severity
                if rule.blocking and issue.severity == "error":
                    issue.blocking = True
                issues.append(issue)
        return issues


def run_validation_rules(
    output: Any,
    evidence_view: Any,
    role_id: str,
    *,
    stage: str = "analyst_output",
    logger_instance: Any = None,
    disabled_ids: Iterable[str] | None = None,
    extra_dirs: Iterable[str] | None = None,
    report_text: str = "",
    config: dict[str, Any] | None = None,
    log: bool = True,
) -> dict[str, Any] | None:
    """Run all applicable rules and persist a ``rule_validation`` summary."""
    fields = getattr(output, "fields", None)
    if not isinstance(fields, dict):
        return None
    rules = load_rules(extra_dirs=extra_dirs, disabled_ids=disabled_ids)
    engine = RuleEngine(rules)
    ctx = RuleContext(
        stage=stage,
        role_id=role_id,
        output=output,
        evidence_view=evidence_view,
        report_text=report_text,
        logger=logger_instance or logger,
        config=config or {},
    )
    issues = engine.run(stage, ctx)
    blocking = any(issue.blocking for issue in issues)
    if any(issue.severity == "error" for issue in issues) or blocking:
        status = "failed"
    elif issues:
        status = "warning"
    else:
        status = "passed"
    summary = {
        "status": status,
        "blocking": blocking,
        "downstream_allowed": not blocking,
        "issues": [asdict(issue) for issue in issues],
        "rule_count": len(engine._selected(stage, role_id)),
    }
    fields["rule_validation"] = summary
    blocking_issues = [
        issue for issue in issues if issue.blocking or issue.severity == "error"
    ]
    if not log:
        return summary
    if blocking_issues:
        lines = [f"{role_id} validation rejected:"]
        for issue in blocking_issues:
            lines.append(f"  - {issue.rule_id}: {issue.message}")
        logger.warning("\n".join(lines))
    elif issues:
        logger.warning(
            "%s validation: %s (%s issue(s)); see role output for details",
            role_id,
            summary["status"],
            len(issues),
        )
    return summary
