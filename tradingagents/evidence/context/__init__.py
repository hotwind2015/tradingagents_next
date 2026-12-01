"""Run Context - 统一的运行上下文访问层（迁移自 run_context）"""

from .models import (
    EvidenceSummary,
    EvidenceDetail,
    EvidenceChain,
    AnalystSummary,
    AnalystOutput,
    PMDecision,
    RunMeta,
    RunContextData,
)

from .loader import RunContextLoader
from .tools import (
    set_loader,
    get_loader,
    get_indexer,
    list_evidence,
    get_evidence,
    get_evidence_fields,
    search_evidence,
    list_analyst_outputs,
    get_analyst_output,
    get_pm_decision,
    list_available_context,
    list_evidence_types,
    get_evidence_schema,
    create_evidence_tools,
    TOOLS,
)

__all__ = [
    # Models
    "EvidenceSummary",
    "EvidenceDetail", 
    "EvidenceChain",
    "AnalystSummary",
    "AnalystOutput",
    "PMDecision",
    "RunMeta",
    "RunContextData",
    # Loader
    "RunContextLoader",
    # Tools
    "set_loader",
    "get_loader",
    "get_indexer",
    "list_evidence",
    "get_evidence",
    "get_evidence_fields",
    "search_evidence",
    "list_analyst_outputs",
    "get_analyst_output",
    "get_pm_decision",
    "list_available_context",
    "list_evidence_types",
    "get_evidence_schema",
    "create_evidence_tools",
    "TOOLS",
]