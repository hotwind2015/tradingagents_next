"""合并后配置的角色契约校验。"""

from __future__ import annotations

from dataclasses import dataclass, field

from tradingagents.models.recipe import Recipe
from tradingagents.providers.registry import (
    available_evidence_types as get_available_evidence_types,
)


@dataclass
class ConfigValidationResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def validate_config(
    config: Recipe,
    available_evidence_types: set[str] | None = None,
) -> ConfigValidationResult:
    """校验合并配置中的 team/role consumes/produces 契约。"""
    result = ConfigValidationResult()

    provider_provided = get_available_evidence_types()
    declared_types = set(config.data.provider_chain.keys())

    for evidence_type in sorted(declared_types - provider_provided):
        result.warnings.append(
            f"Config declares evidence type {evidence_type!r} in provider_chain, "
            f"but no registered provider provides it. "
            f"Available types: {sorted(provider_provided)}"
        )

    unused_types = provider_provided - declared_types
    if unused_types:
        result.warnings.append(
            "Registered providers offer these evidence types but they are not "
            f"used in provider_chain: {sorted(unused_types)}"
        )

    all_role_produces: set[str] = set()
    for role in config.roles.values():
        all_role_produces.update(role.produces)
    all_available = provider_provided | all_role_produces

    if available_evidence_types is not None:
        for evidence_type in sorted(declared_types - available_evidence_types):
            result.errors.append(
                f"no registered provider supplies evidence type: {evidence_type!r}"
            )

    produced: set[str] = set()
    for role_id in config.team.analysts:
        role = config.roles.get(role_id)
        if role is None:
            result.errors.append(
                f"Role id '{role_id}' referenced in team.analysts is not "
                "defined in the roles pool."
            )
            continue
        for evidence_type in role.consumes:
            if evidence_type not in all_available:
                result.errors.append(
                    f"role {role_id!r} consumes {evidence_type!r} but no provider "
                    "or upstream role produces it"
                )
        produced.update(role.produces)

    pm_id = config.team.project_manager
    pm = config.roles.get(pm_id)
    if pm is None:
        result.errors.append(
            f"PM id '{pm_id}' referenced in team.project_manager is not "
            "defined in the roles pool."
        )
    else:
        for evidence_type in pm.consumes:
            if evidence_type not in produced:
                result.errors.append(
                    f"project_manager requires {evidence_type!r} but no analyst "
                    "produces it"
                )

    return result
