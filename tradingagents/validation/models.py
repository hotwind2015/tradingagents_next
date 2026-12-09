"""校验规则模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ValidationIssue:
    """One deterministic rule result."""

    rule_id: str
    severity: str
    message: str
    location: str = ""
    evidence_ids: list[str] = field(default_factory=list)
    blocking: bool = False
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class RuleContext:
    """Runtime context passed to a validation rule."""

    stage: str
    role_id: str
    output: Any = None
    evidence_view: Any = None
    report_text: str = ""
    logger: Any = None
    config: dict[str, Any] = field(default_factory=dict)


@dataclass
class RuleDefinition:
    """A loaded validation rule."""

    rule_id: str
    check: Callable[[RuleContext], list[ValidationIssue]]
    enabled: bool = True
    stage: str = "analyst_output"
    roles: set[str] = field(default_factory=lambda: {"*"})
    evidence_types: set[str] = field(default_factory=set)
    fields: set[str] = field(default_factory=set)
    severity: str = "warning"
    blocking: bool = False
    priority: int = 100
    description: str = ""
    source_path: str = ""
