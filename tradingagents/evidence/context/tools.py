"""Run Context Tools - 给 LLM 的上下文访问工具集

基于 EvidenceIndexer 提供字段级查询能力
"""

from __future__ import annotations

from typing import Any, Optional
from langchain_core.tools import tool
from pydantic import BaseModel, Field, model_validator


# 全局 loader 实例（由 ReportRole 初始化时设置）
_loader = None
_indexer = None


def set_loader(loader):
    """设置全局 loader（ReportRole 初始化时调用）"""
    global _loader, _indexer
    _loader = loader
    # 延迟初始化 indexer
    _indexer = None


def get_loader():
    """获取 loader 实例"""
    if _loader is None:
        raise RuntimeError("RunContextLoader not initialized. Call set_loader() first.")
    return _loader


def get_indexer():
    """获取 indexer 实例（懒加载）"""
    global _indexer
    if _indexer is None:
        from tradingagents.evidence.indexer import create_indexer
        from tradingagents.models.evidence import EvidenceManifest
        from pathlib import Path
        
        loader = get_loader()
        ctx = loader.load()
        manifest_path = ctx.run_dir / "evidence_manifest.json"
        manifest = EvidenceManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        raw_dir = ctx.run_dir / "raw"
        _indexer = create_indexer(raw_dir, manifest)
    return _indexer


# === Tool Input Schemas ===

class ListEvidenceInput(BaseModel):
    evidence_type: Optional[str] = Field(None, description="证据类型过滤，如 market_indicators, fundamentals_raw")
    provider: Optional[str] = Field(None, description="Provider 过滤，如 yfinance_kline")


class GetEvidenceInput(BaseModel):
    evidence_id: str = Field(..., description="证据 ID，如 ev-0001")
    fields: Optional[list[str]] = Field(None, description="需要的字段列表，如 ['indicator', 'values', 'as_of_date']，默认返回所有")


class SearchEvidenceInput(BaseModel):
    query: str = Field(..., description="搜索关键词")
    evidence_type: Optional[str] = Field(None, description="证据类型过滤")


class GetAnalystOutputInput(BaseModel):
    role: Optional[str] = Field(None, description="分析师角色 ID，如 market_analyst, fundamentals_analyst")
    role_id: Optional[str] = Field(None, description="分析师角色 ID (别名)")
    
    @model_validator(mode='after')
    def check_role(self):
        if not self.role and not self.role_id:
            raise ValueError("必须提供 role 或 role_id 参数")
        return self


class GetEvidenceSchemaInput(BaseModel):
    evidence_type: str = Field(..., description="证据类型，如 market_indicators")


# === Tools ===

@tool
def list_available_context() -> str:
    """列出所有可用的上下文类型（证据类型分布、分析师列表、PM决策等）"""
    from tradingagents.evidence.context import get_loader
    loader = get_loader()
    ctx = loader.load()
    
    parts = []
    parts.append(f"=== Run Context: {ctx.run_id} ===")
    parts.append(f"证据总数: {len(ctx.evidence_summaries)}")
    parts.append(f"分析师数: {len(ctx.analyst_outputs)}")
    parts.append(f"PM决策: {'有' if ctx.pm_decision else '无'}")
    
    # 证据类型统计
    type_counts = {}
    for s in ctx.evidence_summaries:
        type_counts[s.evidence_type] = type_counts.get(s.evidence_type, 0) + 1
    parts.append("证据类型分布:")
    for t, c in sorted(type_counts.items()):
        parts.append(f"  - {t}: {c}")
    
    # 分析师列表
    parts.append("分析师:")
    for role_id in ctx.analyst_outputs:
        parts.append(f"  - {role_id}")
    
    return "\n".join(parts)


