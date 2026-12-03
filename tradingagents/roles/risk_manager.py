"""基于交易计划和全维度证据执行有界 LangChain 风险评估的角色。"""

from __future__ import annotations

from typing import Any

from tradingagents.roles.base import AnalystRole, RoleBase, RoleOutput
from tradingagents.roles.langchain_base import LangChainAnalystMixin
from tradingagents.utils.json_parser import extract_json


class RiskManager(RoleBase, AnalystRole, LangChainAnalystMixin):
    role_id = "risk_manager"
    consumes = {"trader_plan", "market_outlook", "sentiment_report", "news_impact", "fundamental_score"}
    produces = {"risk_assessment"}
    template = "analysts/risk_manager_spec.yaml"
    verbose = False

    def prepare_context(self, ctx) -> dict[str, Any]:
        """注入上游分析师输出供 system prompt 使用。"""
        base = super().prepare_context(ctx)
        upstream = {}
        for role_id in ("trader", "market_analyst", "sentiment_analyst", "news_analyst", "fundamentals_analyst"):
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
            raise ValueError("Risk Manager response did not contain a valid JSON object")

        risk_assessment = data.get("risk_assessment")
        if not isinstance(risk_assessment, str) or not risk_assessment.strip():
            raise ValueError("Risk Manager response is missing a non-empty risk_assessment")

        aggressive_view = data.get("aggressive_view")
        if not isinstance(aggressive_view, str):
            raise ValueError("Risk Manager aggressive_view must be a string")

        conservative_view = data.get("conservative_view")
        if not isinstance(conservative_view, str):
            raise ValueError("Risk Manager conservative_view must be a string")

        neutral_view = data.get("neutral_view")
        if not isinstance(neutral_view, str):
            raise ValueError("Risk Manager neutral_view must be a string")

        risk_factors = data.get("risk_factors")
        if not isinstance(risk_factors, list):
            raise ValueError("Risk Manager risk_factors must be a list")

        mitigation_strategies = data.get("mitigation_strategies")
        if not isinstance(mitigation_strategies, list):
            raise ValueError("Risk Manager mitigation_strategies must be a list")

        position_limits = data.get("position_limits")
        if not isinstance(position_limits, dict):
            raise ValueError("Risk Manager position_limits must be a JSON object")

        stop_loss_rules = data.get("stop_loss_rules")
        if not isinstance(stop_loss_rules, dict):
            raise ValueError("Risk Manager stop_loss_rules must be a JSON object")

        portfolio_heat = data.get("portfolio_heat")
        if not isinstance(portfolio_heat, dict):
            raise ValueError("Risk Manager portfolio_heat must be a JSON object")

        correlation_analysis = data.get("correlation_analysis")
        if not isinstance(correlation_analysis, dict):
            raise ValueError("Risk Manager correlation_analysis must be a JSON object")

        stress_test_results = data.get("stress_test_results")
        if not isinstance(stress_test_results, list):
            raise ValueError("Risk Manager stress_test_results must be a list")

        risk_reward_matrix = data.get("risk_reward_matrix")
        if not isinstance(risk_reward_matrix, list):
            raise ValueError("Risk Manager risk_reward_matrix must be a list")

        aggressive_conservative_table = data.get("aggressive_conservative_table")
        if not isinstance(aggressive_conservative_table, list):
            raise ValueError("Risk Manager aggressive_conservative_table must be a list")

        narrative = data.get("narrative")
        if not isinstance(narrative, str) or not narrative.strip():
            raise ValueError("Risk Manager response is missing a non-empty narrative")

        cited_evidence = data.get("cited_evidence")
        if not isinstance(cited_evidence, list) or not all(
            isinstance(evidence_id, str) for evidence_id in cited_evidence
        ):
            raise ValueError("Risk Manager cited_evidence must be a list of IDs")

        data_suggestions = data.get("data_suggestions")
        if not isinstance(data_suggestions, list):
            raise ValueError("Risk Manager data_suggestions must be a list")

        return RoleOutput(
            role_id=self.role_id,
            stance="neutral",
            fields={
                "risk_assessment": risk_assessment,
                "aggressive_view": aggressive_view,
                "conservative_view": conservative_view,
                "neutral_view": neutral_view,
                "risk_factors": risk_factors,
                "mitigation_strategies": mitigation_strategies,
                "position_limits": position_limits,
                "stop_loss_rules": stop_loss_rules,
                "portfolio_heat": portfolio_heat,
                "correlation_analysis": correlation_analysis,
                "stress_test_results": stress_test_results,
                "risk_reward_matrix": risk_reward_matrix,
                "aggressive_conservative_table": aggressive_conservative_table,
                "data_suggestions": data_suggestions,
            },
            narrative=narrative,
            cited_evidence=cited_evidence,
        )


RiskManager = RiskManager
