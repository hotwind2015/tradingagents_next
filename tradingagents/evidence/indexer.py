"""Evidence Indexer - 通用证据索引器

约定优于配置：自动扫描 raw 目录，推断 schema，建立统一索引
零硬编码：不关心具体证据类型，只按约定读取标准字段
"""

from __future__ import annotations

import json
import hashlib
from pathlib import Path
from typing import Any
from dataclasses import dataclass, field
from datetime import datetime
from collections import defaultdict

from tradingagents.evidence.view import EvidenceView
from tradingagents.models.evidence import EvidenceManifest, EvidenceItem


@dataclass
class FieldSchema:
    """字段级 Schema"""
    name: str
    type: str  # "str", "int", "float", "bool", "dict", "list", "date", "unknown"
    description: str = ""
    sample: Any = None


@dataclass
class TypeSchema:
    """证据类型级 Schema"""
    evidence_type: str
    fields: dict[str, FieldSchema] = field(default_factory=dict)
    providers: set[str] = field(default_factory=set)
    required_fields: set[str] = field(default_factory=set)
    optional_fields: set[str] = field(default_factory=set)
    description: str = ""
    updated_at: datetime = field(default_factory=datetime.now)
    
    def add_field(self, name: str, value: Any, required: bool = False):
        """添加/更新字段 schema"""
        if name not in self.fields:
            field_type = self._infer_type(name)
            self.fields[name] = FieldSchema(
                name=name,
                type=field_type,
                sample=self._get_sample(value)
            )
        if required:
            self.required_fields.add(name)
        else:
            self.optional_fields.add(name)
        self.updated_at = datetime.now()
    
    def _infer_type(self, name: str) -> str:
        """根据字段名推断类型"""
        name_lower = name.lower()
        if any(k in name_lower for k in ["date", "time", "timestamp", "at"]):
            return "date"
        if any(k in name_lower for k in ["id", "ref", "code", "symbol"]):
            return "str"
        if any(k in name_lower for k in ["price", "value", "rate", "ratio", "score", "pct"]):
            return "float"
        if any(k in name_lower for k in ["count", "num", "volume", "qty", "quantity"]):
            return "int"
        if any(k in name_lower for k in ["is_", "has_", "flag", "enabled"]):
            return "bool"
        return "unknown"
    
    def _get_sample(self, value: Any) -> Any:
        """获取样本值（截断）"""
        if isinstance(value, (str, int, float, bool)) or value is None:
            return value
        if isinstance(value, dict):
            return {k: v for k, v in list(value.items())[:3]}
        if isinstance(value, list):
            return value[:3]
        return str(type(value))


@dataclass
class EvidenceIndexEntry:
    """索引条目"""
    evidence_id: str
    evidence_type: str
    provider: str
    summary: str
    fetched_at: str | None
    tags: list[str]
    raw_ref: str  # raw 文件相对路径
    schema_hash: str  # raw_payload 结构哈希
    available_fields: list[str]  # 可用字段列表
    lineage: list[str]
    tags_list: list[str]


class SchemaRegistry:
    """Schema 注册表 - 维护每种类型的字段结构"""
    
    def __init__(self):
        self._schemas: dict[str, TypeSchema] = {}
    
    def get_or_create(self, evidence_type: str) -> TypeSchema:
        if evidence_type not in self._schemas:
            self._schemas[evidence_type] = TypeSchema(evidence_type=evidence_type)
        return self._schemas[evidence_type]
    
    def register_field(self, evidence_type: str, field_name: str, value: Any, provider: str, required: bool = False):
        """注册字段"""
        schema = self.get_or_create(evidence_type)
        schema.add_field(evidence_type, value)
        schema.providers.add(evidence_type)
    
    def get_schema(self, evidence_type: str) -> TypeSchema | None:
        return self._schemas.get(evidence_type)
    
    def get_all_schemas(self) -> dict:
        return {k: {
            "evidence_type": v.evidence_type,
            "fields": {k: {"type": f.type, "description": f.description, "sample": f.sample} 
                      for k, f in v.fields.items()},
            "required_fields": list(v.required_fields),
            "optional_fields": list(v.optional_fields),
            "providers": list(v.providers),
        } for k, v in self._schemas.items()}