@tool
def list_evidence_types() -> str:
    """列出所有可用的证据类型及其 schema 信息"""
    from tradingagents.evidence.context import get_indexer
    indexer = get_indexer()
    stats = indexer.get_stats()
    
    parts = ["=== 证据类型 Schema ==="]
    for schema_name, schema_info in stats.get("schemas", {}).items():
        parts.append(f"\n--- {schema_name} ---")
        parts.append(f"  Providers: {', '.join(schema_info.get('providers', []))}")
        parts.append(f"  必填字段: {', '.join(schema_info.get('required_fields', [])) or '无'}")
        parts.append(f"  可选字段: {', '.join(schema_info.get('optional_fields', [])) or '无'}")
        for field_name, field_info in schema_info.get('fields', {}).items():
            parts.append(f"  - {field_name}: {field_info['type']} (示例: {field_info['sample']})")
    
    return "\n".join(parts)


@tool
def list_evidence(evidence_type: Optional[str] = None, provider: Optional[str] = None) -> str:
    """列出所有可用证据，可按类型和 provider 过滤"""
    from tradingagents.evidence.context import get_loader
    loader = get_loader()
    ctx = loader.load()
    summaries = ctx.evidence_summaries
    
    if evidence_type:
        summaries = [s for s in summaries if s.evidence_type == evidence_type]
    if provider:
        summaries = [s for s in summaries if s.provider == provider]
    
    if not summaries:
        return "未找到匹配的证据"
    
    lines = []
    for s in summaries:
        lines.append(f"- {s.evidence_id} [{s.evidence_type}] {s.provider}: {s.summary}")
    return "\n".join(lines)


@tool
def get_evidence(evidence_id: str, fields: Optional[list[str]] = None) -> str:
    """获取指定证据的数据，支持字段级查询（fields 参数指定需要的字段）"""
    from tradingagents.evidence.indexer import create_indexer
    from tradingagents.models.evidence import EvidenceManifest
    from pathlib import Path
    from tradingagents.evidence.context import get_loader
    
    loader = get_loader()
    ctx = loader.load()
    
    # 从 indexer 获取 raw_ref
    indexer = get_indexer()
    entry = indexer.get(evidence_id)
    if not entry:
        return f"证据 {evidence_id} 不存在"
    
    # 加载 raw 文件
    raw_file = ctx.run_dir / "raw" / entry.raw_ref
    if not raw_file.exists():
        return f"证据原始文件不存在: {entry.raw_ref}"
    
    import json
    raw_data = json.loads(raw_file.read_text(encoding="utf-8"))
    payload = raw_data.get("raw_payload", raw_data)
    
    # 字段过滤
    if fields and isinstance(payload, dict):
        filtered = {k: v for k, v in payload.items() if k in fields}
        payload = filtered
    
    result = {
        "evidence_id": entry.evidence_id,
        "evidence_type": entry.evidence_type,
        "provider": entry.provider,
        "summary": entry.summary,
        "fetched_at": entry.fetched_at,
        "lineage": entry.lineage,
        "schema_hash": entry.schema_hash,
        "available_fields": entry.available_fields,
    }
    if isinstance(payload, dict):
        # 限制大小
        result["raw_payload"] = {k: v for k, v in list(payload.items())[:20]}
    
    return json.dumps(result, ensure_ascii=False, indent=2)


@tool
def get_evidence_fields(evidence_id: str, fields: list[str]) -> str:
    """获取指定证据的特定字段（精确字段级查询）"""
    from tradingagents.evidence.indexer import create_indexer
    from tradingagents.models.evidence import EvidenceManifest
    from pathlib import Path
    from tradingagents.evidence.context import get_loader
    
    loader = get_loader()
    ctx = loader.load()
    
    indexer = get_indexer()
    entry = indexer.get(evidence_id)
    if not entry:
        return f"证据 {evidence_id} 不存在"
    
    raw_file = ctx.run_dir / "raw" / entry.raw_ref
    if not raw_file.exists():
        return f"证据原始文件不存在"
    
    import json
    raw_data = json.loads(raw_file.read_text(encoding="utf-8"))
    payload = raw_data.get("raw_payload", raw_data)
    
    if isinstance(payload, dict):
        filtered = {k: v for k, v in payload.items() if k in fields}
        return json.dumps({
            "evidence_id": evidence_id,
            "fields": filtered,
            "requested_fields": fields,
        }, ensure_ascii=False, indent=2)
    
    return f"证据 {evidence_id} 的 payload 不是对象格式"


