"""价格结构分析角色：基于市场证据输出客观的价格结构判断。"""

from __future__ import annotations

import logging
from typing import Any

from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.roles.langchain_base import LangChainAnalystMixin
from tradingagents.utils.json_parser import extract_json

logger = logging.getLogger(__name__)

_STRUCTURE_BIASES = {"bullish", "neutral", "bearish"}


def _require_text(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Price Structure response is missing non-empty text field: {key}")
    return value.strip()


def _optional_text(data: dict[str, Any], key: str) -> str:
    value = data.get(key, "")
    if value is None:
        return ""
    if not isinstance(value, str):
        return str(value)
    return value.strip()


def _optional_list(data: dict[str, Any], key: str) -> list[Any]:
    value = data.get(key, [])
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"Price Structure field {key!r} must be a list")
    return value


def _optional_dict(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key, {})
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"Price Structure field {key!r} must be an object")
    return value


class Trader(LangChainAnalystMixin, RoleBase):
    """保留历史 role_id ``trader``，但只做价格结构分析。"""

    role_id = "trader"
    consumes = {
        "research_conclusion",
        "market_outlook",
        "market_raw_kline",
        "market_indicators",
        "market_verified_snapshot",
    }
    produces = {"price_structure_analysis"}
    template = "analysts/price_structure_spec.yaml"
    verbose = False

    def prepare_context(self, ctx) -> dict[str, Any]:
        """注入上游分析师输出供 system prompt 使用。"""
        base = LangChainAnalystMixin.prepare_context(self, ctx)
        upstream = {}
        for role_id in ("research_manager", "market_analyst"):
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
            raise ValueError("Price Structure response did not contain a valid JSON object")

        structure_bias = _require_text(data, "structure_bias").casefold()
        if structure_bias not in _STRUCTURE_BIASES:
            raise ValueError(
                "Price Structure structure_bias must be bullish, neutral, or bearish"
            )

        trend_structure = _require_text(data, "trend_structure")
        narrative = _require_text(data, "narrative")
        key_levels = _optional_dict(data, "key_levels")
        if not key_levels:
            raise ValueError("Price Structure response is missing key_levels")

        return RoleOutput(
            role_id=self.role_id,
            stance=structure_bias,
            fields={
                "structure_bias": structure_bias,
                "trend_structure": trend_structure,
                "key_levels": key_levels,
                "volatility": _optional_text(data, "volatility"),
                "volume": _optional_text(data, "volume"),
                "momentum": _optional_text(data, "momentum"),
                "invalidation_conditions": _optional_list(
                    data, "invalidation_conditions"
                ),
                "data_suggestions": _optional_list(data, "data_suggestions"),
            },
            narrative=narrative,
            cited_evidence=_optional_list(data, "cited_evidence"),
        )


Trader = Trader
