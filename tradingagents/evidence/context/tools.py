"""当前 run 的本地证据和分析产物工具。"""

from __future__ import annotations

import csv
import io
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional

import yaml
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, model_validator

from tradingagents.evidence.indexer import EvidenceIndexer, create_indexer
from tradingagents.utils import get_i18n
from tradingagents.models.evidence import EvidenceManifest


class ListEvidenceInput(BaseModel):
    evidence_type: Optional[str] = Field(
        None,
        description="按 canonical evidence type 或原始 evidence_type 过滤",
    )
    provider: Optional[str] = Field(None, description="按数据来源 provider 过滤")


class GetEvidenceInput(BaseModel):
    evidence_id: str = Field(..., description="manifest 中的证据 ID，如 ev-0001")


class GetEvidenceFieldsInput(BaseModel):
    evidence_id: Optional[str] = Field(
        None,
        description="单条证据 ID，如 ev-0001；批量读取时优先使用 evidence_ids",
    )
    evidence_ids: Optional[list[str]] = Field(
        None,
        min_length=1,
        max_length=50,
        description="批量读取的证据 ID 列表，如 ['ev-0014', 'ev-0015']",
    )
    evidence_type: Optional[str] = Field(
        None,
        description=(
            "按 canonical 或原始 evidence_type 批量读取该类型下当前角色可访问的"
            "全部证据；与 evidence_id/evidence_ids 同时提供时合并去重"
        ),
    )
    fields: list[str] = Field(..., min_length=1, description="要提取的 JSON 字段或 CSV 列")
    limit: int = Field(100, ge=1, le=500, description="CSV 结果最大行数")
    max_records: int = Field(
        20,
        ge=1,
        le=50,
        description="本次调用最多返回的证据条数，超出时按顺序截断并标记 truncated",
    )

    @model_validator(mode="after")
    def check_target(self):
        if not self.evidence_id and not self.evidence_ids and not self.evidence_type:
            raise ValueError(
                get_i18n().t("evidence.tools.target_required")
            )
        if self.evidence_ids and any(
            not item.strip() for item in self.evidence_ids
        ):
            raise ValueError(get_i18n().t("evidence.tools.evidence_ids_empty"))
        return self


class SearchEvidenceInput(BaseModel):
    query: str = Field(..., description="搜索证据摘要或描述中的关键词")
    evidence_type: Optional[str] = Field(None, description="可选 canonical type 过滤")


class GetAnalystOutputInput(BaseModel):
    role: Optional[str] = Field(None, description="角色 ID")
    role_id: Optional[str] = Field(None, description="角色 ID (role 的别名)")

    @model_validator(mode="after")
    def check_role(self):
        if not self.role and not self.role_id:
            raise ValueError(get_i18n().t("evidence.tools.role_required"))
        return self


class GetEvidenceSchemaInput(BaseModel):
    evidence_type: str = Field(..., description="canonical 或原始 evidence_type")


@dataclass(frozen=True)
class EvidenceAlias:
    """共享类型配置中，一个 source type 到 canonical type 的映射。"""

    evidence_type: str
    canonical_type: str
    provider_id: str | None = None
    method: str | None = None

    @property
    def specificity(self) -> int:
        return int(self.provider_id is not None) + int(self.method is not None)

    def matches(self, entry) -> bool:
        return (
            entry.evidence_type == self.evidence_type
            and (self.provider_id is None or entry.provider == self.provider_id)
            and (self.method is None or entry.method == self.method)
        )


@dataclass(frozen=True)
class EvidenceTypeDefinition:
    """跨角色共享的数据类型语义和来源映射。"""

    canonical_type: str
    description: str
    aliases: tuple[EvidenceAlias, ...]
    fields: dict[str, Any]


