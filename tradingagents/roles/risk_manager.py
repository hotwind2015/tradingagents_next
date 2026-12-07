"""风险分析角色：从多视角评估风险与情景，不输出交易执行规则。"""

from __future__ import annotations

import json
from typing import Any

from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.roles.langchain_base import LangChainAnalystMixin
from tradingagents.utils.json_parser import extract_json


def _coerce_text(value: Any) -> str:
    """兼容模型把文本字段写成字符串、数组或对象的情况。"""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            text = _coerce_text(item)
            if text:
                parts.append(text)
        return "\n".join(parts).strip()
    if isinstance(value, dict):
        for key in (
            "text",
            "summary",
            "note",
            "conclusion",
            "assessment",
            "view",
            "description",
        ):
            text = _coerce_text(value.get(key))
            if text:
                return text
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (int, float, bool)):
        return str(value)
    return ""


def _find_text(
    data: dict[str, Any],
    key: str,
    aliases: tuple[str, ...] = (),
) -> str:
    for candidate in (key, *aliases):
        text = _coerce_text(data.get(candidate))
        if text:
            return text
    perspectives = data.get("perspectives")
    if isinstance(perspectives, dict):
        for candidate in (key, *aliases):
            text = _coerce_text(perspectives.get(candidate))
            if text:
                return text
    return ""


def _require_text(
    data: dict[str, Any],
    key: str,
    aliases: tuple[str, ...] = (),
) -> str:
    text = _find_text(data, key, aliases)
    if not text:
        raise ValueError(f"Risk Manager response is missing non-empty text field: {key}")
    return text


def _require_list(data: dict[str, Any], key: str) -> list[Any]:
    if key not in data:
        raise ValueError(f"Risk Manager response is missing list field: {key}")
    value = data.get(key)
    if not isinstance(value, list):
        raise ValueError(f"Risk Manager field {key!r} must be a list")
    return value


def _optional_list(data: dict[str, Any], key: str) -> list[Any]:
    value = data.get(key, [])
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"Risk Manager field {key!r} must be a list")
    return value


def _optional_dict(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key, {})
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        return {"note": value.strip()}
    raise ValueError(f"Risk Manager field {key!r} must be an object")


class RiskManager(LangChainAnalystMixin, RoleBase):
    role_id = "risk_manager"
    consumes = {
        "research_conclusion",
        "price_structure_analysis",
        "market_outlook",
        "sentiment_report",
        "news_impact",
        "fundamental_score",
    }
    produces = {"risk_assessment"}
    template = "analysts/risk_manager_spec.yaml"
    verbose = False

    def prepare_context(self, ctx) -> dict[str, Any]:
        """注入上游分析师输出供 system prompt 使用。"""
        base = LangChainAnalystMixin.prepare_context(self, ctx)
        upstream = {}
        for role_id in (
            "research_manager",
            "trader",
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
                "Risk Manager response did not contain a valid JSON object"
            )

        risk_assessment = _require_text(
            data,
            "risk_assessment",
            ("assessment", "risk_view", "summary"),
        )
        aggressive_view = _require_text(
            data,
            "aggressive_view",
            ("aggressive", "aggressive_perspective", "bull_view"),
        )
        conservative_view = _require_text(
            data,
            "conservative_view",
            ("conservative", "conservative_perspective", "bear_view"),
        )
        neutral_view = _require_text(
            data,
            "neutral_view",
            ("neutral", "neutral_perspective", "balanced_view"),
        )
        narrative = _require_text(
            data,
            "narrative",
            ("debate_summary", "summary"),
        )

        return RoleOutput(
            role_id=self.role_id,
            stance="neutral",
            fields={
                "risk_assessment": risk_assessment,
                "aggressive_view": aggressive_view,
                "conservative_view": conservative_view,
                "neutral_view": neutral_view,
                "risk_factors": _require_list(data, "risk_factors"),
                "mitigation_strategies": _optional_list(
                    data, "mitigation_strategies"
                ),
                "correlation_analysis": _optional_dict(
                    data, "correlation_analysis"
                ),
                "stress_test_results": _optional_list(
                    data, "stress_test_results"
                ),
                "aggressive_conservative_table": _optional_list(
                    data, "aggressive_conservative_table"
                ),
                "scenario_analysis": _optional_list(data, "scenario_analysis"),
                "data_suggestions": _optional_list(data, "data_suggestions"),
            },
            narrative=narrative,
            cited_evidence=_optional_list(data, "cited_evidence"),
        )


RiskManager = RiskManager
