"""基于当前 run 基本面证据执行有界 LangChain 分析的角色。"""

from __future__ import annotations

from typing import Any

from tradingagents.roles.base import AnalystRole, RoleBase, RoleOutput
from tradingagents.roles.langchain_base import LangChainAnalystMixin
from tradingagents.utils.json_parser import extract_json


class FundamentalsAnalyst(RoleBase, AnalystRole, LangChainAnalystMixin):
    role_id = "fundamentals_analyst"
    consumes = {"fundamentals_raw", "financials_raw", "insider_raw"}
    produces = {"fundamental_score"}
    template = "analysts/fundamentals_spec.yaml"
    verbose = False

    # Use LangChainAnalystMixin's analyze and prepare_context (MRO puts RoleBase first)
    analyze = LangChainAnalystMixin.analyze
    prepare_context = LangChainAnalystMixin.prepare_context

    def parse_output(self, raw_response: str) -> RoleOutput:
        data = extract_json(raw_response)
        if not isinstance(data, dict):
            raise ValueError("Fundamentals Analyst response did not contain a valid JSON object")

        fundamental_score = data.get("fundamental_score")
        if not isinstance(fundamental_score, (int, float)) or not (0.0 <= fundamental_score <= 1.0):
            raise ValueError("Fundamentals Analyst fundamental_score must be a float 0.0-1.0")

        narrative = data.get("narrative")
        if not isinstance(narrative, str) or not narrative.strip():
            raise ValueError("Fundamentals Analyst response is missing a non-empty narrative")

        core_findings = data.get("core_findings")
        if not isinstance(core_findings, dict):
            raise ValueError("Fundamentals Analyst core_findings must be a JSON object")

        cited_evidence = data.get("cited_evidence")
        if not isinstance(cited_evidence, list) or not all(
            isinstance(evidence_id, str) for evidence_id in cited_evidence
        ):
            raise ValueError("Fundamentals Analyst cited_evidence must be a list of IDs")

        data_suggestions = data.get("data_suggestions")
        if not isinstance(data_suggestions, list):
            raise ValueError("Fundamentals Analyst data_suggestions must be a list")

        return RoleOutput(
            role_id=self.role_id,
            stance="neutral",
            fields={
                "fundamental_score": float(fundamental_score),
                "core_findings": core_findings,
                "data_suggestions": data_suggestions,
            },
            narrative=narrative,
            cited_evidence=cited_evidence,
        )


FundamentalsAnalyst = FundamentalsAnalyst
