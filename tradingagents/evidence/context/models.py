"""Run Context Models - 统一的上下文数据结构"""

from __future__ import annotations

from typing import Any, Optional
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class EvidenceSummary:
    """证据摘要（用于列表展示）"""
    evidence_id: str
    evidence_type: str
    provider: str
    summary: str
    timestamp: Optional[str] = None
    tags: list[str] = field(default_factory=list)


@dataclass
class EvidenceDetail:
    """证据详情（完整数据）"""
    evidence_id: str
    evidence_type: str
    provider: str
    summary: str
    timestamp: Optional[str] = None
    tags: list[str] = field(default_factory=list)
    raw_payload: dict = field(default_factory=dict)
    lineage: list[str] = field(default_factory=list)
    quality_scores: dict = field(default_factory=dict)
    processing_level: Optional[str] = None
    processing_chain: list[str] = field(default_factory=list)


@dataclass
class EvidenceChain:
    """证据链信息"""
    evidence_id: str
    evidence_type: str
    provider: str
    lineage: list[str]
    descendants: list[str]
    processing_chain: list[str]
    quality_scores: dict
    processing_level: str


@dataclass
class AnalystSummary:
    """分析师输出摘要"""
    role_id: str
    narrative_preview: str
    cited_evidence_count: int
    fields_keys: list[str]


@dataclass
class AnalystOutput:
    """分析师完整输出"""
    role_id: str
    narrative: str
    fields: dict
    cited_evidence: list[str]


@dataclass
class PMDecision:
    """PM 决策"""
    role_id: str
    narrative: str
    fields: dict
    cited_evidence: list[str]


@dataclass
class RunMeta:
    """运行元信息"""
    run_id: str
    ticker: str
    started_at: Optional[str]
    config_snapshot: dict


@dataclass
class RunContextData:
    """完整的 Run 目录加载数据"""
    run_id: str
    run_dir: Path
    evidence_summaries: list  # EvidenceSummary or EvidenceIndexEntry
    evidence_details: dict[str, Any]  # 惰性加载，不预先填充
    analyst_outputs: dict[str, AnalystOutput]
    pm_decision: Optional[Any]  # PMDecision or dict
    run_meta: RunMeta
    indexer: Any = None  # EvidenceIndexer 实例
    loaded_at: datetime = field(default_factory=datetime.now)