class EvidenceToolContext:
    """为单次角色调用绑定 run-local 索引和共享类型配置。"""

    def __init__(
        self,
        indexer: EvidenceIndexer,
        run_dir: Path,
        type_definitions: list[EvidenceTypeDefinition] | None = None,
        pm_decision: Any = None,
        analyst_outputs: dict[str, Any] | None = None,
        allowed_evidence_types: Iterable[str] | None = None,
        allowed_evidence_ids: Iterable[str] | None = None,
    ):
        self.indexer = indexer
        self.run_dir = run_dir
        self.run_id = run_dir.name
        self.type_definitions = type_definitions or []
        self.pm_decision = pm_decision
        self.analyst_outputs = analyst_outputs or {}
        self.allowed_evidence_ids = (
            None
            if allowed_evidence_ids is None
            else frozenset(allowed_evidence_ids)
        )
        self.allowed_evidence_types = (
            None
            if allowed_evidence_types is None
            else frozenset(allowed_evidence_types)
        )
        self._allowed_type_scope = self.allowed_evidence_types
        if self.allowed_evidence_types is not None:
            scope = set(self.allowed_evidence_types)
            for definition in self.type_definitions:
                if definition.canonical_type in scope or any(
                    alias.evidence_type in scope for alias in definition.aliases
                ):
                    scope.add(definition.canonical_type)
            self._allowed_type_scope = frozenset(scope)
        self._definitions_by_type = {
            definition.canonical_type: definition
            for definition in self.type_definitions
        }
        self._read_evidence_ids: dict[str, None] = {}

    def resolve_type_definitions(self, entry) -> list[EvidenceTypeDefinition]:
        alias_matches = [
            (definition, alias)
            for definition in self.type_definitions
            for alias in definition.aliases
            if alias.matches(entry)
        ]
        if alias_matches:
            max_specificity = max(
                alias.specificity for _, alias in alias_matches
            )
            matching_definitions = {
                definition.canonical_type: definition
                for definition, alias in alias_matches
                if alias.specificity == max_specificity
            }
            if len(matching_definitions) > 1:
                canonical_types = ", ".join(sorted(matching_definitions))
                raise ValueError(
                    get_i18n().t(
                        "evidence.tools.ambiguous_aliases",
                        evidence_type=entry.evidence_type,
                        provider=entry.provider,
                        method=entry.method,
                        canonical_types=canonical_types,
                    )
                )
            return list(matching_definitions.values())
        direct_matches = [
            definition
            for definition in self.type_definitions
            if not definition.aliases
            and entry.evidence_type == definition.canonical_type
        ]
        if direct_matches:
            return direct_matches
        return [
            EvidenceTypeDefinition(
                canonical_type=entry.evidence_type,
                description="",
                aliases=(),
                fields={},
            )
        ]

    def _canonical_types(self, entry) -> list[str]:
        return [
            definition.canonical_type
            for definition in self.resolve_type_definitions(entry)
        ]

    def _entry_is_allowed(self, entry) -> bool:
        if self.allowed_evidence_ids is not None:
            return entry.evidence_id in self.allowed_evidence_ids
        if self._allowed_type_scope is None:
            return True
        if entry.evidence_type in self._allowed_type_scope:
            return True
        return bool(
            self._allowed_type_scope.intersection(self._canonical_types(entry))
        )

    def _allowed_entries(self) -> list[Any]:
        return [
            entry
            for entry in self.indexer.get_all()
            if self._entry_is_allowed(entry)
        ]

    def has_allowed_evidence(self) -> bool:
        """返回当前角色是否有可读取的原始证据。"""
        return bool(self._allowed_entries())

    def _entries_by_canonical_type(self) -> dict[str, list[Any]]:
        result: dict[str, list[Any]] = defaultdict(list)
        for entry in self._allowed_entries():
            for canonical_type in self._canonical_types(entry):
                result[canonical_type].append(entry)
        return result

    def _entries_for_type(self, evidence_type: str) -> list[Any]:
        return [
            entry
            for entry in self._allowed_entries()
            if entry.evidence_type == evidence_type
            or evidence_type in self._canonical_types(entry)
        ]

    def _effective_description(self, evidence_type: str, entries: list[Any]) -> str:
        definition = self._definitions_by_type.get(evidence_type)
        if definition and definition.description:
            return definition.description
        descriptions = sorted(
            {
                f"{entry.provider}/{entry.method}: {entry.raw_description}"
                for entry in entries
                if entry.raw_description
            }
        )
        if len(descriptions) == 1:
            return descriptions[0]
        if descriptions:
            return " | ".join(descriptions)
        return ""

    def documentation_metadata(self, evidence_type: str) -> dict[str, str]:
        definition = self._definitions_by_type.get(evidence_type)
        if definition is None:
            return {
                "status": "missing",
                "notice": (
                    "No shared evidence-type semantics are configured for this type. "
                    "Use the provider/method-specific schema as the observed payload "
                    "shape; do not assume undocumented fields or meanings."
                ),
            }
        if not definition.description:
            return {
                "status": "partial",
                "notice": (
                    "The shared evidence-type description is missing or incomplete. "
                    "Provider/method schemas show observed fields, not guaranteed "
                    "cross-provider equivalence."
                ),
            }
        return {"status": "documented", "notice": ""}

    def _provider_schemas(self, entries: list[Any]) -> list[dict[str, Any]]:
        schemas = self.indexer.get_schemas()
        result = []
        seen = set()
        for entry in entries:
            key = (entry.evidence_type, entry.provider, entry.method)
            if key in seen:
                continue
            seen.add(key)
            source_schema = schemas.get(entry.evidence_type, {})
            provider_key = f"{entry.provider}::{entry.method}"
            provider_schema = source_schema.get("provider_schemas", {}).get(
                provider_key,
                {
                    "provider": entry.provider,
                    "method": entry.method,
                    "fields": {},
                    "csv_columns": [],
                    "payload_format": "unknown",
                },
            )
            result.append(
                {
                    "source_evidence_type": entry.evidence_type,
                    **provider_schema,
                }
            )
        return result

    def _catalog(self) -> str:
        lines = []
        for canonical_type, entries in sorted(self._entries_by_canonical_type().items()):
            providers = sorted({entry.provider for entry in entries})
            description = self._effective_description(canonical_type, entries)
            detail = f" — {description}" if description else ""
            lines.append(
                f"{canonical_type} (providers: {', '.join(providers)}){detail}"
            )
        return "\n".join(lines) if lines else "当前 run 没有已索引证据。"

    def list_available_context(self) -> str:
        type_counts = {
            evidence_type: len(entries)
            for evidence_type, entries in sorted(
                self._entries_by_canonical_type().items()
            )
        }
        return json.dumps(
            {
                "run_id": self.run_id,
                "evidence_count": len(self._allowed_entries()),
                "evidence_types": type_counts,
                "analyst_roles": sorted(self.analyst_outputs),
                "pm_decision_available": self.pm_decision is not None,
            },
            ensure_ascii=False,
            indent=2,
        )

    def list_evidence_types(self) -> str:
        result = []
        for evidence_type, entries in sorted(
            self._entries_by_canonical_type().items()
        ):
            definition = self._definitions_by_type.get(evidence_type)
            result.append(
                {
                    "evidence_type": evidence_type,
                    "description": self._effective_description(evidence_type, entries),
                    "count": len(entries),
                    "source_evidence_types": sorted(
                        {entry.evidence_type for entry in entries}
                    ),
                    "providers": self._provider_schemas(entries),
                    "fields": definition.fields if definition else {},
                    "documentation": self.documentation_metadata(evidence_type),
                }
            )
        return json.dumps(result, ensure_ascii=False, indent=2, default=str)

    def list_evidence(
        self,
        evidence_type: Optional[str] = None,
        provider: Optional[str] = None,
    ) -> str:
        entries = self._allowed_entries()
        if evidence_type:
            entries = [
                entry
                for entry in entries
                if entry.evidence_type == evidence_type
                or evidence_type in self._canonical_types(entry)
            ]
        if provider:
            entries = [entry for entry in entries if entry.provider == provider]
        if not entries:
            return "未找到匹配的证据"

        lines = []
        for entry in entries:
            coverage = entry.coverage
            range_text = ""
            if coverage.get("start_date") or coverage.get("end_date"):
                range_text = (
                    f", range={coverage.get('start_date') or '?'}"
                    f"..{coverage.get('end_date') or '?'}"
                )
            if coverage.get("frequency") != "unknown":
                range_text += f", frequency={coverage['frequency']}"
            canonical_types = self._canonical_types(entry)
            lines.append(
                f"- {entry.evidence_id} [{', '.join(canonical_types)}] "
                f"source={entry.evidence_type} {entry.provider}/{entry.method}"
                f"{range_text}: {entry.summary}"
            )
        return "\n".join(lines)

    def _read_payload(self, evidence_id: str) -> tuple[Any, Any]:
        entry = self.indexer.get(evidence_id)
        if entry is None:
            return None, f"证据 {evidence_id} 不存在"
        if not self._entry_is_allowed(entry):
            return None, f"证据 {evidence_id} 不在当前角色允许访问的类型范围内"
        if entry.load_error:
            return None, f"证据 {evidence_id} 无法读取: {entry.load_error}"

        raw_file = self.indexer.raw_dir / entry.raw_ref
        try:
            raw_data = json.loads(raw_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return None, f"证据 {evidence_id} 原始文件读取失败: {exc}"
        payload = raw_data.get("raw_payload", raw_data)
        if not isinstance(payload, dict):
            return None, f"证据 {evidence_id} 的 raw_payload 不是 JSON 对象"
        self._read_evidence_ids[entry.evidence_id] = None
        return (entry, payload), None

    def _filter_payload(
        self,
        payload: dict[str, Any],
        fields: list[str],
        limit: int,
    ) -> dict[str, Any]:
        requested = {name.casefold() for name in fields}
        result: dict[str, Any] = {}
        record_selections: dict[str, str] = {}
        for key, value in payload.items():
            if key == "csv" or key.casefold() not in requested:
                continue
            if (
                isinstance(value, list)
                and value
                and all(isinstance(item, dict) for item in value[:5])
                and _is_time_series_records(value)
            ):
                rows, selection = _latest_records(value, limit)
                result[key] = rows
                record_selections[key] = selection
            else:
                result[key] = value
        if record_selections:
            result["records_row_selection"] = (
                next(iter(set(record_selections.values())))
                if len(set(record_selections.values())) == 1
                else "mixed"
            )
            result["records_row_selection_by_field"] = record_selections
        include_all_csv = "csv" in requested
        csv_data = payload.get("csv")
        if isinstance(csv_data, str):
            (
                columns,
                rows,
                total_rows,
                period_column,
                row_selection,
            ) = _parse_csv(csv_data, limit)
            display_names = {
                column: ("line_item" if column == "" else column)
                for column in columns
            }
            selected_columns = (
                columns
                if include_all_csv
                else [
                    column
                    for column in columns
                    if display_names[column].casefold() in requested
                    or column.casefold() in requested
                ]
            )
            if selected_columns:
                result["csv_columns"] = [
                    display_names[column] for column in selected_columns
                ]
                result["csv_records"] = [
                    {
                        display_names[column]: row.get(column)
                        for column in selected_columns
                    }
                    for row in rows
                ]
                result["csv_total_records"] = total_rows
                result["csv_truncated"] = total_rows > limit
                result["csv_row_selection"] = row_selection
                if period_column:
                    result["csv_period_column"] = period_column

        matched_top_level = {
            key.casefold() for key in payload if key.casefold() in requested
        }
        if include_all_csv:
            matched_top_level.add("csv")
        unmatched = requested - matched_top_level
        if unmatched:
            nested: dict[str, Any] = {}
            nested_selections: dict[str, str] = {}
            for key, value in payload.items():
                if key == "csv":
                    continue
                if isinstance(value, list) and value and all(
                    isinstance(item, dict) for item in value[:5]
                ):
                    key_map = {
                        item_key.casefold(): item_key
                        for item in value[:5]
                        for item_key in item
                    }
                    matched = sorted(unmatched & set(key_map))
                    if not matched:
                        continue
                    if _is_time_series_records(value):
                        rows, selection = _latest_records(value, limit)
                    else:
                        rows = value[:limit]
                        selection = "head"
                    nested_selections[key] = selection
                    nested[key] = [
                        _select_record_fields(item, matched) for item in rows
                    ]
                elif isinstance(value, dict):
                    value_map = {item_key.casefold(): item_key for item_key in value}
                    matched = sorted(unmatched & set(value_map))
                    if matched:
                        nested[key] = {
                            value_map[field]: value.get(value_map[field])
                            for field in matched
                        }
            if nested:
                result["nested_fields"] = nested
                if nested_selections:
                    values = set(nested_selections.values())
                    result["nested_row_selection"] = (
                        next(iter(values)) if len(values) == 1 else "mixed"
                    )
                    result["nested_row_selection_by_field"] = nested_selections
            if not result or set(result) == {"nested_fields"}:
                result["available_fields"] = list(payload.keys())
        return result

    def get_evidence(
        self,
        evidence_id: str,
    ) -> str:
        entry_payload, error = self._read_payload(evidence_id)
        if error:
            return error
        _, payload = entry_payload
        return json.dumps(payload, ensure_ascii=False, indent=2, default=str)

    def get_evidence_fields(
        self,
        evidence_id: Optional[str] = None,
        fields: Optional[list[str]] = None,
        limit: int = 100,
        evidence_ids: Optional[list[str]] = None,
        evidence_type: Optional[str] = None,
        max_records: int = 20,
    ) -> str:
        """按 ID 或证据类型批量提取字段；单条读取保持旧返回结构。"""
        requested_fields = list(fields or [])
        if not requested_fields:
            return json.dumps(
                {"error": "fields 不能为空"},
                ensure_ascii=False,
                indent=2,
            )

        selected_ids, selection_errors = self._select_evidence_ids(
            evidence_id=evidence_id,
            evidence_ids=evidence_ids,
            evidence_type=evidence_type,
        )
        if selection_errors:
            return json.dumps(
                {
                    "error": "; ".join(selection_errors),
                    "requested_fields": requested_fields,
                },
                ensure_ascii=False,
                indent=2,
            )
        if not selected_ids:
            return json.dumps(
                {
                    "error": "没有匹配到可读取的证据",
                    "evidence_type": evidence_type,
                    "requested_fields": requested_fields,
                },
                ensure_ascii=False,
                indent=2,
            )

        truncated = len(selected_ids) > max_records
        selected_ids = selected_ids[:max_records]

        if evidence_id and len(selected_ids) == 1 and not evidence_ids and not evidence_type:
            entry_payload, error = self._read_payload(selected_ids[0])
            if error:
                return error
            entry, payload = entry_payload
            filtered = self._filter_payload(payload, requested_fields, limit)
            return json.dumps(
                {
                    "evidence_id": selected_ids[0],
                    "canonical_types": self._canonical_types(entry),
                    "evidence_type": entry.evidence_type,
                    "provider": entry.provider,
                    "method": entry.method,
                    "coverage": entry.coverage,
                    "fields": filtered,
                    "requested_fields": requested_fields,
                },
                ensure_ascii=False,
                indent=2,
                default=str,
            )

        records = []
        for selected_id in selected_ids:
            entry_payload, error = self._read_payload(selected_id)
            if error:
                records.append({"evidence_id": selected_id, "error": error})
                continue
            entry, payload = entry_payload
            records.append(
                {
                    "evidence_id": selected_id,
                    "canonical_types": self._canonical_types(entry),
                    "evidence_type": entry.evidence_type,
                    "provider": entry.provider,
                    "method": entry.method,
                    "coverage": entry.coverage,
                    "fields": self._filter_payload(
                        payload, requested_fields, limit
                    ),
                }
            )

        return json.dumps(
            {
                "requested_fields": requested_fields,
                "limit": limit,
                "max_records": max_records,
                "count": len(records),
                "truncated": truncated,
                "evidence": records,
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )

    def _select_evidence_ids(
        self,
        evidence_id: Optional[str],
        evidence_ids: Optional[list[str]],
        evidence_type: Optional[str],
    ) -> tuple[list[str], list[str]]:
        """合并显式 ID 与类型筛选，保持首次出现顺序并去重。"""
        selected: dict[str, None] = {}
        errors: list[str] = []
        if evidence_id:
            selected.setdefault(evidence_id, None)
        for item in evidence_ids or []:
            selected.setdefault(item, None)
        if evidence_type:
            entries = self._entries_for_type(evidence_type)
            if not entries:
                errors.append(f"证据类型 {evidence_type} 不存在或未扫描到")
            for entry in entries:
                selected.setdefault(entry.evidence_id, None)
        return list(selected), errors

    def evidence_index(self) -> str:
        """列出当前角色可访问的证据类型和 run-local evidence ID。"""
        grouped = self._entries_by_canonical_type()
        if not grouped:
            return ""

        lines = [
            "Evidence available to this role in the current run (use these exact "
            "IDs with get_evidence_fields; do not invent IDs; the bracketed list "
            "shows the top-level fields you may request):"
        ]
        for canonical_type, entries in sorted(grouped.items()):
            parts = []
            for entry in entries:
                label = " ".join(
                    str(
                        entry.params.get("indicator")
                        or entry.params.get("statement_type")
                        or ""
                    ).split()
                )
                summary = " ".join(entry.summary.split())
                descriptor = label or summary
                if label and summary and label not in summary:
                    descriptor = f"{label}; {summary}"
                if len(descriptor) > 80:
                    descriptor = descriptor[:77] + "..."
                fields = sorted(entry.available_fields)
                if len(fields) > 10:
                    fields_text = ", ".join(fields[:10]) + ", ..."
                else:
                    fields_text = ", ".join(fields)
                text = entry.evidence_id
                if descriptor:
                    text += f" ({descriptor})"
                if fields_text:
                    text += f" [fields: {fields_text}]"
                parts.append(text)
            lines.append(f"- {canonical_type}: " + ", ".join(parts))
        return "\n".join(lines)

    def evidence_coverage(self) -> dict[str, Any]:
        """返回本角色可访问证据的读取覆盖情况，仅用于诊断。"""
        entries = self._allowed_entries()
        read_ids = [
            entry.evidence_id
            for entry in entries
            if entry.evidence_id in self._read_evidence_ids
        ]
        missing_entries = [
            entry
            for entry in entries
            if entry.evidence_id not in self._read_evidence_ids
        ]
        missing_by_type: dict[str, list[str]] = defaultdict(list)
        for entry in missing_entries:
            canonical_types = self._canonical_types(entry)
            type_key = ",".join(canonical_types) if canonical_types else entry.evidence_type
            missing_by_type[type_key].append(entry.evidence_id)
        return {
            "available": len(entries),
            "read": len(read_ids),
            "missing": len(missing_entries),
            "read_ids": read_ids,
            "missing_ids": [entry.evidence_id for entry in missing_entries],
            "missing_by_type": dict(missing_by_type),
        }

    def search_evidence(
        self,
        query: str,
        evidence_type: Optional[str] = None,
    ) -> str:
        query_lower = query.casefold()
        entries = self._allowed_entries()
        if evidence_type:
            entries = [
                entry
                for entry in entries
                if entry.evidence_type == evidence_type
                or evidence_type in self._canonical_types(entry)
            ]
        matches = [
            entry
            for entry in entries
            if query_lower in entry.summary.casefold()
            or query_lower in entry.raw_description.casefold()
        ]
        if not matches:
            return f"未找到包含 '{query}' 的证据"
        return "\n".join(
            f"- {entry.evidence_id} [{', '.join(self._canonical_types(entry))}] "
            f"{entry.provider}/{entry.method}: {entry.summary}"
            for entry in matches
        )

    def get_evidence_schema(self, evidence_type: str) -> str:
        entries = self._entries_for_type(evidence_type)
        if not entries:
            return f"证据类型 {evidence_type} 不存在或未扫描到"

        canonical_types = sorted(
            {
                canonical_type
                for entry in entries
                for canonical_type in self._canonical_types(entry)
            }
        )
        definitions = [
            self._definitions_by_type[canonical_type]
            for canonical_type in canonical_types
            if canonical_type in self._definitions_by_type
        ]
        return json.dumps(
            {
                "requested_type": evidence_type,
                "canonical_types": canonical_types,
                "descriptions": {
                    canonical_type: self._effective_description(
                        canonical_type,
                        [
                            entry
                            for entry in entries
                            if canonical_type in self._canonical_types(entry)
                        ],
                    )
                    for canonical_type in canonical_types
                },
                "documentation": {
                    canonical_type: self.documentation_metadata(canonical_type)
                    for canonical_type in canonical_types
                },
                "field_semantics": {
                    definition.canonical_type: definition.fields
                    for definition in definitions
                },
                "source_evidence_types": sorted(
                    {entry.evidence_type for entry in entries}
                ),
                "provider_schemas": self._provider_schemas(entries),
                "records": [
                    {
                        "evidence_id": entry.evidence_id,
                        "evidence_type": entry.evidence_type,
                        "canonical_types": self._canonical_types(entry),
                        "provider": entry.provider,
                        "method": entry.method,
                        "coverage": entry.coverage,
                        "raw_description": entry.raw_description,
                    }
                    for entry in entries
                ],
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )

    def list_analyst_outputs(self) -> str:
        if not self.analyst_outputs:
            return "无分析师输出"
        rows = []
        for role_id, output in self.analyst_outputs.items():
            narrative = _output_value(output, "narrative", "")
            cited = _output_value(output, "cited_evidence", [])
            rows.append(
                {
                    "role_id": role_id,
                    "preview": narrative[:160],
                    "cited_evidence_count": len(cited),
                }
            )
        return json.dumps(rows, ensure_ascii=False, indent=2)

    def get_analyst_output(
        self,
        role: Optional[str] = None,
        role_id: Optional[str] = None,
    ) -> str:
        actual_role = role or role_id
        output = self.analyst_outputs.get(actual_role)
        if output is None:
            return f"分析师 {actual_role} 不存在"
        return json.dumps(
            {
                "role_id": actual_role,
                "narrative": _output_value(output, "narrative", ""),
                "fields": _output_value(output, "fields", {}),
                "cited_evidence": _output_value(output, "cited_evidence", []),
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )

    def get_pm_decision(self) -> str:
        if self.pm_decision is None:
            return "PM 决策不可用"
        return json.dumps(
            {
                "role_id": _output_value(self.pm_decision, "role_id", "project_manager"),
                "narrative": _output_value(self.pm_decision, "narrative", ""),
                "fields": _output_value(self.pm_decision, "fields", {}),
                "cited_evidence": _output_value(self.pm_decision, "cited_evidence", []),
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )


def create_evidence_tool_context(
    evidence_view,
    run_dir: str,
    pm_decision=None,
    analyst_outputs=None,
    config_dir: str | Path | None = None,
    allowed_evidence_types: Iterable[str] | None = None,
    allowed_evidence_ids: Iterable[str] | None = None,
) -> EvidenceToolContext:
    """创建绑定当前 run 的证据工具上下文，便于调用方读取读取覆盖情况。"""
    run_path = Path(run_dir)
    manifest_path = run_path / "evidence_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(
            get_i18n().t(
                "errors.evidence_manifest_not_found", path=manifest_path
            )
        )
    manifest = EvidenceManifest.model_validate_json(
        manifest_path.read_text(encoding="utf-8")
    )
    indexer = create_indexer(run_path / "raw", manifest)
    config_root = Path(config_dir) if config_dir else default_evidence_type_config_dir()
    type_definitions = load_evidence_type_definitions(config_root)
    return EvidenceToolContext(
        indexer=indexer,
        run_dir=run_path,
        type_definitions=type_definitions,
        pm_decision=pm_decision,
        analyst_outputs=analyst_outputs,
        allowed_evidence_types=allowed_evidence_types,
        allowed_evidence_ids=allowed_evidence_ids,
    )


def create_evidence_tools(
    evidence_view,
    run_dir: str,
    pm_decision=None,
    analyst_outputs=None,
    config_dir: str | Path | None = None,
    allowed_evidence_types: Iterable[str] | None = None,
    include_analysis_outputs: bool = True,
    allowed_evidence_ids: Iterable[str] | None = None,
    include_discovery_tools: bool = True,
    context: EvidenceToolContext | None = None,
) -> list[StructuredTool]:
    """创建绑定当前 run 的本地工具，可选限制证据类型和分析产物访问。"""
    context = context or create_evidence_tool_context(
        evidence_view=evidence_view,
        run_dir=run_dir,
        pm_decision=pm_decision,
        analyst_outputs=analyst_outputs,
        config_dir=config_dir,
        allowed_evidence_types=allowed_evidence_types,
        allowed_evidence_ids=allowed_evidence_ids,
    )
    catalog = context._catalog()

    tools: list[StructuredTool] = []
    if include_discovery_tools:
        tools.extend(
            [
                StructuredTool.from_function(
                    func=context.list_available_context,
                    name="list_available_context",
                    description="Summarize the local evidence and analysis context available to this role.",
                ),
                StructuredTool.from_function(
                    func=context.list_evidence_types,
                    name="list_evidence_types",
                    description=(
                        "List canonical evidence types and provider/method-specific payload schemas. "
                        f"Available evidence: {catalog}"
                    ),
                ),
                StructuredTool.from_function(
                    func=context.list_evidence,
                    name="list_evidence",
                    description=(
                        "List evidence already stored in the current run. Filter by canonical or "
                        "source evidence type, or provider. Results include source, method and "
                        "available coverage."
                    ),
                    args_schema=ListEvidenceInput,
                ),
            ]
        )
    tools.extend(
        [
            StructuredTool.from_function(
                func=context.get_evidence,
                name="get_evidence",
                description=(
                    "Return the complete raw_payload object unchanged from the current run's raw "
                    "directory by evidence_id. No provider is called and the payload is not "
                    "normalized or truncated; use get_evidence_fields only when selective "
                    "extraction is desired."
                ),
                args_schema=GetEvidenceInput,
            ),
            StructuredTool.from_function(
                func=context.get_evidence_fields,
                name="get_evidence_fields",
                description=(
                    "Extract exact JSON fields or CSV columns from locally stored evidence. "
                    "Read one record with evidence_id, batch-read explicit records with "
                    "evidence_ids, or batch-read every accessible record of a shared type with "
                    "evidence_type. Use evidence_type plus fields (for example indicator values) "
                    "to retrieve a whole evidence family in one call instead of one call per "
                    "record. Include the literal field 'csv' to return all CSV columns for the "
                    "latest rows. Results are capped by max_records and CSV rows by limit."
                ),
                args_schema=GetEvidenceFieldsInput,
            ),
        ]
    )
    if include_discovery_tools:
        tools.append(
            StructuredTool.from_function(
                func=context.search_evidence,
                name="search_evidence",
                description="Search local evidence summaries and provider descriptions.",
                args_schema=SearchEvidenceInput,
            )
        )
    tools.append(
        StructuredTool.from_function(
            func=context.get_evidence_schema,
            name="get_evidence_schema",
            description=(
                "Return shared type semantics and the provider/method-specific schema, "
                "coverage, raw description and source records. The result marks missing "
                "shared documentation explicitly; observed provider fields are not "
                "guaranteed across providers."
            ),
            args_schema=GetEvidenceSchemaInput,
        )
    )
    if include_analysis_outputs:
        tools.extend(
            [
                StructuredTool.from_function(
                    func=context.list_analyst_outputs,
                    name="list_analyst_outputs",
                    description="List summaries of analyst outputs already saved in this run.",
                ),
                StructuredTool.from_function(
                    func=context.get_analyst_output,
                    name="get_analyst_output",
                    description="Read one analyst output already available in the current run.",
                    args_schema=GetAnalystOutputInput,
                ),
                StructuredTool.from_function(
                    func=context.get_pm_decision,
                    name="get_pm_decision",
                    description="Read the PM decision already available in the current run.",
                ),
            ]
        )
    return tools


def default_evidence_type_config_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "config" / "evidence_types"


def _default_config_dir() -> Path:
    """Backward-compatible alias for existing integrations."""
    return default_evidence_type_config_dir()


def load_evidence_type_definitions(
    config_dir: Path,
) -> list[EvidenceTypeDefinition]:
    if not config_dir.is_dir():
        return []

    definitions = []
    seen_types = set()
    for config_file in sorted(config_dir.glob("*.yaml")):
        try:
            data = yaml.safe_load(config_file.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise ValueError(
                get_i18n().t(
                    "evidence.tools.invalid_yaml", path=config_file, error=exc
                )
            ) from exc
        if not isinstance(data, dict):
            raise ValueError(
                get_i18n().t(
                    "evidence.tools.config_mapping", path=config_file
                )
            )
        type_data = data.get("evidence_types", {})
        if not isinstance(type_data, dict):
            raise ValueError(
                get_i18n().t(
                    "evidence.tools.types_mapping", path=config_file
                )
            )

        for canonical_type, item in type_data.items():
            if canonical_type in seen_types:
                raise ValueError(
                    get_i18n().t(
                        "evidence.tools.duplicate_type",
                        canonical_type=canonical_type,
                        path=config_file,
                    )
                )
            if not isinstance(item, dict):
                raise ValueError(
                    get_i18n().t(
                        "evidence.tools.type_mapping",
                        canonical_type=canonical_type,
                        path=config_file,
                    )
                )
            fields = item.get("fields", {})
            if not isinstance(fields, dict):
                raise ValueError(
                    get_i18n().t(
                        "evidence.tools.fields_mapping",
                        canonical_type=canonical_type,
                        path=config_file,
                    )
                )
            aliases = _parse_evidence_aliases(
                canonical_type,
                item.get("aliases", []),
                config_file,
            )
            definitions.append(
                EvidenceTypeDefinition(
                    canonical_type=str(canonical_type),
                    description=str(item.get("description", "")),
                    aliases=tuple(aliases),
                    fields=fields,
                )
            )
            seen_types.add(canonical_type)
    return definitions


def _parse_evidence_aliases(
    canonical_type: str,
    value: Any,
    config_file: Path,
) -> list[EvidenceAlias]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(
            get_i18n().t(
                "evidence.tools.aliases_list",
                canonical_type=canonical_type,
                path=config_file,
            )
        )

    aliases = []
    for selector in value:
        if isinstance(selector, str):
            aliases.append(
                EvidenceAlias(
                    evidence_type=selector,
                    canonical_type=canonical_type,
                )
            )
            continue
        if not isinstance(selector, dict):
            raise ValueError(
                get_i18n().t(
                    "evidence.tools.invalid_alias",
                    canonical_type=canonical_type,
                    path=config_file,
                )
            )
        source_type = selector.get("evidence_type")
        if not source_type:
            raise ValueError(
                get_i18n().t(
                    "evidence.tools.alias_missing_evidence_type",
                    canonical_type=canonical_type,
                    path=config_file,
                )
            )
        aliases.append(
            EvidenceAlias(
                evidence_type=str(source_type),
                canonical_type=canonical_type,
                provider_id=_optional_string(selector.get("provider_id")),
                method=_optional_string(selector.get("method")),
            )
        )
    return aliases


def _optional_string(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


_TIME_SERIES_KEYS = {
    "date",
    "datetime",
    "time",
    "timestamp",
    "published_at",
    "publish_date",
    "announce_date",
    "change_date",
    "report_date",
    "trade_date",
    "period",
    "日期",
    "时间",
    "公告日期",
    "变动日期",
    "变动期间",
    "报告期",
    "报告日期",
    "截止日期",
    "截至日期",
    "数据日期",
}


def _record_date_key(rows: list[dict[str, Any]]) -> str:
    """Return the date-like key used by a list of record dicts."""
    if not rows:
        return ""
    keys = {str(key).strip().casefold(): str(key) for key in rows[0]}
    for candidate in (
        "报告日期",
        "报告期",
        "report_date",
        "截至日期",
        "截止日期",
        "数据日期",
        "公告日期",
        "announce_date",
        "变动日期",
        "变动期间",
        "change_date",
        "published_at",
        "publish_date",
        "date",
        "日期",
        "time",
        "时间",
        "timestamp",
        "datetime",
        "trade_date",
        "period",
    ):
        key = keys.get(candidate.casefold())
        if key is not None:
            return key
    return ""


def _is_time_series_records(rows: list[dict[str, Any]]) -> bool:
    return bool(_record_date_key(rows))


def _latest_records(
    rows: list[dict[str, Any]],
    limit: int,
) -> tuple[list[dict[str, Any]], str]:
    """Select the latest records by date-like key without trusting file order."""
    if limit <= 0:
        return [], "empty"
    date_key = _record_date_key(rows)
    if date_key:
        dated: list[tuple[str, int]] = []
        for index, row in enumerate(rows):
            key = _csv_date_key(row.get(date_key))
            if key is None:
                dated = []
                break
            dated.append((key, index))
        if dated:
            latest_indices = {index for _, index in sorted(dated)[-limit:]}
            return (
                [
                    row
                    for index, row in enumerate(rows)
                    if index in latest_indices
                ],
                "latest_by_date",
            )
    return rows[-limit:], "tail"


def _select_record_fields(
    item: dict[str, Any],
    fields: list[str],
) -> dict[str, Any]:
    key_map = {str(key).casefold(): key for key in item}
    return {
        field: item.get(key_map[field])
        for field in fields
        if field in key_map
    }


_CSV_PERIOD_COLUMNS = (
    "report_date",
    "REPORT_DATE",
    "报表日期",
    "报告日",
    "报告日期",
    "报告期",
    "日期",
    "date",
    "period",
    "trade_date",
)


def _csv_period_column(columns: list[str]) -> str:
    """Return the first column that looks like a reporting-date column."""
    normalized = {column.strip().casefold(): column for column in columns}
    for candidate in _CSV_PERIOD_COLUMNS:
        column = normalized.get(candidate.casefold())
        if column is not None:
            return column
    return ""


def _csv_date_key(value: Any) -> str | None:
    """Normalize a CSV period value to ``YYYYMMDD`` for sorting."""
    match = re.search(r"(\d{4})[-/]?(\d{2})[-/]?(\d{2})", str(value or ""))
    if not match:
        return None
    year, month, day = match.groups()
    if not (1 <= int(month) <= 12 and 1 <= int(day) <= 31):
        return None
    return f"{year}{month}{day}"


def _parse_csv(
    value: str,
    limit: int,
) -> tuple[list[str], list[dict[str, str]], int, str, str]:
    lines = [
        line
        for line in value.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not lines:
        return [], [], 0, "", "empty"
    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    columns = list(reader.fieldnames or [])
    all_rows = list(reader)
    total_rows = len(all_rows)
    period_column = _csv_period_column(columns)
    if period_column and limit > 0:
        dated: list[tuple[str, int]] = []
        for index, row in enumerate(all_rows):
            key = _csv_date_key(row.get(period_column))
            if key is None:
                dated = []
                break
            dated.append((key, index))
        if dated:
            latest_indices = {
                index for _, index in sorted(dated)[-limit:]
            }
            # Preserve the provider's row order inside the selected window.
            rows = [
                row
                for index, row in enumerate(all_rows)
                if index in latest_indices
            ]
            return columns, rows, total_rows, period_column, "latest_by_period"
    rows = all_rows[-limit:] if limit > 0 else []
    return columns, rows, total_rows, period_column, "tail"


def _entry_metadata(entry) -> dict[str, Any]:
    return {
        "evidence_id": entry.evidence_id,
        "evidence_type": entry.evidence_type,
        "provider": entry.provider,
        "method": entry.method,
        "params": entry.params,
        "summary": entry.summary,
        "fetched_at": entry.fetched_at,
        "lineage": entry.lineage,
        "metadata": entry.metadata,
        "coverage": entry.coverage,
        "raw_description": entry.raw_description,
        "schema_hash": entry.schema_hash,
        "available_fields": entry.available_fields,
        "csv_columns": entry.csv_columns,
    }


def _output_value(output: Any, key: str, default: Any) -> Any:
    if isinstance(output, dict):
        return output.get(key, default)
    return getattr(output, key, default)
