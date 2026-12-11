"""Three small analyst roles sharing one simple .j2 implementation."""

from __future__ import annotations

from typing import Any

from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.utils.json_parser import extract_json


class SimpleAnalyst(RoleBase):
    plugin_type = "role"
    metric_field = "metric"
    role_id = "simple_analyst"
    consumes: set[str] = set()
    produces: set[str] = set()
    template = "analysts/simple_analyst.j2"

    def prepare_context(self, ctx: Any) -> dict[str, Any]:
        return {
            "ticker": ctx.ticker,
            "output_language": ctx.lang,
            "role_name": self.role_id,
            "evidence": ctx.evidence.to_prompt_items(self.consumes, include_raw=False),
        }

    def parse_output(self, raw_response: str) -> RoleOutput:
        data = extract_json(raw_response)
        if not isinstance(data, dict):
            raise ValueError(f"{self.role_id} response must be a JSON object")
        narrative = str(data.get("narrative") or "").strip()
        if not narrative:
            raise ValueError(f"{self.role_id} response is missing narrative")
        return RoleOutput(
            role_id=self.role_id,
            fields={
                self.metric_field: data.get(self.metric_field),
                "data_suggestions": data.get("data_suggestions") or [],
            },
            narrative=narrative,
            cited_evidence=[
                str(item) for item in (data.get("cited_evidence") or []) if item
            ],
        )


class SimpleMarketAnalyst(SimpleAnalyst):
    role_id = "simple_market"
    consumes = {"market_raw_kline"}
    produces = {"market_outlook"}
    template = "analysts/simple_market.j2"
    metric_field = "market_outlook"


class SimpleNewsAnalyst(SimpleAnalyst):
    role_id = "simple_news"
    consumes = {"news_raw"}
    produces = {"news_outlook"}
    template = "analysts/simple_news.j2"
    metric_field = "news_outlook"


class SimpleFundamentalsAnalyst(SimpleAnalyst):
    role_id = "simple_fundamentals"
    consumes = {"fundamentals_raw"}
    produces = {"fundamental_score"}
    template = "analysts/simple_fundamentals.j2"
    metric_field = "fundamental_score"
