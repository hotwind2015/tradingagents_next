"""A deliberately small role: .j2 prompt + one plain LLM message."""

from __future__ import annotations

from typing import Any

from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.utils.json_parser import extract_json


class SimpleNewsRole(RoleBase):
    role_id = "simple_news"
    plugin_type = "role"
    consumes = {"news_raw"}
    produces = {"news_outlook"}
    template = "analysts/simple_news.j2"

    def prepare_context(self, ctx: Any) -> dict[str, Any]:
        return {
            "ticker": ctx.ticker,
            "output_language": ctx.lang,
            "evidence": ctx.evidence.to_prompt_items(self.consumes, include_raw=False),
        }

    def parse_output(self, raw_response: str) -> RoleOutput:
        data = extract_json(raw_response)
        if not isinstance(data, dict):
            raise ValueError("simple_news response must be a JSON object")
        narrative = str(data.get("narrative") or "").strip()
        if not narrative:
            raise ValueError("simple_news response is missing narrative")
        return RoleOutput(
            role_id=self.role_id,
            fields={
                "news_outlook": str(data.get("news_outlook") or "neutral"),
                "data_suggestions": data.get("data_suggestions") or [],
            },
            narrative=narrative,
            cited_evidence=[
                str(item) for item in (data.get("cited_evidence") or []) if item
            ],
        )
