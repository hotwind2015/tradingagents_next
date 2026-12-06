"""研究综合角色：汇总多空证据并输出客观研究结论。"""

from __future__ import annotations

from typing import Any

from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.roles.langchain_base import LangChainAnalystMixin
from tradingagents.utils.json_parser import extract_json


def _require_text(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Research Manager response is missing non-empty text field: {key}")
    return value.strip()


def _require_list(data: dict[str, Any], key: str) -> list[Any]:
    if key not in data:
        raise ValueError(f"Research Manager response is missing list field: {key}")
    value = data.get(key)
    if not isinstance(value, list):
        raise ValueError(f"Research Manager field {key!r} must be a list")
    return value


def _optional_list(data: dict[str, Any], key: str) -> list[Any]:
    value = data.get(key, [])
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"Research Manager field {key!r} must be a list")
    return value


class ResearchManager(LangChainAnalystMixin, RoleBase):
    role_id = "research_manager"
    consumes = {
        "market_outlook",
        "sentiment_report",
        "news_impact",
        "fundamental_score",
    }
    produces = {"research_conclusion"}
    template = "analysts/research_manager_spec.yaml"
    verbose = False

    def prepare_context(self, ctx) -> dict[str, Any]:
        """注入上游分析师输出供 system prompt 使用。"""
        base = LangChainAnalystMixin.prepare_context(self, ctx)
        upstream = {}
        for role_id in (
            "market_analyst",
            "sentiment_analyst",
            "news_analyst",
            "fundamentals_analyst",
        ):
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
            raise ValueError(
                "Research Manager response did not contain a valid JSON object"
            )

        research_conclusion = _require_text(data, "research_conclusion")
        bull_case = _require_text(data, "bull_case")
        bear_case = _require_text(data, "bear_case")
        narrative = _require_text(data, "narrative")

        return RoleOutput(
            role_id=self.role_id,
            stance="neutral",
            fields={
                "research_conclusion": research_conclusion,
                "bull_case": bull_case,
                "bear_case": bear_case,
                "key_drivers": _require_list(data, "key_drivers"),
                "key_risks": _require_list(data, "key_risks"),
                "catalysts": _optional_list(data, "catalysts"),
                "risk_factors": _optional_list(data, "risk_factors"),
                "scenario_analysis": _optional_list(data, "scenario_analysis"),
                "bull_bear_table": _optional_list(data, "bull_bear_table"),
                "key_evidence_summary": _optional_list(
                    data, "key_evidence_summary"
                ),
                "data_suggestions": _optional_list(data, "data_suggestions"),
            },
            narrative=narrative,
            cited_evidence=_optional_list(data, "cited_evidence"),
        )


ResearchManager = ResearchManager
