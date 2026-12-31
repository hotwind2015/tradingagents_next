"""通用证据索引器：从当前 run 的 manifest/raw 文件建立可追溯索引。"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from tradingagents.evidence.record_dates import records_date_span
from tradingagents.utils import get_i18n
from tradingagents.models.evidence import EvidenceItem, EvidenceManifest

logger = logging.getLogger("tradingagents.evidence.indexer")


@dataclass
class FieldSchema:
    """单个 provider payload 中的字段描述。"""

    name: str
    type: str
    description: str = ""
    sample: Any = None


@dataclass
class ProviderSchema:
    """同一 evidence type 下的 provider-specific payload 结构。"""

    provider: str
    method: str
    fields: dict[str, FieldSchema] = field(default_factory=dict)
    csv_columns: list[str] = field(default_factory=list)
    payload_format: str = "json"

    def add_field(self, name: str, value: Any, description: str = "") -> None:
        self.fields[name] = FieldSchema(
            name=name,
            type=_infer_value_type(name, value),
            description=description,
            sample=_sample_value(value),
        )


@dataclass
class TypeSchema:
    """Evidence type 聚合信息；provider-specific 字段保持分组。"""

    evidence_type: str
    fields: dict[str, FieldSchema] = field(default_factory=dict)
    providers: set[str] = field(default_factory=set)
    required_fields: set[str] = field(default_factory=set)
    optional_fields: set[str] = field(default_factory=set)
    description: str = ""
    provider_schemas: dict[tuple[str, str], ProviderSchema] = field(default_factory=dict)
    updated_at: datetime = field(default_factory=datetime.now)

    def add_field(
        self,
        provider: str,
        method: str,
        name: str,
        value: Any,
        description: str = "",
        required: bool = False,
    ) -> None:
        """注册字段，并在 provider 维度保留其真实结构。"""
        self.providers.add(provider)
        provider_key = (provider, method)
        provider_schema = self.provider_schemas.setdefault(
            provider_key,
            ProviderSchema(provider=provider, method=method),
        )
        provider_schema.add_field(name, value, description)
        self.fields.setdefault(
            name,
            FieldSchema(
                name=name,
                type=_infer_value_type(name, value),
                description=description,
                sample=_sample_value(value),
            ),
        )
        if required:
            self.required_fields.add(name)
        else:
            self.optional_fields.add(name)
        self.updated_at = datetime.now()


@dataclass
class EvidenceIndexEntry:
    """manifest 中一条证据及其 raw 文件索引信息。"""

    evidence_id: str
    evidence_type: str
    provider: str
    method: str
    params: dict[str, Any]
    summary: str
    fetched_at: str | None
    tags: list[str]
    raw_ref: str
    schema_hash: str
    available_fields: list[str]
    csv_columns: list[str]
    lineage: list[str]
    raw_description: str
    coverage: dict[str, Any]
    metadata: dict[str, Any]
    load_error: str = ""


class SchemaRegistry:
    """按 canonical evidence type 和实际 provider 分别记录 schema。"""

    def __init__(self):
        self._schemas: dict[str, TypeSchema] = {}

    def get_or_create(self, evidence_type: str) -> TypeSchema:
        if evidence_type not in self._schemas:
            self._schemas[evidence_type] = TypeSchema(evidence_type=evidence_type)
        return self._schemas[evidence_type]

    def register_field(
        self,
        evidence_type: str,
        field_name: str,
        value: Any,
        provider: str,
        method: str = "",
        required: bool = False,
        description: str = "",
    ) -> None:
        schema = self.get_or_create(evidence_type)
        schema.add_field(provider, method, field_name, value, description, required)

    def register_payload(
        self,
        evidence_type: str,
        provider: str,
        method: str,
        payload: dict[str, Any],
    ) -> None:
        schema = self.get_or_create(evidence_type)
        provider_schema = schema.provider_schemas.setdefault(
            (provider, method),
            ProviderSchema(provider=provider, method=method),
        )
        schema.providers.add(provider)

        field_descriptions = payload.get("field_descriptions", {})
        if not isinstance(field_descriptions, dict):
            field_descriptions = {}

        for field_name, value in payload.items():
            description = field_descriptions.get(field_name, "")
            self.register_field(
                evidence_type,
                field_name,
                value,
                provider,
                method,
                description=description if isinstance(description, str) else "",
            )

        csv_value = payload.get("csv")
        if isinstance(csv_value, str):
            provider_schema.payload_format = "json_with_csv"
            provider_schema.csv_columns = _csv_columns(csv_value)

    def get_schema(self, evidence_type: str) -> TypeSchema | None:
        return self._schemas.get(evidence_type)

    def get_all_schemas(self) -> dict[str, dict[str, Any]]:
        return {
            evidence_type: {
                "evidence_type": schema.evidence_type,
                "fields": {
                    name: {
                        "type": field_schema.type,
                        "description": field_schema.description,
                        "sample": field_schema.sample,
                    }
                    for name, field_schema in schema.fields.items()
                },
                "required_fields": sorted(schema.required_fields),
                "optional_fields": sorted(schema.optional_fields),
                "providers": sorted(schema.providers),
                "provider_schemas": {
                    f"{provider}::{method}": {
                        "provider": provider,
                        "method": method,
                        "payload_format": provider_schema.payload_format,
                        "csv_columns": provider_schema.csv_columns,
                        "fields": {
                            name: {
                                "type": field_schema.type,
                                "description": field_schema.description,
                                "sample": field_schema.sample,
                            }
                            for name, field_schema in provider_schema.fields.items()
                        },
                    }
                    for (provider, method), provider_schema in schema.provider_schemas.items()
                },
            }
            for evidence_type, schema in self._schemas.items()
        }


class EvidenceIndexer:
    """扫描当前 run 的 manifest/raw 目录，建立本地证据索引。"""

    def __init__(self, raw_dir: Path, manifest: EvidenceManifest):
        self.raw_dir = Path(raw_dir)
        self.manifest = manifest
        self.index: dict[str, EvidenceIndexEntry] = {}
        self.by_type: dict[str, list[EvidenceIndexEntry]] = defaultdict(list)
        self.by_provider: dict[str, list[EvidenceIndexEntry]] = defaultdict(list)
        self.schema_registry = SchemaRegistry()
        self._scan_complete = False

    def scan(self) -> "EvidenceIndexer":
        if self._scan_complete:
            return self

        for item in self.manifest.items:
            self._index_item(item)

        self._scan_complete = True
        return self

    def _index_item(self, item: EvidenceItem) -> None:
        raw_ref = Path(item.raw_ref).name if item.raw_ref else f"{item.evidence_id}.json"
        raw_file = self.raw_dir / raw_ref
        raw_data: dict[str, Any] = {}
        payload: dict[str, Any] = {}
        load_error = ""
        schema_hash = ""
        available_fields: list[str] = []
        csv_columns: list[str] = []
        raw_description = ""

        if not raw_file.is_file():
            load_error = get_i18n().t(
                    "evidence.indexer.raw_file_not_found", path=raw_ref
                )
        else:
            try:
                loaded = json.loads(raw_file.read_text(encoding="utf-8"))
                if not isinstance(loaded, dict):
                    raise ValueError(
                        get_i18n().t("evidence.indexer.raw_object_required")
                    )
                raw_data = loaded
                raw_payload = raw_data.get("raw_payload", raw_data)
                if not isinstance(raw_payload, dict):
                    raise ValueError(
                        get_i18n().t("evidence.indexer.payload_object_required")
                    )
                payload = raw_payload
                available_fields = list(payload)
                csv_value = payload.get("csv")
                if isinstance(csv_value, str):
                    csv_columns = _csv_columns(csv_value)
                schema_hash = hashlib.sha256(
                    json.dumps(
                        {
                            "fields": sorted(payload),
                            "csv_columns": csv_columns,
                        },
                        sort_keys=True,
                    ).encode("utf-8")
                ).hexdigest()[:12]
                description = payload.get("description", payload.get("desc", ""))
                if isinstance(description, str):
                    raw_description = description
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                load_error = get_i18n().t(
                    "evidence.indexer.load_failed", path=raw_ref, error=exc
                )
                logger.warning(
                    get_i18n().t(
                        "evidence.indexer.index_failed",
                        evidence_id=item.evidence_id,
                        error=exc,
                    )
                )

        params = dict(item.params)
        coverage = _coverage(payload, params, csv_value=payload.get("csv"))
        entry = EvidenceIndexEntry(
            evidence_id=item.evidence_id,
            evidence_type=item.evidence_type,
            provider=item.provider,
            method=item.method,
            params=params,
            summary=item.summary,
            fetched_at=item.fetched_at.isoformat() if item.fetched_at else None,
            tags=[],
            raw_ref=raw_ref,
            schema_hash=schema_hash,
            available_fields=available_fields,
            csv_columns=csv_columns,
            lineage=list(item.lineage),
            raw_description=raw_description,
            coverage=coverage,
            metadata=item.metadata.model_dump(mode="json"),
            load_error=load_error,
        )
        self.index[item.evidence_id] = entry
        self.by_type[item.evidence_type].append(entry)
        self.by_provider[item.provider].append(entry)

        if payload and not load_error:
            self.schema_registry.register_payload(
                item.evidence_type,
                item.provider,
                item.method,
                payload,
            )
        else:
            schema = self.schema_registry.get_or_create(item.evidence_type)
            schema.providers.add(item.provider)
            schema.provider_schemas.setdefault(
                (item.provider, item.method),
                ProviderSchema(provider=item.provider, method=item.method),
            )

    def get_by_type(self, evidence_type: str) -> list[EvidenceIndexEntry]:
        return self.by_type.get(evidence_type, [])

    def get_by_provider(self, provider: str) -> list[EvidenceIndexEntry]:
        return self.by_provider.get(provider, [])

    def get(self, evidence_id: str) -> EvidenceIndexEntry | None:
        return self.index.get(evidence_id)

    def get_all(self) -> list[EvidenceIndexEntry]:
        return list(self.index.values())

    def get_schemas(self) -> dict[str, dict[str, Any]]:
        return self.schema_registry.get_all_schemas()

    def get_by_type_names(self, types: list[str]) -> list[EvidenceIndexEntry]:
        return [entry for evidence_type in types for entry in self.by_type.get(evidence_type, [])]

    def get_stats(self) -> dict[str, Any]:
        return {
            "total": len(self.index),
            "by_type": {key: len(value) for key, value in self.by_type.items()},
            "by_provider": {key: len(value) for key, value in self.by_provider.items()},
            "schemas": self.get_schemas(),
        }


def _infer_value_type(name: str, value: Any) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, dict):
        return "dict"
    if isinstance(value, list):
        return "list"
    if isinstance(value, str):
        normalized = name.lower()
        if any(token in normalized for token in ("date", "time", "timestamp")):
            return "date"
        return "str"
    return "unknown"


def _sample_value(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        if isinstance(value, str) and len(value) > 160:
            return value[:157] + "..."
        return value
    if isinstance(value, dict):
        return {key: _sample_value(child) for key, child in list(value.items())[:3]}
    if isinstance(value, list):
        return [_sample_value(child) for child in value[:3]]
    return str(type(value).__name__)


def _csv_reader(value: str) -> csv.DictReader:
    lines = [
        line
        for line in value.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    return csv.DictReader(io.StringIO("\n".join(lines)))


def _csv_columns(value: str) -> list[str]:
    return list(_csv_reader(value).fieldnames or [])


def _csv_stats(value: str) -> tuple[list[str], dict[str, str] | None, dict[str, str] | None, int]:
    reader = _csv_reader(value)
    columns = list(reader.fieldnames or [])
    first_row = None
    last_row = None
    count = 0
    for row in reader:
        first_row = first_row or row
        last_row = row
        count += 1
    return columns, first_row, last_row, count


def _coverage(
    payload: dict[str, Any],
    params: dict[str, Any],
    csv_value: Any = None,
) -> dict[str, Any]:
    sources = [payload, params]
    start_date = _first_value(sources, "start_date", "from_date")
    end_date = _first_value(sources, "end_date", "to_date")
    date_range = payload.get("date_range")
    if isinstance(date_range, dict):
        start_date = start_date or date_range.get("start")
        end_date = end_date or date_range.get("end")
    records = _first_value(sources, "records", "record_count")
    frequency = _first_value(sources, "interval", "period", "frequency")

    if isinstance(csv_value, str):
        columns = _csv_columns(csv_value)
        date_column = next(
            (column for column in columns if column.lower() in {"date", "datetime", "timestamp", "time"}),
            None,
        )
        if date_column and (not start_date or not end_date or records is None):
            _, first_row, last_row, row_count = _csv_stats(csv_value)
            if first_row and last_row:
                start_date = start_date or first_row.get(date_column)
                end_date = end_date or last_row.get(date_column)
            records = records if records is not None else row_count

    # 顶层 JSON 记录列表（V-006 / V-014）：显式日期优先，仅填补空缺的覆盖元数据。
    spans: list[tuple[str, str, Any, Any]] = []
    record_count = 0
    for value in payload.values():
        if (
            isinstance(value, list)
            and value
            and all(isinstance(item, dict) for item in value[:5])
        ):
            record_count += len(value)
            span = records_date_span(value)
            if span is not None:
                spans.append(span)
    if spans:
        if not start_date:
            start_date = min(spans, key=lambda item: item[0])[2]
        if not end_date:
            end_date = max(spans, key=lambda item: item[1])[3]
    if records is None and record_count:
        records = record_count

    return {
        "start_date": start_date,
        "end_date": end_date,
        "records": records,
        "frequency": frequency if frequency is not None else "unknown",
        "unit": _first_value(sources, "unit"),
        "currency": _first_value(sources, "currency"),
        "adjustment": _first_value(sources, "adjust", "adjustment"),
    }


def _first_value(sources: list[dict[str, Any]], *keys: str) -> Any:
    for source in sources:
        for key in keys:
            value = source.get(key)
            if value is not None:
                return value
    return None


def create_indexer(raw_dir: Path, manifest: EvidenceManifest) -> EvidenceIndexer:
    """创建并扫描当前 run 的证据索引。"""
    return EvidenceIndexer(Path(raw_dir), manifest).scan()
