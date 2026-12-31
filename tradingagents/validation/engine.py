"""校验规则执行引擎。"""

from __future__ import annotations

import logging
import os
from dataclasses import asdict
from typing import Any, Iterable

from tradingagents.validation.loader import load_rules
from tradingagents.validation.models import RuleContext, RuleDefinition, ValidationIssue
from tradingagents.utils import get_i18n

logger = logging.getLogger(__name__)

_FALSE_VALUES = {"0", "false", "no", "off"}
_validation_only_warned = False


def blocking_enforced() -> bool:
    """Whether validation issues may block downstream roles.

    Controlled by ``TRADINGAGENTS_VALIDATION_BLOCKING`` (default: enabled).
    The value may come from the process environment or ``.env``.
    Set it to ``0``/``false`` to run rules for diagnostics only.
    """
    raw = os.getenv("TRADINGAGENTS_VALIDATION_BLOCKING")
    if raw is None:
        try:
            from tradingagents.config.settings import get_dynamic_env

            raw = get_dynamic_env("validation_blocking")
        except Exception:
            raw = None
    if raw is None:
        return True
    return str(raw).strip().lower() not in _FALSE_VALUES


class RuleEngine:
    """Run enabled rules in priority then rule_id order."""

    def __init__(self, rules: Iterable[RuleDefinition], enforce_blocking: bool = True):
        self.rules = list(rules)
        self.enforce_blocking = enforce_blocking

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
                    get_i18n().t(
                        "validation.engine.rule_failed",
                        rule_id=rule.rule_id,
                        role_id=ctx.role_id,
                        error=exc,
                    )
                )
                issues.append(
                    ValidationIssue(
                        rule_id=rule.rule_id,
                        severity="error",
                        message=get_i18n().t("validation.engine.issue_rule_failed", error=exc),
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
                if not self.enforce_blocking:
                    issue.blocking = False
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
    enforce_blocking = blocking_enforced()
    engine = RuleEngine(rules, enforce_blocking=enforce_blocking)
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
    if enforce_blocking:
        blocking = any(issue.blocking for issue in issues)
    else:
        blocking = False
        data_ref_validation = fields.get("data_ref_validation")
        if isinstance(data_ref_validation, dict):
            data_ref_validation["downstream_allowed"] = True
    if any(issue.severity == "error" for issue in issues) or blocking:
        status = "failed"
    elif issues:
        status = "warning"
    else:
        status = "passed"
    if not enforce_blocking and status == "failed":
        # Validation-only mode: keep the findings visible without the "failed" gate.
        status = "warning"
    summary = {
        "status": status,
        "blocking": blocking,
        "downstream_allowed": not blocking,
        "issues": [asdict(issue) for issue in issues],
        "rule_count": len(engine._selected(stage, role_id)),
    }
    fields["rule_validation"] = summary
    global _validation_only_warned
    if not enforce_blocking and not _validation_only_warned:
        _validation_only_warned = True
        logger.warning(
            get_i18n().t("validation.engine.validation_only_active")
        )
    blocking_issues = [
        issue
        for issue in issues
        if issue.blocking or (enforce_blocking and issue.severity == "error")
    ]
    if not log:
        return summary
    if blocking_issues:
        lines = [get_i18n().t("validation.engine.validation_rejected", role_id=role_id)]
        for issue in blocking_issues:
            lines.append(f"  - {issue.rule_id}: {issue.message}")
        logger.warning("\n".join(lines))
    elif issues:
        logger.warning(
            get_i18n().t(
                "validation.engine.validation_summary",
                role_id=role_id,
                status=summary["status"],
                count=len(issues),
            )
        )
    return summary