class EvidenceIndexer:
    """通用证据索引器 - 扫描 raw 目录，建立统一索引"""
    
    def __init__(self, raw_dir: Path, manifest: EvidenceManifest):
        self.raw_dir = Path(raw_dir)
        self.manifest = manifest
        self.index: dict[str, EvidenceIndexEntry] = {}
        self.by_type: dict[str, list[EvidenceIndexEntry]] = defaultdict(list)
        self.by_provider: dict[str, list[EvidenceIndexEntry]] = defaultdict(list)
        self.schema_registry = SchemaRegistry()
        self._scan_complete = False
    
    def scan(self) -> "EvidenceIndexer":
        """扫描 raw 目录，建立索引"""
        if self._scan_complete:
            return self
        
        # 从 manifest 获取所有证据项
        for item in self.manifest.items:
            self._index_item(item)
        
        self._scan_complete = True
        return self
    
    def _index_item(self, item: EvidenceItem):
        """索引单个证据项"""
        raw_file = self.raw_dir / f"{item.evidence_id}.json"
        raw_data = {}
        schema_hash = ""
        available_fields = []
        
        if raw_file.exists():
            try:
                raw_data = json.loads(raw_file.read_text(encoding="utf-8"))
                # 计算 schema 哈希
                payload = raw_data.get("raw_payload", raw_data)
                if isinstance(payload, dict):
                    available_fields = list(payload.keys())
                    schema_str = json.dumps(sorted(payload.keys()), sort_keys=True)
                    schema_hash = hashlib.md5(schema_str.encode()).hexdigest()[:8]
            except Exception:
                pass
        
        entry = EvidenceIndexEntry(
            evidence_id=item.evidence_id,
            evidence_type=item.evidence_type,
            provider=item.provider,
            summary=item.summary,
            fetched_at=item.fetched_at.isoformat() if item.fetched_at else None,
            tags=getattr(item, 'tags', []),
            raw_ref=f"{item.evidence_id}.json",
            schema_hash=schema_hash,
            available_fields=available_fields,
            lineage=item.lineage,
            tags_list=getattr(item, 'tags', []),
        )
        
        self.index[item.evidence_id] = entry
        self.by_type[item.evidence_type].append(entry)
        self.by_provider[item.provider].append(entry)
        
        # 注册 schema（使用 raw_payload 推断字段）
        if raw_data:
            payload = raw_data.get("raw_payload", raw_data)
            if isinstance(payload, dict):
                for field_name, value in payload.items():
                    self.schema_registry.register_field(
                        item.evidence_type, 
                        field_name, 
                        value, 
                        item.provider
                    )
    
    def get_by_type(self, evidence_type: str) -> list[EvidenceIndexEntry]:
        return self.by_type.get(evidence_type, [])
    
    def get_by_provider(self, provider: str) -> list[EvidenceIndexEntry]:
        return self.by_provider.get(provider, [])
    
    def get(self, evidence_id: str) -> EvidenceIndexEntry | None:
        return self.index.get(evidence_id)
    
    def get_all(self) -> list[EvidenceIndexEntry]:
        return list(self.index.values())
    
    def get_schemas(self) -> dict:
        return self.schema_registry.get_all_schemas()
    
    def get_by_type_names(self, types: list[str]) -> list[EvidenceIndexEntry]:
        result = []
        for t in types:
            result.extend(self.by_type.get(t, []))
        return result
    
    def get_stats(self) -> dict:
        return {
            "total": len(self.index),
            "by_type": {k: len(v) for k, v in self.by_type.items()},
            "by_provider": {k: len(v) for k, v in self.by_provider.items()},
            "schemas": self.get_schemas(),
        }


def create_indexer(raw_dir: Path, manifest: EvidenceManifest) -> EvidenceIndexer:
    """工厂函数：创建并扫描索引器"""
    return EvidenceIndexer(Path(raw_dir), manifest).scan()