"""基于上游分析师输出执行有界 LangChain 综合分析的角色。"""

from __future__ import annotations

from typing import Any

from tradingagents.roles.base import AnalystRole, RoleBase, RoleOutput
from tradingagents.roles.langchain_base import LangChainAnalystMixin
from tradingagents.utils.json_parser import extract_json


class ResearchManager(RoleBase, AnalystRole, LangChainAnalystMixin):
    role_id = "research_manager"
    consumes = {"market_outlook", "sentiment_report", "news_impact", "fundamental_score"}
    produces = {"investment_plan"}
    template = "analysts/research_manager_spec.yaml"
    verbose = False

    # Use LangChainAnalystMixin's analyze, prepare_context, and configure (MRO puts RoleBase first)
    analyze = LangChainAnalystMixin.analyze
    prepare_context = LangChainAnalystMixin.prepare_context
    configure = LangChainAnalystMixin.configure

    def prepare_context(self, ctx) -> dict[str, Any]:
        """注入上游分析师输出供 system prompt 使用。"""
        base = LangChainAnalystMixin.prepare_context(self, ctx)
        upstream = {}
        for role_id in ("market_analyst", "sentiment_analyst", "news_analyst", "fundamentals_analyst"):
            output = ctx.prior_outputs.get(role_id)
            if output:
                upstream[role_id] = {
                    "narrative": output.narrative,
                    "fields": output.fields,
                    "cited_evidence": output.cited_evidence,
                }
        base["upstream_analyses"] = upstream
        return base

    def parse_output(self, raw_response: str) -> RoleOutput:
        data = extract_json(raw_response)
        if not isinstance(data, dict):
            raise ValueError("Research Manager response did not contain a valid JSON object")

        investment_plan = data.get("investment_plan", "")
        if not isinstance(investment_plan, str):
            investment_plan = str(investment_plan)

        narrative = data.get("narrative", "")
        if not isinstance(narrative, str):
            narrative = str(narrative)

        bull_case = data.get("bull_case", "")
        if not isinstance(bull_case, str):
            bull_case = str(bull_case)

        bear_case = data.get("bear_case", "")
        if not isinstance(bear_case, str):
            bear_case = str(bear_case)

        key_drivers = data.get("key_drivers", [])
        if not isinstance(key_drivers, list):
            key_drivers = []

        key_risks = data.get("key_risks", [])
        if not isinstance(key_risks, list):
            key_risks = []

        catalysts = data.get("catalysts", [])
        if not isinstance(catalysts, list):
            catalysts = []

        risk_factors = data.get("risk_factors", [])
        if not isinstance(risk_factors, list):
            risk_factors = []

        position_sizing = data.get("position_sizing", {})
        if not isinstance(position_sizing, dict):
            position_sizing = {}

        entry_exit_strategy = data.get("entry_exit_strategy", {})
        if not isinstance(entry_exit_strategy, dict):
            entry_exit_strategy = {}

        bull_bear_table = data.get("bull_bear_table", [])
        if not isinstance(bull_bear_table, list):
            bull_bear_table = []

        key_evidence_summary = data.get("key_evidence_summary", [])
        if not isinstance(key_evidence_summary, list):
            key_evidence_summary = []

        cited_evidence = data.get("cited_evidence", [])
        if not isinstance(cited_evidence, list):
            cited_evidence = []

        data_suggestions = data.get("data_suggestions", [])
        if not isinstance(data_suggestions, list):
            data_suggestions = []

        return RoleOutput(
            role_id=self.role_id,
            stance="neutral",
            fields={
                "investment_plan": investment_plan,
                "bull_case": bull_case,
                "bear_case": bear_case,
                "key_drivers": key_drivers,
                "key_risks": key_risks,
                "catalysts": catalysts,
                "risk_factors": risk_factors,
                "position_sizing": position_sizing,
                "entry_exit_strategy": entry_exit_strategy,
                "bull_bear_table": bull_bear_table,
                "key_evidence_summary": key_evidence_summary,
                "data_suggestions": data_suggestions,
            },
            narrative=narrative,
            cited_evidence=cited_evidence,
        )


ResearchManager = ResearchManager