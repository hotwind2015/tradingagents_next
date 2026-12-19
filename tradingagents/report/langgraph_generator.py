"""LangGraph 驱动的报告生成器。"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, TypedDict, Annotated

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from tradingagents.config.languages import language_prompt_word, normalize_language
from tradingagents.logging import mark_error_logged

from tradingagents.evidence.context import create_evidence_tools
from tradingagents.evidence.data_feedback import report_data_feedback
from tradingagents.llm.context import (
    budget_kwargs,
    count_tokens,
    is_context_length_error,
    prepare_messages_for_request,
    record_event,
    reduce_context_budget,
    truncate_tool_output,
)
from tradingagents.report.llm_generator import LLMReportGenerator, ReportSpec
from tradingagents.report.validation import (
    ReportValidationError,
    extract_citation_ids,
    validate_report,
)
from tradingagents.prompt.renderer import PromptRenderer
from tradingagents.utils import get_i18n, set_i18n
from tradingagents.utils.debug import log_exception


DEFAULT_MAX_TOOL_ROUNDS = 2
logger = logging.getLogger(__name__)


class ReportState(TypedDict):
    """报告图状态。"""

    messages: Annotated[List[BaseMessage], add_messages]
    tool_rounds: int
    max_tool_rounds: int
    final_report: Optional[str]
    was_truncated: bool


class SafeToolNode(ToolNode):
    """记录工具执行耗时，并将工具异常作为结果交还给模型。"""

    def __init__(
        self,
        *args,
        verbose: bool = False,
        max_tool_output_tokens: int | None = None,
        audit: Dict[str, Any] | None = None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.verbose = verbose
        self.max_tool_output_tokens = max_tool_output_tokens
        self.audit = audit

    def _execute_tool_sync(self, tool_request, input_type, config):
        tool_call = getattr(tool_request, "tool_call", {})
        tool_name = getattr(tool_request, "name", None) or tool_call.get(
            "name", "unknown"
        )
        tool_call_id = getattr(tool_request, "id", None) or tool_call.get(
            "id", "unknown"
        )
        started = time.monotonic()
        if self.verbose:
            logger.info("[REPORTER][TOOL] start %s", tool_name)
        try:
            result = super()._execute_tool_sync(tool_request, input_type, config)
        except Exception as exc:
            error_msg = f"TOOL_ERROR: {type(exc).__name__}: {exc}"
            logger.warning(
                "[REPORTER][TOOL] failed %s after %.1fs: %s",
                tool_name,
                time.monotonic() - started,
                error_msg,
            )
            return ToolMessage(
                content=error_msg,
                tool_call_id=tool_call_id,
                name=tool_name,
            )

        if self.verbose:
            logger.info(
                "[REPORTER][TOOL] done %s after %.1fs",
                tool_name,
                time.monotonic() - started,
            )
        tool_cap = (
            max(1, self.max_tool_output_tokens - 200)
            if self.max_tool_output_tokens
            else 0
        )
        if (
            isinstance(result, ToolMessage)
            and tool_cap
            and count_tokens(str(result.content)) > tool_cap
        ):
            before = count_tokens(str(result.content))
            result = ToolMessage(
                content=truncate_tool_output(str(result.content), tool_cap),
                tool_call_id=result.tool_call_id,
                name=result.name,
            )
            record_event(
                self.audit,
                "tool_output_truncated",
                tool=tool_name,
                tokens_before=before,
                tokens_after=count_tokens(str(result.content)),
            )
            logger.warning(
                get_i18n().t(
                    "report.langgraph.tool_output_truncated",
                    tool=tool_name,
                    tokens=before,
                )
            )
        return result


@dataclass
class LangGraphReportGenerator:
    """通过有界工具轮次读取 run 产物并生成报告。"""

    llm_client: Any
    model_config: Dict
    template_dir: str
    chat_model: Any = None

    def __post_init__(self):
        self.llm_generator = LLMReportGenerator(
            self.llm_client, self.model_config, self.template_dir
        )
        self.prompt_renderer = PromptRenderer(Path(self.template_dir))

    def generate(
        self,
        ctx,
        pm_decision,
        lang: str,
        preset: str,
        reporter_config: Optional[Dict] = None,
    ) -> Dict:
        """生成报告并保存到当前 run 的报告目录。"""
        lang = normalize_language(lang)
        set_i18n(lang)

        ticker = getattr(ctx, "ticker", "UNKNOWN")
        run_dir = Path(getattr(ctx, "run_dir", "."))
        template_dir = self.template_dir
        reporter_config = reporter_config or {}
        verbose = reporter_config.get("verbose", False)
        if not isinstance(verbose, bool):
            raise ValueError("reporter_config.verbose must be a boolean")

        if reporter_config:
            preset = reporter_config.get("preset", preset)
            template_dir = reporter_config.get("template_dir", template_dir)
        self.prompt_renderer = PromptRenderer(Path(template_dir))

        spec_loader = self.llm_generator
        if str(spec_loader.template_dir) != str(Path(template_dir)):
            spec_loader = LLMReportGenerator(
                self.llm_client, self.model_config, template_dir
            )
        spec = spec_loader.load_spec(preset)

        tools = self._build_tools(ctx, None)
        llm = self._init_llm()
        llm_with_tools = llm.bind_tools(tools)
        prompt_context = self._prompt_context(ticker, spec, None, ctx, lang)
        prompt_template = self._build_prompt_template(
            ticker, spec, None, ctx, lang, prompt_context
        )
        self._persist_reporter_prompt(ctx, spec, prompt_context)

        result = self._run_graph(
            llm=llm,
            llm_with_tools=llm_with_tools,
            tools=tools,
            prompt_template=prompt_template,
            ticker=ticker,
            preset=preset,
            max_tool_rounds=getattr(
                spec, "max_tool_rounds", DEFAULT_MAX_TOOL_ROUNDS
            ),
            initial_user_prompt=self.prompt_renderer.render_string(
                self._reporter_prompts(spec)["user"], prompt_context
            ),
            forced_final_prompt=self.prompt_renderer.render_string(
                self._reporter_prompts(spec)["forced_final"], prompt_context
            ),
            verbose=verbose,
        )

        report = result.get("content", {}).get("report", "")
        evidence_ids = getattr(ctx.evidence, "evidence_ids", None)
        if evidence_ids is None:
            raise TypeError("Report generation requires an EvidenceView with evidence_ids")
        required_sections = spec.required_sections or [
            section.title for section in spec.sections
        ]
        validation_errors = validate_report(
            report,
            required_sections=required_sections,
            evidence_ids=evidence_ids,
        )
        result["metadata"]["report_validation"] = {
            "status": "draft",
            "required_sections": required_sections,
            "errors": validation_errors,
            "cited_evidence_ids": extract_citation_ids(report),
        }

        output_dir = Path(ctx.shared_state.get("output_dir") or run_dir) / "report"
        output_dir.mkdir(parents=True, exist_ok=True)
        draft_path = output_dir / f"draft_{ticker}_{preset}_{lang}.md"
        draft_path.write_text(report, encoding="utf-8")

        return {
            "draft_path": str(draft_path),
            "draft_report": report,
            "validation_errors": validation_errors,
            "required_sections": required_sections,
            "preset": preset,
            "metadata": result.get("metadata", {}),
            "content": result.get("content", {}),
            "sections": result.get("sections", {}),
        }

    def _init_llm(self):
        """返回 Orchestrator 按 deep tier 注入的 ChatModel。

        Reporter 不再自行读取环境变量或创建客户端；如果调用方只提供
        了实现 ``get_chat_model()`` 的 LLM 客户端，则复用它构造模型。
        """
        if self.chat_model is not None:
            return self.chat_model
        if isinstance(self.llm_client, BaseChatModel):
            # 兼容直接把 LangChain ChatModel 作为 llm_client 传入的旧调用方。
            return self.llm_client
        get_chat_model = getattr(self.llm_client, "get_chat_model", None)
        if callable(get_chat_model):
            return get_chat_model()
        raise RuntimeError(
            "LangGraphReportGenerator requires an injected chat_model. "
            "RoleRunner must provide it via shared_state['langchain_llm']."
        )

    def _build_tools(self, ctx, pm_decision) -> List[BaseTool]:
        """构建只读取当前 run 输出和证据的工具集。"""
        return create_evidence_tools(
            evidence_view=ctx.evidence,
            run_dir=str(ctx.run_dir),
            pm_decision=pm_decision,
            analyst_outputs=ctx.prior_outputs,
        )

    @staticmethod
    def _prompt_context(
        ticker: str,
        spec: ReportSpec,
        pm_decision,
        ctx,
        lang: str,
    ) -> dict[str, Any]:
        from datetime import datetime

        analyst_roles = sorted(
            role_id
            for role_id in getattr(ctx, "prior_outputs", {})
            if role_id not in {"project_manager", "report_generator"}
        )
        required_sections = spec.required_sections or [
            section.title for section in spec.sections
        ]
        return {
            "ticker": ticker,
            "output_language": language_prompt_word(lang),
            "current_date": datetime.now().strftime("%Y-%m-%d"),
            "analyst_roles": ", ".join(analyst_roles) or "通过工具查询",
            "analyst_outputs": LangGraphReportGenerator._analyst_payload(ctx),
            "data_feedback": report_data_feedback(
                (getattr(ctx, "shared_state", None) or {}).get("data_feedback")
            ),
            "sections": spec.sections,
            "required_sections": required_sections,
            "max_tool_rounds": getattr(
                spec, "max_tool_rounds", DEFAULT_MAX_TOOL_ROUNDS
            ),
        }

    @staticmethod
    def _analyst_payload(ctx) -> dict[str, Any]:
        """Serialize available analyst outputs for direct prompt injection."""
        team = getattr(getattr(ctx, "recipe", None), "team", None)
        reporter_ids = set(getattr(team, "report_generator", []) or [])
        excluded = {"project_manager"} | reporter_ids
        payload: dict[str, Any] = {}
        for role_id, output in getattr(ctx, "prior_outputs", {}).items():
            if role_id in excluded:
                continue
            if getattr(output, "role_id", role_id) in excluded:
                continue
            payload[role_id] = {
                "role_id": getattr(output, "role_id", role_id),
                "narrative": getattr(output, "narrative", "") or "",
                "fields": getattr(output, "fields", {}) or {},
                "cited_evidence": getattr(output, "cited_evidence", []) or [],
            }
        return json.loads(json.dumps(payload, ensure_ascii=False, default=str))

    def _reporter_prompts(self, spec: ReportSpec) -> dict[str, str]:
        prompts = getattr(spec, "reporter_prompts", None)
        if prompts:
            return prompts
        default_dir = (
            Path(__file__).resolve().parents[2]
            / "templates"
            / "report"
            / "default"
        )
        return LLMReportGenerator(
            self.llm_client,
            self.model_config,
            str(default_dir),
        ).load_spec("default").reporter_prompts

    def _persist_reporter_prompt(
        self,
        ctx,
        spec: ReportSpec,
        prompt_context: dict[str, Any],
    ) -> None:
        persister = ctx.shared_state.get("prompt_persister")
        if persister is None:
            return
        prompts = self._reporter_prompts(spec)
        system = self.prompt_renderer.render_string(
            prompts["system"], prompt_context
        )
        user = self.prompt_renderer.render_string(prompts["user"], prompt_context)
        persister.save(
            "report_generator",
            1,
            f"## system\n{system}\n\n## user\n{user}",
            {"template": str(self.template_dir)},
        )

    def _build_prompt_template(
        self,
        ticker: str,
        spec: ReportSpec,
        pm_decision,
        ctx,
        lang: str,
        prompt_context: dict[str, Any] | None = None,
    ) -> ChatPromptTemplate:
        """Render the configured Jinja2 system prompt into a LangChain template."""
        context = prompt_context or self._prompt_context(
            ticker, spec, pm_decision, ctx, lang
        )
        system_message = self.prompt_renderer.render_string(
            self._reporter_prompts(spec)["system"], context
        )

        return ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    system_message.replace("{", "{{").replace("}", "}}"),
                ),
                MessagesPlaceholder(variable_name="messages"),
            ]
        )

    def _run_graph(
        self,
        llm,
        llm_with_tools,
        tools: List[BaseTool],
        prompt_template: ChatPromptTemplate,
        ticker: str,
        preset: str,
        max_tool_rounds: int | None = None,
        initial_user_prompt: str = "",
        forced_final_prompt: str = "",
        verbose: bool = False,
    ) -> Dict:
        """运行有限轮次的工具图，并用未绑定工具的模型收尾。"""
        max_tool_rounds = (
            DEFAULT_MAX_TOOL_ROUNDS if max_tool_rounds is None else max_tool_rounds
        )
        model_requests = 0
        budget = budget_kwargs(self.model_config)
        budget_audit: Dict[str, Any] = {}
        tool_node = SafeToolNode(
            tools,
            handle_tool_errors=False,
            verbose=verbose,
            max_tool_output_tokens=budget["max_tool_output_tokens"],
            audit=budget_audit,
        )

        def invoke_model(model, messages, purpose):
            nonlocal model_requests
            model_requests += 1
            context_retries = 0
            while True:
                started = time.monotonic()
                request_messages = prepare_messages_for_request(
                    prompt_template.format_messages(messages=messages),
                    llm=llm,
                    max_context_tokens=budget["max_context_tokens"],
                    max_response_tokens=budget["max_response_tokens"],
                    max_tool_output_tokens=budget["max_tool_output_tokens"],
                    role_id="REPORTER",
                    audit=budget_audit,
                )
                if verbose:
                    logger.info(
                        "[REPORTER][LLM] request #%s start (%s, tool_rounds=%s)",
                        model_requests,
                        purpose,
                        max_tool_rounds,
                    )
                try:
                    response = model.invoke(request_messages)
                    break
                except Exception as exc:
                    if (
                        is_context_length_error(exc)
                        and context_retries < budget["max_context_retries"]
                    ):
                        context_retries += 1
                        previous = budget["max_context_tokens"]
                        budget["max_context_tokens"] = reduce_context_budget(
                            previous
                        )
                        record_event(
                            budget_audit,
                            "context_retry",
                            previous_budget=previous,
                            new_budget=budget["max_context_tokens"],
                        )
                        logger.warning(
                            "[REPORTER] request #%s exceeded the provider "
                            "context window; pruning budget %s -> %s and "
                            "retrying (%s/%s)",
                            model_requests,
                            previous,
                            budget["max_context_tokens"],
                            context_retries,
                            budget["max_context_retries"],
                        )
                        continue
                    log_exception(
                        logger,
                        (
                            f"[REPORTER][LLM] request #{model_requests} failed "
                            f"after {time.monotonic() - started:.1f}s"
                        ),
                        exc,
                    )
                    raise
            if verbose:
                logger.info(
                    "[REPORTER][LLM] request #%s done after %.1fs",
                    model_requests,
                    time.monotonic() - started,
                )
            return response

        def llm_node(state: ReportState) -> Dict:
            tool_rounds = state.get("tool_rounds", 0)
            messages = state["messages"]
            if tool_rounds >= state.get("max_tool_rounds", max_tool_rounds):
                if verbose:
                    logger.info(
                        "[REPORTER][WRAP_UP] tool round limit reached (%s/%s); "
                        "invoking without tools",
                        tool_rounds,
                        max_tool_rounds,
                    )
                response = invoke_model(
                    llm,
                    messages + [HumanMessage(content=forced_final_prompt)],
                    "forced final synthesis",
                )
                if response.tool_calls:
                    raise RuntimeError(
                        "Unbound final report request unexpectedly returned tool calls"
                    )
                report = self._message_text(response.content)
                if not report:
                    metadata = getattr(response, "response_metadata", {}) or {}
                    additional = getattr(response, "additional_kwargs", {}) or {}
                    logger.error(
                        "[REPORTER][EMPTY] forced final returned no report; "
                        "finish_reason=%r content_type=%s content=%r "
                        "additional_keys=%s refusal=%r response_metadata=%r",
                        metadata.get("finish_reason"),
                        type(response.content).__name__,
                        str(response.content)[:500],
                        sorted(additional),
                        additional.get("refusal"),
                        metadata,
                    )
                    raise mark_error_logged(
                        RuntimeError(
                            "LLM returned an empty report after tool rounds were exhausted"
                        )
                    )
                return {
                    "messages": [response],
                    "final_report": report,
                    "was_truncated": True,
                }

            response = invoke_model(
                llm_with_tools, messages, f"tool round {tool_rounds + 1}"
            )
            if response.tool_calls:
                if verbose:
                    logger.info(
                        "[REPORTER][TOOLS] model requested %s tool(s)",
                        len(response.tool_calls),
                    )
                    for tool_call in response.tool_calls:
                        args = json.dumps(
                            tool_call.get("args", {}), ensure_ascii=False
                        )
                        logger.info(
                            "[REPORTER][TOOLS] %s(%s)",
                            tool_call.get("name", "unknown"),
                            args[:240],
                        )
                return {
                    "messages": [response],
                    "tool_rounds": tool_rounds + 1,
                }

            report = self._message_text(response.content)
            if not report:
                raise RuntimeError("LLM returned an empty report")
            return {
                "messages": [response],
                "final_report": report,
                "was_truncated": False,
            }

        def should_continue(state: ReportState) -> str:
            messages = state["messages"]
            if (
                messages
                and isinstance(messages[-1], AIMessage)
                and messages[-1].tool_calls
                and state.get("tool_rounds", 0) <= max_tool_rounds
            ):
                return "tools"
            return END

        initial_state: ReportState = {
            "messages": [HumanMessage(content=initial_user_prompt)],
            "tool_rounds": 0,
            "max_tool_rounds": max_tool_rounds,
            "final_report": None,
            "was_truncated": False,
        }

        graph = StateGraph(ReportState)
        graph.add_node("llm", llm_node)
        graph.add_node("tools", tool_node)
        graph.add_edge(START, "llm")
        graph.add_conditional_edges(
            "llm", should_continue, {"tools": "tools", END: END}
        )
        graph.add_edge("tools", "llm")

        app = graph.compile(checkpointer=MemorySaver())
        config = {
            "configurable": {"thread_id": f"report-{time.monotonic_ns()}"},
            "recursion_limit": max_tool_rounds * 2 + 5,
        }
        if verbose:
            logger.info(
                "[REPORTER][START] ticker=%s preset=%s max_tool_rounds=%s",
                ticker,
                preset,
                max_tool_rounds,
            )

        final_report = None
        final_state = {}
        for chunk in app.stream(initial_state, config, stream_mode="values"):
            final_state = chunk
            report = chunk.get("final_report")
            if report:
                final_report = report

        if not final_report:
            raise RuntimeError(
                "Report graph ended without producing a report "
                f"(tool_rounds={final_state.get('tool_rounds', 0)})"
            )

        metadata = {
            "tool_rounds": final_state.get("tool_rounds", 0),
            "max_tool_rounds": max_tool_rounds,
            "model_requests": model_requests,
            "ticker": ticker,
            "preset": preset,
            "was_truncated": final_state.get("was_truncated", False),
        }
        if budget_audit:
            metadata["context_budget"] = budget_audit
        if verbose:
            logger.info(
                "[REPORTER][DONE] model_requests=%s tool_rounds=%s "
                "report_chars=%s forced_final=%s",
                model_requests,
                metadata["tool_rounds"],
                len(final_report),
                metadata["was_truncated"],
            )
        return {"content": {"report": final_report}, "metadata": metadata}

    @staticmethod
    def _message_text(content: Any) -> str:
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            return "".join(
                item.get("text", "") if isinstance(item, dict) else str(item)
                for item in content
            ).strip()
        return str(content or "").strip()

def create_langgraph_report_generator(
    llm_client: Any,
    model_config: Dict,
    template_dir: str,
    chat_model: Any = None,
) -> LangGraphReportGenerator:
    """兼容旧调用方的生成器工厂。"""
    return LangGraphReportGenerator(
        llm_client=llm_client,
        model_config=model_config,
        template_dir=template_dir,
        chat_model=chat_model,
    )
