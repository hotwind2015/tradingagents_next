"""辩论式分析方法：配置校验、阶段执行、judge 综合与 transcript 落盘。

辩论是分析环节的一种标准方法：多个立场独立生成观点，最后由 judge 综合。
本模块收敛了 Research Manager 与 Risk Manager 共用的执行细节，新增辩论式角色
应复用它，而不是复制实现。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import yaml
from langchain_core.messages import HumanMessage
from langchain_core.prompts import ChatPromptTemplate

from tradingagents.evidence.access import resolve_evidence_access
from tradingagents.evidence.context.tools import (
    create_evidence_tool_context,
    create_evidence_tools,
)
from tradingagents.llm.context import budget_kwargs
from tradingagents.roles.langchain_base import (
    _escape_langchain_template,
    _message_content_to_text,
)
from tradingagents.utils import get_i18n

logger = logging.getLogger(__name__)

PROMPT_KEYS = ("system", "user", "forced_final", "output_repair")
CONFIG_OVERRIDE_KEYS = (
    "max_rounds",
    "max_tool_rounds_per_turn",
    "max_output_repairs",
    "max_citations_per_turn",
    "max_key_points",
    "max_evidence_per_claim",
    "history_mode",
    "max_history_chars",
    "history_earlier_turn_chars",
)
HISTORY_MODES = {"last_round", "full"}


@dataclass
class DebateEvidence:
    """辩论期间共享的证据范围、工具和证据索引。"""

    scope: Any
    tools: list[Any]
    tool_context: Any
    evidence_index: str


def _template_source(renderer, template: str) -> str:
    source, _, _ = renderer.env.loader.get_source(renderer.env, template)
    return source


def load_debate_config(
    *,
    renderer,
    template: str,
    label: str,
    role_args: dict[str, Any] | None,
    sides: tuple[str, ...],
    extra_phases: tuple[str, ...] = (),
    round_limit: int = 1,
) -> dict[str, Any]:
    """读取模板中的 debate 配置，应用角色参数覆盖并做边界校验。"""
    config = yaml.safe_load(_template_source(renderer, template))
    if not isinstance(config, dict) or not isinstance(
        config.get("debate"), dict
    ):
        raise ValueError(f"{label} prompt must define a debate mapping")
    debate = dict(config["debate"])
    overrides = (role_args or {}).get("debate") or {}
    if not isinstance(overrides, dict):
        raise ValueError(f"{label}.args.debate must be a mapping")

    phases = (*sides, *extra_phases, "judge")
    tier_keys = tuple(f"{phase}_model_tier" for phase in phases)
    for key in CONFIG_OVERRIDE_KEYS:
        if key in overrides:
            debate[key] = overrides[key]

    max_rounds = debate.get("max_rounds", 1)
    if isinstance(max_rounds, bool) or not isinstance(max_rounds, int):
        raise ValueError(f"{label}.debate.max_rounds must be an integer")
    if max_rounds < 1:
        raise ValueError(f"{label}.debate.max_rounds must be at least 1")
    if max_rounds > round_limit:
        raise ValueError(
            f"{label}.debate.max_rounds > {round_limit} is not implemented yet"
        )

    # 单轮配置只校验实际使用的阶段，兼容没有 rebuttal 段的旧模板。
    phases = (*sides, *(extra_phases if max_rounds > 1 else ()), "judge")
    tier_keys = tuple(f"{phase}_model_tier" for phase in phases)
    for key in tier_keys:
        if key in overrides:
            debate[key] = overrides[key]

    max_tool_rounds = debate.get("max_tool_rounds_per_turn", 1)
    if (
        isinstance(max_tool_rounds, bool)
        or not isinstance(max_tool_rounds, int)
        or not 0 <= max_tool_rounds <= 3
    ):
        raise ValueError(
            f"{label}.debate.max_tool_rounds_per_turn must be 0-3"
        )
    max_output_repairs = debate.get("max_output_repairs", 1)
    if (
        isinstance(max_output_repairs, bool)
        or not isinstance(max_output_repairs, int)
        or max_output_repairs not in {0, 1}
    ):
        raise ValueError(f"{label}.debate.max_output_repairs must be 0 or 1")
    max_citations = debate.get("max_citations_per_turn", 24)
    if (
        isinstance(max_citations, bool)
        or not isinstance(max_citations, int)
        or not 1 <= max_citations <= 50
    ):
        raise ValueError(
            f"{label}.debate.max_citations_per_turn must be 1-50"
        )
    max_key_points = debate.get("max_key_points", 10)
    if (
        isinstance(max_key_points, bool)
        or not isinstance(max_key_points, int)
        or not 1 <= max_key_points <= 20
    ):
        raise ValueError(f"{label}.debate.max_key_points must be 1-20")
    max_evidence_per_claim = debate.get("max_evidence_per_claim", 3)
    if (
        isinstance(max_evidence_per_claim, bool)
        or not isinstance(max_evidence_per_claim, int)
        or not 1 <= max_evidence_per_claim <= 10
    ):
        raise ValueError(
            f"{label}.debate.max_evidence_per_claim must be 1-10"
        )

    history_mode = str(debate.get("history_mode", "last_round")).strip()
    if history_mode not in HISTORY_MODES:
        raise ValueError(
            f"{label}.debate.history_mode must be one of "
            f"{sorted(HISTORY_MODES)}"
        )
    max_history_chars = debate.get("max_history_chars", 8000)
    if (
        isinstance(max_history_chars, bool)
        or not isinstance(max_history_chars, int)
        or not 500 <= max_history_chars <= 50000
    ):
        raise ValueError(
            f"{label}.debate.max_history_chars must be 500-50000"
        )
    history_earlier_turn_chars = debate.get("history_earlier_turn_chars", 1200)
    if (
        isinstance(history_earlier_turn_chars, bool)
        or not isinstance(history_earlier_turn_chars, int)
        or not 100 <= history_earlier_turn_chars <= 10000
    ):
        raise ValueError(
            f"{label}.debate.history_earlier_turn_chars must be 100-10000"
        )

    for phase in phases:
        section = debate.get(phase)
        if not isinstance(section, dict):
            raise ValueError(f"{label}.debate.{phase} must be a mapping")
        prompts = section.get("prompts")
        if not isinstance(prompts, dict):
            raise ValueError(
                f"{label}.debate.{phase}.prompts must be a mapping"
            )
        for key in PROMPT_KEYS:
            value = prompts.get(key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(
                    f"{label}.debate.{phase}.prompts.{key} must be non-empty"
                )
        tier = debate.get(f"{phase}_model_tier", "deep" if phase == "judge" else "quick")
        if tier not in {"quick", "deep"}:
            raise ValueError(
                f"{label}.debate.{phase}_model_tier must be 'quick' or 'deep'"
            )

    debate["max_rounds"] = max_rounds
    debate["max_tool_rounds_per_turn"] = max_tool_rounds
    debate["max_output_repairs"] = max_output_repairs
    debate["max_citations_per_turn"] = max_citations
    debate["max_key_points"] = max_key_points
    debate["max_evidence_per_claim"] = max_evidence_per_claim
    debate["history_mode"] = history_mode
    debate["max_history_chars"] = max_history_chars
    debate["history_earlier_turn_chars"] = history_earlier_turn_chars
    return debate


def prepare_evidence(
    *,
    ctx,
    role_id: str,
    consumes,
) -> DebateEvidence:
    """按角色证据访问策略构建只读工具和证据索引。"""
    evidence_items = getattr(getattr(ctx, "evidence", None), "items", [])
    if not isinstance(evidence_items, list):
        evidence_items = []
    scope = resolve_evidence_access(
        role_id=role_id,
        role_args=getattr(ctx, "role_args", None),
        recipe=ctx.recipe,
        prior_outputs=getattr(ctx, "prior_outputs", None),
        evidence_items=evidence_items,
    )
    for warning in scope.warnings:
        logger.warning(
            get_i18n().t(
                "run.evidence_access_ignored",
                role_id=role_id,
                mode=warning.get("configured_mode"),
                fallback=warning.get("fallback"),
            )
        )

    allowed_types = getattr(ctx, "consumes", None) or consumes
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
    return DebateEvidence(
        scope=scope,
        tools=tools,
        tool_context=tool_context,
        evidence_index=tool_context.evidence_index(),
    )


def _llm_for(llm_service, tier: str, fallback):
    if llm_service is not None:
        try:
            return llm_service.chat_model(tier)
        except Exception:
            pass
    return fallback


def _tier_config(llm_service, tier: str, ctx) -> dict[str, Any]:
    if llm_service is not None:
        try:
            return llm_service.resolve(tier).to_runtime_dict()
        except Exception:
            pass
    return getattr(ctx, "model_config", None) or {}


def resolve_phase_models(
    *,
    ctx,
    debate: dict[str, Any],
    sides: tuple[str, ...],
    extra_phases: tuple[str, ...] = (),
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """按各阶段模型档位解析 ChatModel 和运行时配置。"""
    llm_service = ctx.shared_state.get("llm_service")
    fallback_llm = ctx.shared_state.get("langchain_llm")
    if fallback_llm is None:
        raise RuntimeError(
            "Missing 'langchain_llm' in AnalystContext.shared_state. "
            "RoleRunner must inject the tier-specific chat model."
        )
    llms: dict[str, Any] = {}
    configs: dict[str, dict[str, Any]] = {}
    for phase in (*sides, *extra_phases, "judge"):
        tier = debate[f"{phase}_model_tier"]
        llms[phase] = _llm_for(llm_service, tier, fallback_llm)
        configs[phase] = _tier_config(llm_service, tier, ctx)
    return llms, configs


def render_phase_prompts(
    *,
    renderer,
    template: str,
    label: str,
    base_ctx: dict[str, Any],
    side: str,
    extra: dict[str, Any],
    prompt_key: str | None = None,
) -> dict[str, str]:
    """渲染某个辩论阶段的 system/user/forced_final/output_repair。"""
    config = yaml.safe_load(_template_source(renderer, template))
    section_key = prompt_key or side
    section = config.get("debate", {}).get(section_key)
    if not isinstance(section, dict):
        raise ValueError(f"{label}.debate.{section_key} must be a mapping")
    prompts = section["prompts"]
    phase_ctx = {**base_ctx, **extra}
    rendered: dict[str, str] = {}
    for key in PROMPT_KEYS:
        rendered[key] = renderer.render_string(prompts[key], phase_ctx)
    return rendered


def build_phase_messages(
    *,
    prompts: dict[str, str],
    evidence_index: str,
    scope,
) -> list[Any]:
    """构造阶段消息，并在末尾追加证据索引和访问边界提示。"""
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


def format_opponent_arguments(
    latest_by_side: dict[str, str] | None,
    *,
    exclude: str,
) -> str:
    """把其他发言方最近一次论点格式化为提示词段落。"""
    if not latest_by_side:
        return ""
    return "\n\n".join(
        f"{side.title()}: {text}"
        for side, text in latest_by_side.items()
        if side != exclude and str(text).strip()
    )


def run_phase(
    *,
    owner,
    renderer,
    template: str,
    label: str,
    base_ctx: dict[str, Any],
    side: str,
    llm,
    debate: dict[str, Any],
    evidence: DebateEvidence,
    opponent_argument: str = "",
    latest_by_side: dict[str, str] | None = None,
    debate_history: str = "",
    debate_round: int = 1,
    phase_key: str | None = None,
    turn_kind: str = "opening",
    parse_side: Callable[[str, str], dict[str, Any]],
    model_config: dict[str, Any] | None = None,
    audit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """执行一个辩论阶段：有界工具调用、格式修复、引用与上限校验。"""
    budget = budget_kwargs(model_config)
    phase_name = phase_key or side
    prompts = render_phase_prompts(
        renderer=renderer,
        template=template,
        label=label,
        base_ctx=base_ctx,
        side=side,
        prompt_key=phase_name,
        extra={
            "debate_side": side,
            "turn_kind": turn_kind,
            "opponent_argument": opponent_argument,
            "opponent_arguments": format_opponent_arguments(
                latest_by_side,
                exclude=side,
            ),
            "debate_history": debate_history,
            "debate_round": debate_round,
            "max_key_points": debate["max_key_points"],
            "max_evidence_per_claim": debate["max_evidence_per_claim"],
            "max_citations_per_turn": debate["max_citations_per_turn"],
        },
    )
    before = set(evidence.tool_context.evidence_coverage().get("read_ids", []))
    raw = owner._invoke_with_tools(
        llm=llm,
        tools=evidence.tools if debate["max_tool_rounds_per_turn"] > 0 else [],
        messages=build_phase_messages(
            prompts=prompts,
            evidence_index=evidence.evidence_index,
            scope=evidence.scope,
        ),
        max_tool_rounds=debate["max_tool_rounds_per_turn"],
        forced_final_prompt=prompts["forced_final"],
        verbose=owner.verbose,
        role_id=f"{owner.role_id}_{phase_name}",
        audit=audit,
        **budget,
    )
    try:
        parsed = parse_side(raw, side)
    except ValueError as validation_error:
        if debate["max_output_repairs"] == 0:
            raise
        repaired = owner._repair_output(
            llm=llm,
            repair_prompt=prompts["output_repair"],
            response_text=raw,
            validation_error=str(validation_error),
            verbose=owner.verbose,
            role_id=f"{owner.role_id}_{phase_name}",
            max_context_tokens=budget["max_context_tokens"],
            max_response_tokens=budget["max_response_tokens"],
            max_tool_output_tokens=budget["max_tool_output_tokens"],
        )
        parsed = parse_side(repaired, side)

    parsed["round"] = debate_round
    parsed["phase"] = "opening" if turn_kind == "opening" else phase_name

    allowed = set(evidence.scope.citation_ids)
    dropped: list[str] = []

    def _keep(evidence_id: str) -> bool:
        if evidence_id in allowed:
            return True
        dropped.append(evidence_id)
        return False

    parsed["cited_evidence"] = [
        evidence_id for evidence_id in parsed["cited_evidence"] if _keep(evidence_id)
    ]
    for point in parsed.get("key_points", []):
        point["evidence_ids"] = [
            evidence_id
            for evidence_id in point.get("evidence_ids", [])
            if _keep(evidence_id)
        ]
    if dropped:
        logger.warning(
            get_i18n().t(
                "run.evidence_citation_out_of_scope",
                role_id=f"{owner.role_id}_{side}",
                evidence_ids=", ".join(sorted(set(dropped))),
            )
        )
    check_phase_limits(
        {
            "key_points": parsed.get("key_points", []),
            "cited_evidence": parsed.get("cited_evidence", []),
        },
        role_id=f"{owner.role_id}_{side}",
        debate=debate,
        target=parsed,
    )
    after = set(evidence.tool_context.evidence_coverage().get("read_ids", []))
    parsed["evidence_usage"] = {
        "mode": evidence.scope.mode,
        "readable_evidence": list(evidence.scope.read_ids),
        "verified_evidence": sorted(after - before),
    }
    return parsed


def check_phase_limits(
    payload: dict[str, Any],
    *,
    role_id: str,
    debate: dict[str, Any],
    target: dict[str, Any],
) -> None:
    """检查 key_points、每条论点引用数和总引用数，超限告警但不裁剪。"""
    key_points = payload.get("key_points") or []
    cited_evidence = payload.get("cited_evidence") or []
    if len(key_points) > debate["max_key_points"]:
        logger.warning(
            get_i18n().t(
                "run.debate_key_points_limit",
                role_id=role_id,
                count=len(key_points),
                limit=debate["max_key_points"],
            )
        )
        target["key_points_limit_exceeded"] = True
    oversized_claims = [
        point
        for point in key_points
        if len(point.get("evidence_ids", [])) > debate["max_evidence_per_claim"]
    ]
    if oversized_claims:
        logger.warning(
            get_i18n().t(
                "run.debate_evidence_per_claim_limit",
                role_id=role_id,
                count=max(
                    len(point.get("evidence_ids", []))
                    for point in oversized_claims
                ),
                limit=debate["max_evidence_per_claim"],
            )
        )
        target["evidence_per_claim_limit_exceeded"] = True
    if len(cited_evidence) > debate["max_citations_per_turn"]:
        logger.warning(
            get_i18n().t(
                "run.debate_citation_limit",
                role_id=role_id,
                count=len(cited_evidence),
                limit=debate["max_citations_per_turn"],
            )
        )
        target["citation_limit_exceeded"] = True


def run_judge(
    *,
    owner,
    renderer,
    template: str,
    label: str,
    base_ctx: dict[str, Any],
    llm,
    debate: dict[str, Any],
    evidence: DebateEvidence,
    debate_history: str,
    debate_round: int = 1,
    model_config: dict[str, Any] | None = None,
    audit: dict[str, Any] | None = None,
):
    """执行 judge 阶段，并用角色自己的 parse_output 产出最终 RoleOutput。"""
    prompts = render_phase_prompts(
        renderer=renderer,
        template=template,
        label=label,
        base_ctx=base_ctx,
        side="judge",
        extra={
            "debate_side": "judge",
            "opponent_argument": "",
            "debate_history": debate_history,
            "debate_round": debate_round,
            "max_key_points": debate["max_key_points"],
            "max_evidence_per_claim": debate["max_evidence_per_claim"],
            "max_citations_per_turn": debate["max_citations_per_turn"],
        },
    )
    judge_rounds = debate["judge"].get("max_tool_rounds", 2)
    if (
        isinstance(judge_rounds, bool)
        or not isinstance(judge_rounds, int)
        or not 0 <= judge_rounds <= 3
    ):
        raise ValueError(f"{label}.debate.judge.max_tool_rounds must be 0-3")
    budget = budget_kwargs(model_config)
    raw = owner._invoke_with_tools(
        llm=llm,
        tools=evidence.tools if judge_rounds > 0 else [],
        messages=build_phase_messages(
            prompts=prompts,
            evidence_index=evidence.evidence_index,
            scope=evidence.scope,
        ),
        max_tool_rounds=judge_rounds,
        forced_final_prompt=prompts["forced_final"],
        verbose=owner.verbose,
        role_id=owner.role_id,
        audit=audit,
        **budget,
    )
    try:
        return owner.parse_output(raw)
    except ValueError as validation_error:
        if debate["max_output_repairs"] == 0:
            raise
        repaired = owner._repair_output(
            llm=llm,
            repair_prompt=prompts["output_repair"],
            response_text=raw,
            validation_error=str(validation_error),
            verbose=owner.verbose,
            role_id=owner.role_id,
            max_context_tokens=budget["max_context_tokens"],
            max_response_tokens=budget["max_response_tokens"],
            max_tool_output_tokens=budget["max_tool_output_tokens"],
        )
        return owner.parse_output(repaired)


def coerce_text(value: Any) -> str:
    """把模型可能写成的字符串/数组/对象统一成文本。"""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return "\n".join(
            part for item in value for part in [coerce_text(item)] if part
        ).strip()
    if isinstance(value, dict):
        for key in (
            "text",
            "argument",
            "summary",
            "note",
            "conclusion",
            "assessment",
            "view",
            "description",
        ):
            text = coerce_text(value.get(key))
            if text:
                return text
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (int, float, bool)):
        return str(value)
    return ""


def normalize_key_points(
    items: list[Any],
    *,
    label: str = "debate",
) -> list[dict[str, Any]]:
    """把 claim + evidence_ids 形式的论点统一成对象列表。"""
    result: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, str):
            claim = item.strip()
            evidence_ids: list[str] = []
        elif isinstance(item, dict):
            claim = coerce_text(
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
                    f"{label} key_points evidence_ids must be a list"
                )
        else:
            raise ValueError(f"{label} key_points must be objects")
        if claim:
            result.append(
                {
                    "claim": claim,
                    "evidence_ids": list(evidence_ids),
                }
            )
    return result


def format_key_points(key_points: list[dict[str, Any]]) -> str:
    if not key_points:
        return "- none"
    return "\n".join(
        f"- {point['claim']} ["
        f"{', '.join(point['evidence_ids']) or 'none'}]"
        for point in key_points
    )


def turn_label(turn: dict[str, Any]) -> str:
    """根据轮次、发言方和阶段生成 transcript 标题。"""
    side = str(turn.get("side") or "")
    phase = str(turn.get("phase") or side)
    round_no = int(turn.get("round") or 1)
    name = side.title() if side else "Speaker"
    kind = "rebuttal" if phase.endswith("_rebuttal") else "opening"
    return f"Round {round_no} - {name} {kind}"


def _truncate_text(text: Any, limit: int) -> str:
    value = str(text or "")
    if limit <= 0 or len(value) <= limit:
        return value
    return value[:limit].rstrip() + "\n...[truncated]"


def format_debate_history(
    turns: list[dict[str, Any]],
    *,
    debate: dict[str, Any],
) -> str:
    """按配置格式化辩论历史。

    ``history_mode=last_round``（默认）保留最近一轮完整内容，更早轮次按
    ``history_earlier_turn_chars`` 截断；``history_mode=full`` 保留全部内容。
    最终仍受 ``max_history_chars`` 总长度限制。
    """
    if not turns:
        return ""
    mode = str(debate.get("history_mode") or "last_round")
    max_chars = int(debate.get("max_history_chars") or 8000)
    earlier_chars = int(debate.get("history_earlier_turn_chars") or 1200)
    latest_round = max(int(turn.get("round") or 1) for turn in turns)
    sections: list[str] = []
    for turn in turns:
        current = dict(turn)
        round_no = int(current.get("round") or 1)
        if mode == "last_round" and round_no < latest_round:
            current["argument"] = _truncate_text(
                current.get("argument", ""),
                earlier_chars,
            )
        sections.append(format_turn(turn_label(current), current))
    text = "\n\n".join(sections)
    if len(text) <= max_chars:
        return text

    # Keep the most recent whole sections that fit, then hard-cap the result.
    kept_reversed: list[str] = []
    total = 0
    for section in reversed(sections):
        size = len(section) + 2
        if kept_reversed and total + size > max_chars:
            break
        kept_reversed.append(section)
        total += size
    kept = "\n\n".join(reversed(kept_reversed))
    if len(kept) > max_chars:
        kept = kept[-max_chars:]
    return "...[earlier debate truncated]\n" + kept


def format_turn(label: str, turn: dict[str, Any]) -> str:
    """把单个辩论阶段格式化为 transcript 段落。"""
    return (
        f"### {label}\n{turn['argument']}\n"
        f"Key points:\n{format_key_points(turn.get('key_points', []))}\n"
        f"Cited evidence: {', '.join(turn.get('cited_evidence', [])) or 'none'}"
    )


def write_transcript(
    *,
    run_dir,
    run_id: str,
    ticker: str,
    filename: str,
    turns: list[dict[str, Any]],
    debate: dict[str, Any],
    judge_cited_evidence: list[str],
) -> Path:
    path = Path(run_dir) / "outputs" / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "run_id": run_id,
                "ticker": ticker,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "max_rounds": debate.get("max_rounds", 1),
                "history_mode": debate.get("history_mode", "last_round"),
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


def finalize_debate(
    *,
    owner,
    result,
    evidence: DebateEvidence,
    turns: list[dict[str, Any]],
    debate: dict[str, Any],
    run_dir,
    run_id: str,
    ticker: str,
    transcript_name: str,
    summary_key: str = "key_evidence_summary",
    audit: dict[str, Any] | None = None,
) -> Path:
    """在 judge 输出后统一做上限检查、证据使用记录和 transcript 落盘。"""
    summary = result.fields.get(summary_key) or []
    allowed = set(evidence.scope.citation_ids)
    dropped: list[str] = []
    for item in summary:
        if not isinstance(item, dict):
            continue
        evidence_ids = item.get("evidence_ids")
        if not isinstance(evidence_ids, list):
            continue
        kept: list[str] = []
        for evidence_id in evidence_ids:
            if evidence_id in allowed:
                kept.append(evidence_id)
            else:
                dropped.append(evidence_id)
        item["evidence_ids"] = kept
    if dropped:
        logger.warning(
            get_i18n().t(
                "run.evidence_citation_out_of_scope",
                role_id=owner.role_id,
                evidence_ids=", ".join(sorted(set(dropped))),
            )
        )
    check_phase_limits(
        {
            "key_points": summary,
            "cited_evidence": result.cited_evidence,
        },
        role_id=owner.role_id,
        debate=debate,
        target=result.fields,
    )
    coverage = evidence.tool_context.evidence_coverage()
    owner._filter_out_of_scope_citations(result, evidence.scope)
    owner._normalize_data_suggestions(result)
    owner._record_evidence_usage(result, evidence.scope, coverage)
    owner._attach_evidence_coverage(
        result,
        coverage,
        warn_missing=not evidence.scope.is_upstream_mode,
    )
    transcript_path = write_transcript(
        run_dir=run_dir,
        run_id=run_id,
        ticker=ticker,
        filename=transcript_name,
        turns=turns,
        debate=debate,
        judge_cited_evidence=result.cited_evidence,
    )
    result.fields["debate_rounds"] = (
        max(int(turn.get("round") or 1) for turn in turns) if turns else 1
    )
    result.fields["debate_transcript_path"] = str(transcript_path)
    if audit:
        result.fields["context_budget"] = audit
    return transcript_path
