"""风险分析角色：内部三方风险辩论后输出客观风险评估，不输出交易执行规则。"""

from __future__ import annotations

import json
import logging
from typing import Any

from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.roles.debate import (
    coerce_text,
    finalize_debate,
    format_turn,
    load_debate_config,
    normalize_key_points,
    prepare_evidence,
    resolve_phase_models,
    run_judge,
    run_phase,
)
from tradingagents.roles.langchain_base import LangChainAnalystMixin
from tradingagents.utils import get_i18n
from tradingagents.utils.json_parser import extract_json

logger = logging.getLogger(__name__)

SIDES = ("aggressive", "conservative", "neutral")

SIDE_LABELS = {
    "aggressive": "Aggressive",
    "conservative": "Conservative",
    "neutral": "Neutral",
}


def _coerce_text(value: Any) -> str:
    """兼容模型把文本字段写成字符串、数组或对象的情况。"""
    return coerce_text(value)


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
        """注入上游分析师输出和辩论占位变量。"""
        base = LangChainAnalystMixin.prepare_context(self, ctx)
        role_args = getattr(ctx, "role_args", None) or {}
        debate_args = role_args.get("debate") or {}
        if not isinstance(debate_args, dict):
            debate_args = {}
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
        base["upstream_analyses"] = json.dumps(
            upstream,
            ensure_ascii=False,
            indent=2,
            default=str,
        )
        base.update(
            {
                "opponent_argument": "",
                "opponent_arguments": "",
                "debate_history": "",
                "debate_round": 0,
                "debate_side": "",
                "max_key_points": debate_args.get("max_key_points", 10),
                "max_evidence_per_claim": debate_args.get(
                    "max_evidence_per_claim", 3
                ),
                "max_citations_per_turn": debate_args.get(
                    "max_citations_per_turn", 24
                ),
            }
        )
        return base

    def analyze(self, ctx) -> RoleOutput:
        """执行 aggressive -> conservative -> neutral -> judge 风险辩论。"""
        renderer = ctx.shared_state.get("prompt_renderer")
        if renderer is None:
            raise RuntimeError(
                "Missing 'prompt_renderer' in AnalystContext.shared_state. "
                "RoleRunner must inject it before calling analyze()."
            )

        base_ctx = self.prepare_context(ctx)
        debate = self._load_debate_config(
            renderer,
            getattr(ctx, "role_args", None),
        )
        evidence = prepare_evidence(
            ctx=ctx,
            role_id=self.role_id,
            consumes=self.consumes,
        )
        llms, configs = resolve_phase_models(
            ctx=ctx,
            debate=debate,
            sides=SIDES,
        )

        turns: list[dict[str, Any]] = []
        transcript_sections: list[str] = []
        latest_by_side: dict[str, str] = {}
        budget_audit: dict[str, Any] = {}
        for side in SIDES:
            turn = run_phase(
                owner=self,
                renderer=renderer,
                template=self.template,
                label="risk_manager",
                base_ctx=base_ctx,
                side=side,
                llm=llms[side],
                debate=debate,
                evidence=evidence,
                opponent_argument=turns[-1]["argument"] if turns else "",
                latest_by_side=latest_by_side,
                debate_history="\n\n".join(transcript_sections),
                parse_side=self._parse_side_output,
                model_config=configs[side],
                audit=budget_audit,
            )
            turns.append(turn)
            latest_by_side[side] = turn["argument"]
            transcript_sections.append(
                format_turn(SIDE_LABELS[side], turn)
            )

        result = run_judge(
            owner=self,
            renderer=renderer,
            template=self.template,
            label="risk_manager",
            base_ctx=base_ctx,
            llm=llms["judge"],
            debate=debate,
            evidence=evidence,
            debate_history="\n\n".join(transcript_sections),
            model_config=configs["judge"],
            audit=budget_audit,
        )
        finalize_debate(
            owner=self,
            result=result,
            evidence=evidence,
            turns=turns,
            debate=debate,
            run_dir=ctx.run_dir,
            run_id=ctx.run_id,
            ticker=ctx.ticker,
            transcript_name="risk_debate.json",
            summary_key="key_evidence_summary",
            audit=budget_audit,
        )
        return result

    def _load_debate_config(
        self,
        renderer,
        role_args: dict[str, Any] | None,
    ) -> dict[str, Any]:
        return load_debate_config(
            renderer=renderer,
            template=self.template,
            label="risk_manager",
            role_args=role_args,
            sides=SIDES,
        )

    @staticmethod
    def _parse_side_output(raw_response: str, side: str) -> dict[str, Any]:
        data = extract_json(raw_response)
        if not isinstance(data, dict):
            raise ValueError(
                f"Risk debate {side} response did not contain a valid JSON object"
            )
        argument = coerce_text(
            data.get("argument")
            or data.get("stance_view")
            or data.get("view")
            or data.get("argument_summary")
        )
        if not argument:
            raise ValueError(
                f"Risk debate {side} response is missing non-empty argument"
            )
        key_points = data.get("key_points", [])
        if key_points is None:
            key_points = []
        if not isinstance(key_points, list):
            raise ValueError(
                f"Risk debate {side} key_points must be a list"
            )
        normalized_points = normalize_key_points(
            key_points,
            label="Risk debate",
        )
        derived_ids = {
            evidence_id
            for point in normalized_points
            for evidence_id in point["evidence_ids"]
        }
        explicit = data.get("cited_evidence", [])
        if explicit is None:
            explicit = []
        if not isinstance(explicit, list) or not all(
            isinstance(item, str) for item in explicit
        ):
            raise ValueError(
                f"Risk debate {side} cited_evidence must be a list of strings"
            )
        cited_evidence = sorted(derived_ids or set(explicit))
        return {
            "round": 1,
            "side": side,
            "argument": argument,
            "key_points": normalized_points,
            "cited_evidence": cited_evidence,
        }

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

        evidence_summary = normalize_key_points(
            _optional_list(data, "key_evidence_summary"),
            label="Risk Manager key_evidence_summary",
        )
        summary_ids = {
            evidence_id
            for item in evidence_summary
            for evidence_id in item["evidence_ids"]
        }
        explicit_ids = {
            str(evidence_id)
            for evidence_id in _optional_list(data, "cited_evidence")
            if isinstance(evidence_id, str)
        }
        if summary_ids:
            ignored = sorted(explicit_ids - summary_ids)
            if ignored:
                logger.warning(
                    get_i18n().t(
                        "run.debate_citation_ignored",
                        role_id=self.role_id,
                        evidence_ids=", ".join(ignored),
                    )
                )
            cited_evidence = sorted(summary_ids)
        else:
            cited_evidence = sorted(explicit_ids)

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
                "key_evidence_summary": evidence_summary,
                "data_suggestions": _optional_list(data, "data_suggestions"),
            },
            narrative=narrative,
            cited_evidence=cited_evidence,
        )


RiskManager = RiskManager
