"""动态校验规则加载器。

规则来源优先级（后者覆盖同 ID 的前者）：

1. 内置规则 `tradingagents/validation/builtin/`
2. 项目规则 `config/validation_rules/`
3. 插件规则 `plugins/validation_rules/`

支持 YAML 声明式规则和 Python 自定义规则。每条规则都有 ``enabled`` 开关。
"""

from __future__ import annotations

import importlib.util
import logging
import re
from pathlib import Path
from typing import Any, Callable, Iterable

import yaml

from tradingagents.utils import get_i18n
from tradingagents.validation.models import RuleContext, RuleDefinition, ValidationIssue

logger = logging.getLogger(__name__)


def _as_set(value: Any, default: set[str] | None = None) -> set[str]:
    if value is None:
        return set(default or set())
    if isinstance(value, str):
        return {value}
    return {str(item) for item in value}


def _get_field(output: Any, field_name: str) -> Any:
    if hasattr(output, field_name):
        return getattr(output, field_name)
    fields = getattr(output, "fields", {}) or {}
    return fields.get(field_name)


def _required_fields_checker(options: dict[str, Any]) -> Callable:
    fields = [str(item) for item in options.get("fields") or []]

    def check(ctx: RuleContext) -> list[ValidationIssue]:
        issues = []
        for field_name in fields:
            value = _get_field(ctx.output, field_name)
            if value is None or (isinstance(value, (str, list, dict)) and not value):
                issues.append(
                    ValidationIssue(
                        rule_id="",
                        severity="warning",
                        message=get_i18n().t(
                            "validation.loader.required_field_empty",
                            field=field_name,
                        ),
                        location=field_name,
                    )
                )
        return issues

    return check


def _forbidden_terms_checker(options: dict[str, Any]) -> Callable:
    from tradingagents.report.validation import find_forbidden_terms

    terms = [str(item) for item in options.get("terms") or []]
    target = str(options.get("target") or "narrative")

    def check(ctx: RuleContext) -> list[ValidationIssue]:
        text = ""
        if target == "report":
            text = ctx.report_text or ""
        else:
            value = _get_field(ctx.output, target)
            text = value if isinstance(value, str) else ""
        hits = find_forbidden_terms(text, terms)
        return [
            ValidationIssue(
                rule_id="",
                severity="error",
                message=get_i18n().t(
                    "validation.loader.forbidden_term_found", term=term
                ),
                location=target,
            )
            for term in hits
        ]

    return check


def _data_ref_status_checker(options: dict[str, Any]) -> Callable:
    allowed = set(options.get("allowed") or ["verified", "partial"])

    def check(ctx: RuleContext) -> list[ValidationIssue]:
        fields = getattr(ctx.output, "fields", {}) or {}
        validation = fields.get("data_ref_validation") or {}
        status = validation.get("status")
        if status and status not in allowed:
            return [
                ValidationIssue(
                    rule_id="",
                    severity=str(options.get("severity") or "error"),
                    message=get_i18n().t(
                        "validation.loader.data_ref_status", status=status
                    ),
                    location="data_ref_validation",
                    blocking=bool(options.get("blocking", False)),
                )
            ]
        return []

    return check


def _narrative_regex_checker(options: dict[str, Any]) -> Callable:
    pattern = str(options.get("pattern") or "")
    if not pattern:
        raise ValueError(
            get_i18n().t("validation.loader.pattern_required")
        )

    def check(ctx: RuleContext) -> list[ValidationIssue]:
        value = _get_field(ctx.output, "narrative")
        text = value if isinstance(value, str) else ""
        if re.search(pattern, text):
            return [
                ValidationIssue(
                    rule_id="",
                    severity="warning",
                    message=get_i18n().t(
                        "validation.loader.narrative_pattern", pattern=pattern
                    ),
                    location="narrative",
                )
            ]
        return []

    return check


_YAML_CHECKERS: dict[str, Callable[[dict[str, Any]], Callable]] = {
    "required_fields": _required_fields_checker,
    "forbidden_terms": _forbidden_terms_checker,
    "data_ref_status": _data_ref_status_checker,
    "narrative_regex": _narrative_regex_checker,
}


