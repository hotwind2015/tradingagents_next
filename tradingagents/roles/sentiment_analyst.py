"""基于当前 run 情绪证据执行有界 LangChain 分析的角色。"""

from __future__ import annotations

from typing import Any

from tradingagents.evidence.data_refs import normalize_data_refs
from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.roles.langchain_base import LangChainAnalystMixin
from tradingagents.utils.json_parser import extract_json


class SentimentAnalyst(LangChainAnalystMixin, RoleBase):
    role_id = "sentiment_analyst"
    consumes = {"news_raw", "sentiment_social_stocktwits", "sentiment_social_reddit"}
    produces = {"sentiment_report"}
    template = "analysts/sentiment_spec.yaml"
    verbose = False

    def parse_output(self, raw_response: str) -> RoleOutput:
        data = extract_json(raw_response)
        if not isinstance(data, dict):
            raise ValueError("Sentiment Analyst response did not contain a valid JSON object")

        overall_band = data.get("overall_band")
        valid_bands = {
            "Bullish",
            "Mildly Bullish",
            "Neutral",
            "Mixed",
            "Mildly Bearish",
            "Bearish",
        }
        if not isinstance(overall_band, str) or overall_band not in valid_bands:
            raise ValueError(
                f"Sentiment Analyst overall_band must be one of {valid_bands}"
            )

        overall_score = data.get("overall_score")
        if not isinstance(overall_score, int) or not (0 <= overall_score <= 10):
            raise ValueError("Sentiment Analyst overall_score must be an integer 0-10")

        confidence = data.get("confidence")
        if not isinstance(confidence, str) or confidence not in {"low", "medium", "high"}:
            raise ValueError("Sentiment Analyst confidence must be low, medium, or high")

        narrative = data.get("narrative")
        if not isinstance(narrative, str) or not narrative.strip():
            raise ValueError("Sentiment Analyst response is missing a non-empty narrative")

        cited_evidence = data.get("cited_evidence")
        if not isinstance(cited_evidence, list) or not all(
            isinstance(evidence_id, str) for evidence_id in cited_evidence
        ):
            raise ValueError("Sentiment Analyst cited_evidence must be a list of IDs")

        data_suggestions = data.get("data_suggestions")
        if not isinstance(data_suggestions, list):
            raise ValueError("Sentiment Analyst data_suggestions must be a list")

        data_refs = normalize_data_refs(data.get("data_refs", []))

        return RoleOutput(
            role_id=self.role_id,
            stance=overall_band,
            fields={
                "overall_band": overall_band,
                "overall_score": overall_score,
                "confidence": confidence,
                "data_refs": data_refs,
                "data_suggestions": data_suggestions,
            },
            narrative=narrative,
            cited_evidence=cited_evidence,
        )


SentimentAnalyst = SentimentAnalyst
