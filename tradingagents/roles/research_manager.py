"""研究综合角色：内部多空辩论后输出客观研究结论。"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from langchain_core.messages import HumanMessage
from langchain_core.prompts import ChatPromptTemplate

from tradingagents.evidence.access import resolve_evidence_access
from tradingagents.evidence.data_refs import normalize_data_refs
from tradingagents.evidence.context.tools import (
    create_evidence_tool_context,
    create_evidence_tools,
)
from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.llm.context import budget_kwargs
from tradingagents.roles.langchain_base import (
    LangChainAnalystMixin,
    _escape_langchain_template,
    _message_content_to_text,
)
from tradingagents.utils import get_i18n
from tradingagents.utils.json_parser import extract_json

logger = logging.getLogger(__name__)


def _coerce_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return "\n".join(
            part for item in value for part in [_coerce_text(item)] if part
        ).strip()
    if isinstance(value, dict):
        for key in ("text", "argument", "summary", "note", "description"):
            text = _coerce_text(value.get(key))
            if text:
                return text
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (int, float, bool)):
        return str(value)
    return ""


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
    result: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, str):
            claim = item.strip()
            evidence_ids: list[str] = []
        elif isinstance(item, dict):
            claim = _coerce_text(
                item.get("claim") or item.get("point") or item.get("text")
            )
            evidence_ids = item.get("evidence_ids")
            if evidence_ids is None:
                evidence_ids = item.get("cited_evidence") or []
            if isinstance(evidence_ids, str):
                evidence_ids = [evidence_ids]
            if not isinstance(evidence_ids, list) or not all(
                isinstance(evidence_id, str) for evidence_id in evidence_ids
            ):
                raise ValueError(
                    "Research debate key_points evidence_ids must be a list"
                )
        else:
            raise ValueError("Research debate key_points must be objects")
        if claim:
            result.append(
                {
                    "claim": claim,
                    "evidence_ids": list(evidence_ids),
                }
            )
    return result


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
                "debate_history": "",
                "debate_round": 0,
                "debate_side": "",
            }
        )
        return base

    def analyze(self, ctx) -> RoleOutput:
        """执行 bull opening -> bear opening -> judge synthesis。"""
        renderer = ctx.shared_state.get("prompt_renderer")
        if renderer is None:
            raise RuntimeError(
                "Missing 'prompt_renderer' in AnalystContext.shared_state. "
                "RoleRunner must inject it before calling analyze()."
            )

        base_ctx = self.prepare_context(ctx)
        base_ctx.update(
            {
                "opponent_argument": "",
                "debate_history": "",
                "debate_round": 0,
                "debate_side": "",
            }
        )
        debate = self._load_debate_config(
            renderer,
            getattr(ctx, "role_args", None),
        )
        max_tool_rounds = debate.get("max_tool_rounds_per_turn", 1)
        max_output_repairs = debate.get("max_output_repairs", 1)
        max_citations = debate.get("max_citations_per_turn", 24)
        max_key_points = debate.get("max_key_points", 10)
        max_evidence_per_claim = debate.get("max_evidence_per_claim", 3)
        if (
            isinstance(max_tool_rounds, bool)
            or not isinstance(max_tool_rounds, int)
            or not 0 <= max_tool_rounds <= 3
        ):
            raise ValueError(
                "research_manager.debate.max_tool_rounds_per_turn must be 0-3"
            )
        if (
            isinstance(max_output_repairs, bool)
            or not isinstance(max_output_repairs, int)
            or max_output_repairs not in {0, 1}
        ):
            raise ValueError(
                "research_manager.debate.max_output_repairs must be 0 or 1"
            )

        evidence_items = getattr(getattr(ctx, "evidence", None), "items", [])
        if not isinstance(evidence_items, list):
            evidence_items = []
        scope = resolve_evidence_access(
            role_id=self.role_id,
            role_args=getattr(ctx, "role_args", None),
            recipe=ctx.recipe,
            prior_outputs=getattr(ctx, "prior_outputs", None),
            evidence_items=evidence_items,
        )
        for warning in scope.warnings:
            logger.warning(
                get_i18n().t(
                    "run.evidence_access_ignored",
                    role_id=self.role_id,
                    mode=warning.get("configured_mode"),
                    fallback=warning.get("fallback"),
                )
            )

        allowed_types = getattr(ctx, "consumes", None) or self.consumes

        tool_context = create_evidence_tool_context(
            evidence_view=ctx.evidence,
            run_dir=str(ctx.run_dir),
            allowed_evidence_types=allowed_types,
            allowed_evidence_ids=scope.read_ids,
        )
        tools = (
            create_evidence_tools(
                evidence_view=ctx.evidence,
                run_dir=str(ctx.run_dir),
                allowed_evidence_types=allowed_types,
                include_analysis_outputs=False,
                allowed_evidence_ids=scope.read_ids,
                include_discovery_tools=not scope.is_upstream_mode,
                context=tool_context,
            )
            if tool_context.has_allowed_evidence()
            else []
        )
        evidence_index = tool_context.evidence_index()
        llm_service = ctx.shared_state.get("llm_service")
        fallback_llm = ctx.shared_state.get("langchain_llm")
        if fallback_llm is None:
            raise RuntimeError(
                "Missing 'langchain_llm' in AnalystContext.shared_state. "
                "RoleRunner must inject the tier-specific chat model."
            )
        bull_llm = self._llm_for(
            llm_service,
            debate.get("bull_model_tier", "quick"),
            fallback_llm,
        )
        bear_llm = self._llm_for(
            llm_service,
            debate.get("bear_model_tier", "quick"),
            fallback_llm,
        )
        judge_llm = self._llm_for(
            llm_service,
            debate.get("judge_model_tier", "deep"),
            fallback_llm,
        )

        def tier_config(tier: str) -> dict[str, Any]:
            if llm_service is not None:
                try:
                    return llm_service.resolve(tier).to_runtime_dict()
                except Exception:
                    pass
            return getattr(ctx, "model_config", None) or {}

        bull_config = tier_config(debate.get("bull_model_tier", "quick"))
        bear_config = tier_config(debate.get("bear_model_tier", "quick"))
        judge_config = tier_config(debate.get("judge_model_tier", "deep"))

        turns: list[dict[str, Any]] = []
        transcript_sections: list[str] = []
        budget_audit: dict[str, Any] = {}

        bull = self._run_side(
            renderer=renderer,
            base_ctx=base_ctx,
            side="bull",
            llm=bull_llm,
            tools=tools,
            tool_context=tool_context,
            scope=scope,
            evidence_index=evidence_index,
            max_tool_rounds=max_tool_rounds,
            max_output_repairs=max_output_repairs,
            max_citations=max_citations,
            max_key_points=max_key_points,
            max_evidence_per_claim=max_evidence_per_claim,
            opponent_argument="",
            debate_history="",
            model_config=bull_config,
            audit=budget_audit,
        )
        turns.append(bull)
        transcript_sections.append(
            f"### Bull opening\n{bull['argument']}\n"
            f"Key points:\n{self._format_key_points(bull['key_points'])}\n"
            f"Cited evidence: {', '.join(bull['cited_evidence']) or 'none'}"
        )

        bear = self._run_side(
            renderer=renderer,
            base_ctx=base_ctx,
            side="bear",
            llm=bear_llm,
            tools=tools,
            tool_context=tool_context,
            scope=scope,
            evidence_index=evidence_index,
            max_tool_rounds=max_tool_rounds,
            max_output_repairs=max_output_repairs,
            max_citations=max_citations,
            max_key_points=max_key_points,
            max_evidence_per_claim=max_evidence_per_claim,
            opponent_argument=bull["argument"],
            debate_history="\n\n".join(transcript_sections),
            model_config=bear_config,
            audit=budget_audit,
        )
        turns.append(bear)
        transcript_sections.append(
            f"### Bear opening\n{bear['argument']}\n"
            f"Key points:\n{self._format_key_points(bear['key_points'])}\n"
            f"Cited evidence: {', '.join(bear['cited_evidence']) or 'none'}"
        )
        transcript = "\n\n".join(transcript_sections)

        judge_prompts = self._phase_prompts(
            renderer,
            base_ctx,
            "judge",
            {
                "debate_side": "judge",
                "opponent_argument": "",
                "debate_history": transcript,
                "debate_round": 1,
            },
        )
        judge_tools = tools
        judge_rounds = debate.get("judge", {}).get("max_tool_rounds", 2)
        if (
            isinstance(judge_rounds, bool)
            or not isinstance(judge_rounds, int)
            or not 0 <= judge_rounds <= 3
        ):
            raise ValueError(
                "research_manager.debate.judge.max_tool_rounds must be 0-3"
            )
        judge_messages = self._build_messages(
            judge_prompts,
            evidence_index,
            scope,
        )
        judge_budget = budget_kwargs(judge_config)
        judge_response = self._invoke_with_tools(
            llm=judge_llm,
            tools=judge_tools if judge_rounds > 0 else [],
            messages=judge_messages,
            max_tool_rounds=judge_rounds,
            forced_final_prompt=judge_prompts["forced_final"],
            verbose=self.verbose,
            role_id=self.role_id,
            audit=budget_audit,
            **judge_budget,
        )
        try:
            result = self.parse_output(judge_response)
        except ValueError as validation_error:
            if max_output_repairs == 0:
                raise
            repaired = self._repair_output(
                llm=judge_llm,
                repair_prompt=judge_prompts["output_repair"],
                response_text=judge_response,
                validation_error=str(validation_error),
                verbose=self.verbose,
                role_id=self.role_id,
                max_context_tokens=judge_budget["max_context_tokens"],
                max_response_tokens=judge_budget["max_response_tokens"],
                max_tool_output_tokens=judge_budget["max_tool_output_tokens"],
            )
            result = self.parse_output(repaired)

        summary = result.fields.get("key_evidence_summary", [])
        if len(summary) > max_key_points:
            logger.warning(
                get_i18n().t(
                    "run.debate_key_points_limit",
                    role_id=self.role_id,
                    count=len(summary),
                    limit=max_key_points,
                )
            )
            result.fields["key_points_limit_exceeded"] = True
        oversized_claims = [
            item for item in summary
            if len(item.get("evidence_ids", [])) > max_evidence_per_claim
        ]
        if oversized_claims:
            logger.warning(
                get_i18n().t(
                    "run.debate_evidence_per_claim_limit",
                    role_id=self.role_id,
                    count=max(
                        len(item.get("evidence_ids", []))
                        for item in oversized_claims
                    ),
                    limit=max_evidence_per_claim,
                )
            )
            result.fields["evidence_per_claim_limit_exceeded"] = True
        if len(result.cited_evidence) > max_citations:
            logger.warning(
                get_i18n().t(
                    "run.debate_citation_limit",
                    role_id=self.role_id,
                    count=len(result.cited_evidence),
                    limit=max_citations,
                )
            )
            result.fields["citation_limit_exceeded"] = True
        coverage = tool_context.evidence_coverage()
        self._filter_out_of_scope_citations(result, scope)
        self._normalize_data_suggestions(result)
        self._record_evidence_usage(result, scope, coverage)
        self._attach_evidence_coverage(
            result,
            coverage,
            warn_missing=not scope.is_upstream_mode,
        )
        transcript_path = self._write_transcript(
            ctx,
            turns,
            debate,
            result.cited_evidence,
        )
        result.fields["debate_rounds"] = 1
        result.fields["debate_transcript_path"] = str(transcript_path)
        if budget_audit:
            result.fields["context_budget"] = budget_audit
        return result

    def _load_debate_config(
        self,
        renderer,
        role_args: dict[str, Any] | None,
    ) -> dict[str, Any]:
        config = yaml.safe_load(self._template_source(renderer))
        if not isinstance(config, dict) or not isinstance(
            config.get("debate"), dict
        ):
            raise ValueError(
                "research_manager prompt must define a debate mapping"
            )
        debate = dict(config["debate"])
        overrides = (role_args or {}).get("debate") or {}
        if not isinstance(overrides, dict):
            raise ValueError("research_manager.args.debate must be a mapping")
        for key in (
            "max_rounds",
            "max_tool_rounds_per_turn",
            "max_output_repairs",
            "max_citations_per_turn",
            "max_key_points",
            "max_evidence_per_claim",
            "bull_model_tier",
            "bear_model_tier",
            "judge_model_tier",
        ):
            if key in overrides:
                debate[key] = overrides[key]
        max_rounds = debate.get("max_rounds", 1)
        if isinstance(max_rounds, bool) or max_rounds != 1:
            raise ValueError(
                "research_manager.debate.max_rounds > 1 is not implemented yet"
            )
        max_citations = debate.get("max_citations_per_turn", 24)
        if (
            isinstance(max_citations, bool)
            or not isinstance(max_citations, int)
            or not 1 <= max_citations <= 50
        ):
            raise ValueError(
                "research_manager.debate.max_citations_per_turn must be 1-50"
            )
        max_key_points = debate.get("max_key_points", 10)
        if (
            isinstance(max_key_points, bool)
            or not isinstance(max_key_points, int)
            or not 1 <= max_key_points <= 20
        ):
            raise ValueError(
                "research_manager.debate.max_key_points must be 1-20"
            )
        max_evidence_per_claim = debate.get("max_evidence_per_claim", 3)
        if (
            isinstance(max_evidence_per_claim, bool)
            or not isinstance(max_evidence_per_claim, int)
            or not 1 <= max_evidence_per_claim <= 10
        ):
            raise ValueError(
                "research_manager.debate.max_evidence_per_claim must be 1-10"
            )
        debate["max_citations_per_turn"] = max_citations
        debate["max_key_points"] = max_key_points
        debate["max_evidence_per_claim"] = max_evidence_per_claim
        for key in ("bull_model_tier", "bear_model_tier", "judge_model_tier"):
            tier = debate.get(key, "quick" if key != "judge_model_tier" else "deep")
            if tier not in {"quick", "deep"}:
                raise ValueError(
                    f"research_manager.debate.{key} must be 'quick' or 'deep'"
                )
        for side in ("bull", "bear", "judge"):
            if not isinstance(debate.get(side), dict):
                raise ValueError(
                    f"research_manager.debate.{side} must be a mapping"
                )
        return debate

    @staticmethod
    def _template_source(renderer) -> str:
        source, _, _ = renderer.env.loader.get_source(
            renderer.env,
            ResearchManager.template,
        )
        return source

    def _phase_prompts(
        self,
        renderer,
        base_ctx: dict[str, Any],
        side: str,
        extra: dict[str, Any],
    ) -> dict[str, str]:
        config = yaml.safe_load(self._template_source(renderer))
        section = config["debate"][side]
        prompts = section.get("prompts")
        if not isinstance(prompts, dict):
            raise ValueError(
                f"research_manager.debate.{side}.prompts must be a mapping"
            )
        phase_ctx = {**base_ctx, **extra}
        rendered: dict[str, str] = {}
        for key in ("system", "user", "forced_final", "output_repair"):
            value = prompts.get(key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(
                    f"research_manager.debate.{side}.prompts.{key} must be non-empty"
                )
            rendered[key] = renderer.render_string(value, phase_ctx)
        return rendered

    def _build_messages(
        self,
        prompts: dict[str, str],
        evidence_index: str,
        scope,
    ) -> list[Any]:
        prompt = ChatPromptTemplate.from_messages(
            [
                ("system", _escape_langchain_template(prompts["system"])),
                ("human", _escape_langchain_template(prompts["user"])),
            ]
        )
        messages = prompt.format_messages()
        if not evidence_index:
            return messages
        if scope.is_upstream_mode:
            instruction = (
                "Upstream evidence usage: your primary input is the upstream "
                "analyses and the debate arguments. You may read only the "
                "evidence IDs listed above, and only to verify material claims "
                "or challenge an opponent argument. Do not discover new "
                "evidence, do not recompute upstream analysis, and disclose "
                "conflicts. Cite the original evidence IDs."
            )
        else:
            instruction = (
                "Read every evidence type listed above at least once before "
                "finalizing. Do not invent evidence IDs."
            )
        return [
            *messages[:-1],
            HumanMessage(
                content=(
                    _message_content_to_text(messages[-1].content)
                    + "\n\n"
                    + evidence_index
                    + "\n\n"
                    + instruction
                )
            ),
        ]

    def _run_side(
        self,
        *,
        renderer,
        base_ctx: dict[str, Any],
        side: str,
        llm,
        tools: list[Any],
        tool_context,
        scope,
        evidence_index: str,
        max_tool_rounds: int,
        max_output_repairs: int,
        max_citations: int,
        max_key_points: int,
        max_evidence_per_claim: int,
        opponent_argument: str,
        debate_history: str,
        model_config: dict[str, Any] | None = None,
        audit: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        budget = budget_kwargs(model_config)
        prompts = self._phase_prompts(
            renderer,
            base_ctx,
            side,
            {
                "debate_side": side,
                "opponent_argument": opponent_argument,
                "debate_history": debate_history,
                "debate_round": 1,
            },
        )
        before = set(tool_context.evidence_coverage().get("read_ids", []))
        raw = self._invoke_with_tools(
            llm=llm,
            tools=tools if max_tool_rounds > 0 else [],
            messages=self._build_messages(prompts, evidence_index, scope),
            max_tool_rounds=max_tool_rounds,
            forced_final_prompt=prompts["forced_final"],
            verbose=self.verbose,
            role_id=f"{self.role_id}_{side}",
            audit=audit,
            **budget,
        )
        try:
            parsed = self._parse_side_output(raw, side)
        except ValueError as validation_error:
            if max_output_repairs == 0:
                raise
            repaired = self._repair_output(
                llm=llm,
                repair_prompt=prompts["output_repair"],
                response_text=raw,
                validation_error=str(validation_error),
                verbose=self.verbose,
                role_id=f"{self.role_id}_{side}",
                max_context_tokens=budget["max_context_tokens"],
                max_response_tokens=budget["max_response_tokens"],
                max_tool_output_tokens=budget["max_tool_output_tokens"],
            )
            parsed = self._parse_side_output(repaired, side)

        allowed = set(scope.citation_ids)
        invalid = [
            evidence_id
            for evidence_id in parsed["cited_evidence"]
            if evidence_id not in allowed
        ]
        if invalid:
            logger.warning(
                get_i18n().t(
                    "run.evidence_citation_out_of_scope",
                    role_id=f"{self.role_id}_{side}",
                    evidence_ids=", ".join(invalid),
                )
            )
            parsed["cited_evidence"] = [
                evidence_id
                for evidence_id in parsed["cited_evidence"]
                if evidence_id in allowed
            ]
        if len(parsed["key_points"]) > max_key_points:
            logger.warning(
                get_i18n().t(
                    "run.debate_key_points_limit",
                    role_id=f"{self.role_id}_{side}",
                    count=len(parsed["key_points"]),
                    limit=max_key_points,
                )
            )
            parsed["key_points_limit_exceeded"] = True
        oversized_claims = [
            point for point in parsed["key_points"]
            if len(point["evidence_ids"]) > max_evidence_per_claim
        ]
        if oversized_claims:
            logger.warning(
                get_i18n().t(
                    "run.debate_evidence_per_claim_limit",
                    role_id=f"{self.role_id}_{side}",
                    count=max(
                        len(point["evidence_ids"]) for point in oversized_claims
                    ),
                    limit=max_evidence_per_claim,
                )
            )
            parsed["evidence_per_claim_limit_exceeded"] = True
        if len(parsed["cited_evidence"]) > max_citations:
            logger.warning(
                get_i18n().t(
                    "run.debate_citation_limit",
                    role_id=f"{self.role_id}_{side}",
                    count=len(parsed["cited_evidence"]),
                    limit=max_citations,
                )
            )
            parsed["citation_limit_exceeded"] = True
        after = set(tool_context.evidence_coverage().get("read_ids", []))
        parsed["evidence_usage"] = {
            "mode": scope.mode,
            "readable_evidence": list(scope.read_ids),
            "verified_evidence": sorted(after - before),
        }
        return parsed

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

    @staticmethod
    def _format_key_points(key_points: list[dict[str, Any]]) -> str:
        if not key_points:
            return "- none"
        return "\n".join(
            f"- {point['claim']} ["
            f"{', '.join(point['evidence_ids']) or 'none'}]"
            for point in key_points
        )

    @staticmethod
    def _llm_for(llm_service, tier: str, fallback):
        if llm_service is not None:
            try:
                return llm_service.chat_model(tier)
            except Exception:
                pass
        return fallback

    @staticmethod
    def _write_transcript(
        ctx,
        turns: list[dict[str, Any]],
        debate: dict[str, Any],
        judge_cited_evidence: list[str],
    ) -> Path:
        path = Path(ctx.run_dir) / "outputs" / "research_debate.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "run_id": ctx.run_id,
                    "ticker": ctx.ticker,
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                    "max_rounds": debate.get("max_rounds", 1),
                    "turns": turns,
                    "judge_cited_evidence": list(judge_cited_evidence),
                },
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )
        return path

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
