"""基于当前 run 新闻证据执行有界 LangChain 分析的角色。"""

from __future__ import annotations

from typing import Any

from tradingagents.roles.base import AnalystRole, RoleBase, RoleOutput
from tradingagents.roles.langchain_base import LangChainAnalystMixin
from tradingagents.utils.json_parser import extract_json


class NewsAnalyst(RoleBase, AnalystRole, LangChainAnalystMixin):
    role_id = "news_analyst"
    consumes = {"news_raw", "global_news_raw", "macro_raw"}
    produces = {"news_impact"}
    template = "analysts/news_spec.yaml"
    verbose = False

    # Use LangChainAnalystMixin's analyze and prepare_context (MRO puts RoleBase first)
    analyze = LangChainAnalystMixin.analyze
    prepare_context = LangChainAnalystMixin.prepare_context

    def parse_output(self, raw_response: str) -> RoleOutput:
        data = extract_json(raw_response)
        if not isinstance(data, dict):
            raise ValueError("News Analyst response did not contain a valid JSON object")

        news_impact = data.get("news_impact")
        if not isinstance(news_impact, str) or news_impact not in {"positive", "negative", "neutral"}:
            raise ValueError("News Analyst news_impact must be positive, negative, or neutral")

        narrative = data.get("narrative")
        if not isinstance(narrative, str) or not narrative.strip():
            raise ValueError("News Analyst response is missing a non-empty narrative")

        core_signals = data.get("core_signals")
        if not isinstance(core_signals, dict):
            raise ValueError("News Analyst core_signals must be a JSON object")

        cited_evidence = data.get("cited_evidence")
        if not isinstance(cited_evidence, list) or not all(
            isinstance(evidence_id, str) for evidence_id in cited_evidence
        ):
            raise ValueError("News Analyst cited_evidence must be a list of IDs")

        data_suggestions = data.get("data_suggestions")
        if not isinstance(data_suggestions, list):
            raise ValueError("News Analyst data_suggestions must be a list")

        return RoleOutput(
            role_id=self.role_id,
            stance=news_impact,
            fields={
                "news_impact": news_impact,
                "core_signals": core_signals,
                "data_suggestions": data_suggestions,
            },
            narrative=narrative,
            cited_evidence=cited_evidence,
        )


NewsAnalyst = NewsAnalyst