@tool
def search_evidence(query: str, evidence_type: Optional[str] = None) -> str:
    """搜索证据摘要"""
    from tradingagents.evidence.context import get_loader
    loader = get_loader()
    ctx = loader.load()
    summaries = ctx.evidence_summaries
    
    if evidence_type:
        summaries = [s for s in summaries if s.evidence_type == evidence_type]
    
    query_lower = query.lower()
    matches = [s for s in summaries if query_lower in s.summary.lower()]
    
    if not matches:
        return f"未找到包含 '{query}' 的证据"
    
    lines = []
    for s in matches:
        lines.append(f"- {s.evidence_id} [{s.evidence_type}] {s.provider}: {s.summary}")
    return "\n".join(lines)


@tool
def get_evidence_schema(evidence_type: str) -> str:
    """获取指定证据类型的完整 Schema 定义"""
    from tradingagents.evidence.context import get_indexer
    indexer = get_indexer()
    schema = indexer.schema_registry.get_schema(evidence_type)
    if not schema:
        return f"证据类型 {evidence_type} 不存在或未扫描到"
    
    import json
    return json.dumps({
        "evidence_type": schema.evidence_type,
        "fields": {k: {"type": f.type, "description": f.description, "sample": f.sample} 
                  for k, f in schema.fields.items()},
        "required_fields": list(schema.required_fields),
        "optional_fields": list(schema.optional_fields),
        "providers": list(schema.providers),
    }, ensure_ascii=False, indent=2)


@tool
def list_analyst_outputs() -> str:
    """列出所有可用的分析师输出"""
    from tradingagents.evidence.context import get_loader
    loader = get_loader()
    ctx = loader.load()
    
    if not ctx.analyst_outputs:
        return "无分析师输出"
    
    lines = []
    for role_id, output in ctx.analyst_outputs.items():
        preview = output.narrative[:100] + "..." if len(output.narrative) > 100 else output.narrative
        lines.append(f"- {role_id}: {preview} (引用证据: {len(output.cited_evidence)} 条)")
    return "\n".join(lines)


@tool(args_schema=GetAnalystOutputInput)
def get_analyst_output(role: str = None, role_id: str = None) -> str:
    """获取指定分析师的完整输出（支持 role 或 role_id 参数）"""
    actual_role = role or role_id
    if not actual_role:
        return "错误：必须提供 role 或 role_id 参数"
    
    from tradingagents.evidence.context import get_loader
    loader = get_loader()
    ctx = loader.load()
    
    output = ctx.analyst_outputs.get(actual_role)
    if not output:
        return f"分析师 {actual_role} 不存在"
    
    import json
    return json.dumps({
        "role_id": output.role_id,
        "narrative": output.narrative,
        "fields": output.fields,
        "cited_evidence": output.cited_evidence,
    }, ensure_ascii=False, indent=2)


@tool
def get_pm_decision() -> str:
    """获取 PM 投资决策完整信息"""
    from tradingagents.evidence.context import get_loader
    loader = get_loader()
    ctx = loader.load()
    
    pm = ctx.pm_decision
    if not pm:
        return "PM 决策不可用"
    
    import json
    return json.dumps({
        "role_id": pm.role_id,
        "narrative": pm.narrative,
        "fields": pm.fields,
        "cited_evidence": pm.cited_evidence,
    }, ensure_ascii=False, indent=2)


def create_evidence_tools(evidence_view, run_dir: str, pm_decision=None, analyst_outputs=None) -> list:
    """创建证据工具列表（用于 LangGraph）"""
    # 这里可以根据需要创建特定的工具
    # 目前返回默认的 TOOLS 列表
    return TOOLS


# 导出所有 tools
TOOLS = [
    list_available_context,
    list_evidence_types,
    list_evidence,
    get_evidence,
    get_evidence_fields,
    search_evidence,
    get_evidence_schema,
    list_analyst_outputs,
    get_analyst_output,
    get_pm_decision,
]