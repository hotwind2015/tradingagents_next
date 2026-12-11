"""研究综合角色：内部多空辩论后输出客观研究结论。"""

from __future__ import annotations

import json
import logging
from typing import Any

from tradingagents.evidence.data_refs import normalize_data_refs
from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.roles.debate import (
    coerce_text,
    finalize_debate,
    format_debate_history,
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

SIDES = ("bull", "bear")
REBUTTAL_PHASES = ("bull_rebuttal", "bear_rebuttal")
OPPONENT = {"bull": "bear", "bear": "bull"}


def _coerce_text(value: Any) -> str:
    return coerce_text(value)


def _require_text(data: dict[str, Any], key: str) -> str:
    value = _coerce_text(data.get(key))
    if not value:
        raise ValueError(
            f"Research Manager response is missing non-empty text field: {key}"
        )
    return value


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


def _normalize_key_points(items: list[Any]) -> list[dict[str, Any]]:
    return normalize_key_points(items, label="Research debate")


def _normalize_evidence_summary(items: list[Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, str):
            claim = item.strip()
            evidence_ids: list[str] = []
        elif isinstance(item, dict):
            claim = _coerce_text(
                item.get("claim") or item.get("point") or item.get("summary")
            )
            evidence_ids = item.get("evidence_ids")
            if evidence_ids is None:
                evidence_id = item.get("evidence_id")
                evidence_ids = [evidence_id] if evidence_id else []
            if isinstance(evidence_ids, str):
                evidence_ids = [evidence_ids]
            if not isinstance(evidence_ids, list) or not all(
                isinstance(evidence_id, str) for evidence_id in evidence_ids
            ):
                raise ValueError(
                    "Research Manager key_evidence_summary evidence_ids must be a list"
                )
        else:
            raise ValueError(
                "Research Manager key_evidence_summary must contain objects"
            )
        if claim:
            result.append(
                {
                    "claim": claim,
                    "evidence_ids": list(evidence_ids),
                }
            )
    return result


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
        """注入上游分析师输出和辩论占位变量。"""
        base = LangChainAnalystMixin.prepare_context(self, ctx)
        role_args = getattr(ctx, "role_args", None) or {}
        debate_args = role_args.get("debate") or {}
        if not isinstance(debate_args, dict):
            debate_args = {}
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
        base.update(
            {
                "upstream_analyses": json.dumps(
                    upstream,
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                ),
                "opponent_argument": "",
                "opponent_arguments": "",
                "debate_history": "",
                "debate_round": 0,
                "debate_side": "",
                "turn_kind": "opening",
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
        """执行多轮多空辩论（默认 2 轮）后输出 judge 综合。"""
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
            extra_phases=(
                REBUTTAL_PHASES if debate["max_rounds"] > 1 else ()
            ),
        )

        turns: list[dict[str, Any]] = []
        latest_by_side: dict[str, str] = {}
        budget_audit: dict[str, Any] = {}
        for round_no in range(1, debate["max_rounds"] + 1):
            for side in SIDES:
                phase_key = side if round_no == 1 else f"{side}_rebuttal"
                turn = run_phase(
                    owner=self,
                    renderer=renderer,
                    template=self.template,
                    label="research_manager",
                    base_ctx=base_ctx,
                    side=side,
                    llm=llms[phase_key],
                    debate=debate,
                    evidence=evidence,
                    opponent_argument=latest_by_side.get(
                        OPPONENT[side], ""
                    ),
                    latest_by_side=latest_by_side,
                    debate_history=format_debate_history(
                        turns,
                        debate=debate,
                    ),
                    debate_round=round_no,
                    phase_key=phase_key,
                    turn_kind="opening" if round_no == 1 else "rebuttal",
                    parse_side=self._parse_side_output,
                    model_config=configs[phase_key],
                    audit=budget_audit,
                )
                turns.append(turn)
                latest_by_side[side] = turn["argument"]

        result = run_judge(
            owner=self,
            renderer=renderer,
            template=self.template,
            label="research_manager",
            base_ctx=base_ctx,
            llm=llms["judge"],
            debate=debate,
            evidence=evidence,
            debate_history=format_debate_history(turns, debate=debate),
            debate_round=debate["max_rounds"],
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
            transcript_name="research_debate.json",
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
            label="research_manager",
            role_args=role_args,
            sides=SIDES,
            extra_phases=REBUTTAL_PHASES,
            round_limit=3,
        )

    @staticmethod
    def _parse_side_output(raw_response: str, side: str) -> dict[str, Any]:
        data = extract_json(raw_response)
        if not isinstance(data, dict):
            raise ValueError(
                f"Research debate {side} response did not contain a valid JSON object"
            )
        argument = _coerce_text(data.get("argument"))
        if not argument:
            raise ValueError(
                f"Research debate {side} response is missing non-empty argument"
            )
        key_points = data.get("key_points", [])
        if key_points is None:
            key_points = []
        if not isinstance(key_points, list):
            raise ValueError(
                f"Research debate {side} key_points must be a list"
            )
        normalized_points = _normalize_key_points(key_points)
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
                f"Research debate {side} cited_evidence must be a list of strings"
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
                "Research Manager response did not contain a valid JSON object"
            )

        research_conclusion = _require_text(data, "research_conclusion")
        bull_case = _require_text(data, "bull_case")
        bear_case = _require_text(data, "bear_case")
        narrative = _require_text(data, "narrative")
        evidence_summary = _normalize_evidence_summary(
            _optional_list(data, "key_evidence_summary")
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

        data_refs = normalize_data_refs(data.get("data_refs", []))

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
                "key_evidence_summary": evidence_summary,
                "data_refs": data_refs,
                "data_suggestions": _optional_list(data, "data_suggestions"),
            },
            narrative=narrative,
            cited_evidence=cited_evidence,
        )


ResearchManager = ResearchManager
