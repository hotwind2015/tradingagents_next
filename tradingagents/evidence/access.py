"""计算角色在运行时的证据引用范围与只读访问范围。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field


EvidenceAccessMode = Literal[
    "none",
    "own",
    "upstream_direct",
    "upstream_transitive",
    "all",
]
_UPSTREAM_MODES = {"upstream_direct", "upstream_transitive"}


class EvidenceAccessConfig(BaseModel):
    """角色证据访问策略；只声明策略，不声明具体 evidence ID。"""

    model_config = ConfigDict(extra="forbid")

    mode: EvidenceAccessMode | None = None
    max_reads: int = Field(20, ge=1, le=100)
    lineage_depth: int = Field(1, ge=0, le=3)


@dataclass
class EvidenceScope:
    role_id: str
    configured_mode: str | None
    mode: str
    direct_ids: list[str] = field(default_factory=list)
    inherited_ids: list[str] = field(default_factory=list)
    citation_ids: list[str] = field(default_factory=list)
    read_ids: list[str] = field(default_factory=list)
    upstream_roles: list[str] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    read_truncated: bool = False

    @property
    def is_upstream_mode(self) -> bool:
        return self.mode in _UPSTREAM_MODES

    @property
    def has_readable_evidence(self) -> bool:
        return bool(self.read_ids)


def resolve_evidence_access(
    *,
    role_id: str,
    role_args: Mapping[str, Any] | None,
    recipe: Any,
    prior_outputs: Mapping[str, Any] | None,
    evidence_items: Iterable[Any],
) -> EvidenceScope:
    """按 role args、team 图和上游输出计算本角色的证据范围。"""
    items = list(evidence_items)
    prior_outputs = prior_outputs or {}
    role_args = role_args or {}
    analyst_ids = list(getattr(getattr(recipe, "team", None), "analysts", []))
    roles = getattr(recipe, "roles", {}) or {}

    all_ids = sorted(
        evidence_id
        for evidence_id in (_evidence_id(item) for item in items)
        if evidence_id
    )
    direct_by_role = {
        analyst_id: _direct_ids(analyst_id, roles, items)
        for analyst_id in analyst_ids
    }
    upstream_by_role = _upstream_roles(analyst_ids, roles)

    configured = role_args.get("evidence_access")
    config = EvidenceAccessConfig.model_validate(configured or {})
    configured_mode = config.mode
    upstream_roles = sorted(upstream_by_role.get(role_id, set()))

    if configured_mode is None:
        if direct_by_role.get(role_id) and upstream_roles:
            mode = "upstream_direct"
        elif direct_by_role.get(role_id):
            mode = "own"
        elif upstream_roles:
            mode = "upstream_transitive"
        else:
            mode = "none"
    else:
        mode = configured_mode

    warnings: list[dict[str, Any]] = []
    if mode in _UPSTREAM_MODES and not upstream_roles:
        fallback = "own" if direct_by_role.get(role_id) else "none"
        warnings.append(
            {
                "code": "upstream_without_upstream",
                "configured_mode": mode,
                "fallback": fallback,
            }
        )
        mode = fallback

    citation_ids = _citation_scope(
        role_id,
        direct_by_role,
        upstream_by_role,
        prior_outputs,
    )
    if mode == "none":
        read_ids: list[str] = []
    elif mode == "own":
        read_ids = list(direct_by_role.get(role_id, []))
    elif mode == "all":
        read_ids = list(all_ids)
    else:
        read_ids = _upstream_read_ids(
            role_id,
            direct_by_role,
            upstream_by_role,
            prior_outputs,
        )

    read_ids, truncated = _expand_lineage(
        read_ids,
        items,
        config.lineage_depth,
        config.max_reads,
    )
    direct_ids = list(direct_by_role.get(role_id, []))
    inherited_ids = sorted(set(citation_ids) - set(direct_ids))

    return EvidenceScope(
        role_id=role_id,
        configured_mode=configured_mode,
        mode=mode,
        direct_ids=direct_ids,
        inherited_ids=inherited_ids,
        citation_ids=sorted(citation_ids),
        read_ids=read_ids,
        upstream_roles=upstream_roles,
        warnings=warnings,
        read_truncated=truncated,
    )


def _upstream_roles(
    analyst_ids: list[str],
    roles: Mapping[str, Any],
) -> dict[str, set[str]]:
    producers: dict[str, list[str]] = {}
    for role_id in analyst_ids:
        spec = roles.get(role_id)
        if spec is None:
            continue
        for evidence_type in spec.produces:
            producers.setdefault(evidence_type, []).append(role_id)

    upstream = {role_id: set() for role_id in analyst_ids}
    for role_id in analyst_ids:
        spec = roles.get(role_id)
        if spec is None:
            continue
        for evidence_type in spec.consumes:
            upstream[role_id].update(producers.get(evidence_type, []))
        upstream[role_id].discard(role_id)
    return upstream


def _direct_ids(
    role_id: str,
    roles: Mapping[str, Any],
    items: list[Any],
) -> list[str]:
    spec = roles.get(role_id)
    if spec is None:
        return []
    consumes = set(spec.consumes)
    return sorted(
        evidence_id
        for item in items
        if _evidence_type(item) in consumes
        for evidence_id in [_evidence_id(item)]
        if evidence_id
    )


def _citation_scope(
    role_id: str,
    direct_by_role: Mapping[str, list[str]],
    upstream_by_role: Mapping[str, set[str]],
    prior_outputs: Mapping[str, Any],
    visiting: frozenset[str] | None = None,
) -> set[str]:
    visiting = visiting or frozenset()
    if role_id in visiting:
        return set()
    visiting = visiting | {role_id}
    result = set(direct_by_role.get(role_id, []))
    output = prior_outputs.get(role_id)
    if output is not None:
        result.update(getattr(output, "cited_evidence", []) or [])
    for upstream in upstream_by_role.get(role_id, set()):
        result.update(
            _citation_scope(
                upstream,
                direct_by_role,
                upstream_by_role,
                prior_outputs,
                visiting,
            )
        )
    return result


def _upstream_read_ids(
    role_id: str,
    direct_by_role: Mapping[str, list[str]],
    upstream_by_role: Mapping[str, set[str]],
    prior_outputs: Mapping[str, Any],
) -> list[str]:
    ordered: dict[str, None] = {}
    for evidence_id in direct_by_role.get(role_id, []):
        ordered.setdefault(evidence_id, None)
    for upstream in sorted(upstream_by_role.get(role_id, set())):
        output = prior_outputs.get(upstream)
        for evidence_id in getattr(output, "cited_evidence", []) or []:
            ordered.setdefault(str(evidence_id), None)
    return list(ordered)


def _expand_lineage(
    read_ids: list[str],
    items: list[Any],
    depth: int,
    max_reads: int,
) -> tuple[list[str], bool]:
    ordered: dict[str, None] = {evidence_id: None for evidence_id in read_ids}
    if depth > 0:
        known_ids = {
            evidence_id
            for item in items
            for evidence_id in [_evidence_id(item)]
            if evidence_id
        }
        lineage = {
            evidence_id: list(getattr(item, "lineage", []) or [])
            for item in items
            for evidence_id in [_evidence_id(item)]
            if evidence_id
        }
        frontier = list(read_ids)
        for _ in range(depth):
            next_frontier: list[str] = []
            for evidence_id in frontier:
                for ancestor in lineage.get(evidence_id, []):
                    if ancestor in known_ids and ancestor not in ordered:
                        ordered[ancestor] = None
                        next_frontier.append(ancestor)
            frontier = next_frontier
            if not frontier:
                break
    result = list(ordered)
    truncated = len(result) > max_reads
    return result[:max_reads], truncated


def _evidence_id(item: Any) -> str | None:
    if isinstance(item, Mapping):
        value = item.get("evidence_id")
    else:
        value = getattr(item, "evidence_id", None)
    return str(value) if value else None


def _evidence_type(item: Any) -> str | None:
    if isinstance(item, Mapping):
        value = item.get("evidence_type") or item.get("type")
    else:
        value = getattr(item, "evidence_type", None)
    return str(value) if value else None