def _load_yaml_rule(path: Path) -> RuleDefinition | None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(
            get_i18n().t("validation.loader.yaml_mapping", path=path)
        )
    rule_id = str(data.get("id") or "").strip()
    if not rule_id:
        raise ValueError(
            get_i18n().t("validation.loader.yaml_missing_id", path=path)
        )
    rule_type = str(data.get("type") or "").strip()
    factory = _YAML_CHECKERS.get(rule_type)
    if factory is None:
        raise ValueError(
            get_i18n().t(
                "validation.loader.unknown_rule_type",
                rule_type=rule_type,
                path=path,
            )
        )
    options = data.get("options") or {}
    if not isinstance(options, dict):
        raise ValueError(
            get_i18n().t("validation.loader.options_mapping", path=path)
        )
    check = factory(options)
    rule = RuleDefinition(
        rule_id=rule_id,
        check=check,
        enabled=bool(data.get("enabled", True)),
        stage=str(data.get("stage") or "analyst_output"),
        roles=_as_set(data.get("roles"), {"*"}),
        evidence_types=_as_set(data.get("evidence_types")),
        fields=_as_set(data.get("fields")),
        severity=str(data.get("severity") or "warning"),
        blocking=bool(data.get("blocking", False)),
        priority=int(data.get("priority", 100)),
        description=str(data.get("description") or ""),
        source_path=str(path),
    )
    return rule


def _load_python_rule(path: Path) -> RuleDefinition | None:
    module_name = f"tradingagents_dynamic_rule_{path.stem}_{abs(hash(path))}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ValueError(
            get_i18n().t("validation.loader.cannot_load", path=path)
        )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    rule_id = str(getattr(module, "RULE_ID", "") or "").strip()
    check = getattr(module, "check", None)
    if not rule_id or not callable(check):
        raise ValueError(
            get_i18n().t("validation.loader.python_rule_contract", path=path)
        )
    return RuleDefinition(
        rule_id=rule_id,
        check=check,
        enabled=bool(getattr(module, "ENABLED", True)),
        stage=str(getattr(module, "STAGE", "analyst_output")),
        roles=_as_set(getattr(module, "ROLES", None), {"*"}),
        evidence_types=_as_set(getattr(module, "EVIDENCE_TYPES", None)),
        fields=_as_set(getattr(module, "FIELDS", None)),
        severity=str(getattr(module, "SEVERITY", "warning")),
        blocking=bool(getattr(module, "BLOCKING", False)),
        priority=int(getattr(module, "PRIORITY", 100)),
        description=str(getattr(module, "DESCRIPTION", "")),
        source_path=str(path),
    )


def _builtin_rules() -> list[RuleDefinition]:
    from tradingagents.validation.builtin import data_refs as data_refs_rule

    return [
        RuleDefinition(
            rule_id=data_refs_rule.RULE_ID,
            check=data_refs_rule.check,
            enabled=data_refs_rule.ENABLED,
            stage=data_refs_rule.STAGE,
            roles=_as_set(data_refs_rule.ROLES, {"*"}),
            evidence_types=_as_set(getattr(data_refs_rule, "EVIDENCE_TYPES", None)),
            fields=_as_set(getattr(data_refs_rule, "FIELDS", None), {"data_refs"}),
            severity=data_refs_rule.SEVERITY,
            blocking=data_refs_rule.BLOCKING,
            priority=data_refs_rule.PRIORITY,
            description=data_refs_rule.DESCRIPTION,
            source_path=data_refs_rule.__file__,
        )
    ]


def _load_directory(
    directory: Path,
    loaded: dict[str, RuleDefinition],
) -> None:
    if not directory.exists() or not directory.is_dir():
        return
    for path in sorted(directory.iterdir()):
        if path.name.startswith("."):
            continue
        try:
            if path.suffix.lower() in {".yaml", ".yml"}:
                rule = _load_yaml_rule(path)
            elif path.suffix.lower() == ".py":
                rule = _load_python_rule(path)
            else:
                continue
        except Exception as exc:
            logger.error(
                get_i18n().t(
                    "validation.loader.load_failed", path=path, error=exc
                )
            )
            continue
        if rule is not None:
            loaded[rule.rule_id] = rule


def load_rules(
    extra_dirs: Iterable[str | Path] | None = None,
    disabled_ids: Iterable[str] | None = None,
) -> list[RuleDefinition]:
    """Load built-in, project, and plugin validation rules."""
    loaded: dict[str, RuleDefinition] = {}
    for rule in _builtin_rules():
        loaded[rule.rule_id] = rule

    directories = [
        Path("config") / "validation_rules",
        Path("plugins") / "validation_rules",
    ]
    if extra_dirs:
        directories.extend(Path(item) for item in extra_dirs)
    for directory in directories:
        _load_directory(directory, loaded)

    disabled = {str(item) for item in disabled_ids or []}
    rules = []
    for rule in loaded.values():
        if rule.rule_id in disabled:
            rule.enabled = False
        rules.append(rule)
    return rules
