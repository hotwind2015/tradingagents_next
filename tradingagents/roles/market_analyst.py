"""基于当前 run 市场证据执行有界 LangChain 分析的角色。

工具调用循环、输出修复和限流控制统一复用
:class:`~tradingagents.roles.langchain_base.LangChainAnalystMixin`，本文件
只保留市场分析专属的输出解析。
"""

from __future__ import annotations

from tradingagents.evidence.data_refs import normalize_data_refs
from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.roles.langchain_base import LangChainAnalystMixin
from tradingagents.utils.json_parser import extract_json


class MarketAnalyst(LangChainAnalystMixin, RoleBase):
    role_id = "market_analyst"
    consumes = {"market_raw_kline", "market_verified_snapshot", "market_indicators"}
    produces = {"market_outlook"}
    template = "analysts/market_spec.yaml"
    verbose = False

    def parse_output(self, raw_response: str) -> RoleOutput:
        data = extract_json(raw_response)
        if not isinstance(data, dict):
            raise ValueError("Market Analyst response did not contain a valid JSON object")

        market_outlook = data.get("market_outlook")
        if not isinstance(market_outlook, str) or market_outlook not in {
            "bullish",
            "neutral",
            "bearish",
        }:
            raise ValueError(
                "Market Analyst market_outlook must be bullish, neutral, or bearish"
            )
        narrative = data.get("narrative")
        if not isinstance(narrative, str) or not narrative.strip():
            raise ValueError("Market Analyst response is missing a non-empty narrative")

        core_signals = data.get("core_signals")
        if not isinstance(core_signals, dict):
            raise ValueError("Market Analyst core_signals must be a JSON object")
        cited_evidence = data.get("cited_evidence")
        if not isinstance(cited_evidence, list) or not all(
            isinstance(evidence_id, str) for evidence_id in cited_evidence
        ):
            raise ValueError("Market Analyst cited_evidence must be a list of IDs")
        data_suggestions = data.get("data_suggestions")
        if not isinstance(data_suggestions, list):
            raise ValueError("Market Analyst data_suggestions must be a list")

        data_refs = normalize_data_refs(data.get("data_refs", []))

        return RoleOutput(
            role_id=self.role_id,
            stance=market_outlook,
            fields={
                "market_outlook": market_outlook,
                "core_signals": core_signals,
                "data_refs": data_refs,
                "data_suggestions": data_suggestions,
            },
            narrative=narrative,
            cited_evidence=cited_evidence,
        )
