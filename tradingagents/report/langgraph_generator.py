"""LangGraph 驱动的报告生成器。"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, TypedDict, Annotated

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from tradingagents.evidence.context import create_evidence_tools
from tradingagents.report.llm_generator import LLMReportGenerator, ReportSpec
from tradingagents.prompt.renderer import PromptRenderer
from tradingagents.utils import set_i18n


DEFAULT_MAX_TOOL_ROUNDS = 2
DEFAULT_MAX_REPORT_REVISIONS = 1
DEFAULT_LLM_TIMEOUT_SECONDS = 120
_CITATION_PATTERN = re.compile(r"\[(ev-[A-Za-z0-9_-]+)\]")
_HEADING_PATTERN = re.compile(r"(?m)^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")
logger = logging.getLogger(__name__)


class ReportValidationError(RuntimeError):
    """Raised when a report remains invalid after its bounded correction pass."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("Report validation failed: " + "; ".join(errors))


class ReportState(TypedDict):
    """报告图状态。"""

    messages: Annotated[List[BaseMessage], add_messages]
    tool_rounds: int
    max_tool_rounds: int
    final_report: Optional[str]
    was_truncated: bool


class SafeToolNode(ToolNode):
    """记录工具执行耗时，并将工具异常作为结果交还给模型。"""

    def __init__(self, *args, verbose: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.verbose = verbose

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
        return result


@dataclass
class LangGraphReportGenerator:
    """通过有界工具轮次读取 run 产物并生成报告。"""

    llm_client: Any
    model_config: Dict
    template_dir: str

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
        if lang:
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

        tools = self._build_tools(ctx, pm_decision)
        llm = self._init_llm()
        llm_with_tools = llm.bind_tools(tools)
        prompt_context = self._prompt_context(ticker, spec, pm_decision, ctx, lang)
        prompt_template = self._build_prompt_template(
            ticker, spec, pm_decision, ctx, lang, prompt_context
        )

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
        report, validation = self._review_report(
            report=report,
            llm=llm,
            prompt_template=prompt_template,
            required_sections=getattr(
                spec, "required_sections", [section.title for section in spec.sections]
            ),
            evidence_ids=evidence_ids,
            max_revisions=getattr(
                spec, "max_report_revisions", DEFAULT_MAX_REPORT_REVISIONS
            ),
            revision_prompt_template=self._reporter_prompts(spec)["revision"],
        )
        result["content"]["report"] = report
        result["metadata"]["model_requests"] += validation["revision_attempts"]
        result["metadata"]["report_validation"] = validation

        output_dir = ctx.shared_state.get("output_dir") or run_dir
        generated_files = self._save_report_files(
            str(output_dir), result, lang, ticker, preset
        )
        empty_files = [
            path
            for path in generated_files
            if not Path(path).is_file() or Path(path).stat().st_size == 0
        ]
        if empty_files:
            raise RuntimeError(
                f"Report generator produced missing or empty files: {empty_files}"
            )
        return {
            "generated_files": generated_files,
            "metadata": result.get("metadata", {}),
            "content": result.get("content", {}),
            "sections": result.get("sections", {}),
        }

    def _init_llm(self):
        """创建共享限流、显式超时与有界重试的 LangChain 客户端。"""
        from tradingagents.llm.langchain_client import RateLimitedChatOpenAI
        from tradingagents.config.settings import get_env_settings

        env = get_env_settings()
        config = self.model_config or {}
        api_key = env.llm_api_key.get_secret_value() if env.llm_api_key else None
        return RateLimitedChatOpenAI(
            base_url=env.llm_base_url,
            api_key=api_key,
            model=config.get("model") or env.llm_model,
            temperature=config.get("temperature", 0.2),
            max_tokens=config.get("max_tokens", 4000),
            timeout=config.get("timeout", DEFAULT_LLM_TIMEOUT_SECONDS),
            max_retries=0,
            rate_limit_rpm=config.get("rpm", 30),
            rate_limit_retries=config.get("max_retries", 5),
            rate_limit_retry_delay=config.get("retry_delay", 30),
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
        pm_fields = getattr(pm_decision, "fields", {}) or {}
        analyst_roles = sorted(
            role_id
            for role_id in getattr(ctx, "prior_outputs", {})
            if role_id not in {"project_manager", "report_generator"}
        )
        return {
            "ticker": ticker,
            "output_language": {"zh-CN": "中文", "en-US": "English"}.get(lang, "中文"),
            "pm_rating": pm_fields.get(
                "final_rating", pm_fields.get("rating", "HOLD")
            ),
            "analyst_roles": ", ".join(analyst_roles) or "通过工具查询",
            "sections": spec.sections,
            "required_sections": getattr(
                spec, "required_sections", [section.title for section in spec.sections]
            ),
            "max_tool_rounds": getattr(
                spec, "max_tool_rounds", DEFAULT_MAX_TOOL_ROUNDS
            ),
        }

    def _reporter_prompts(self, spec: ReportSpec) -> dict[str, str]:
        prompts = getattr(spec, "reporter_prompts", None)
        if prompts:
            return prompts
        default_dir = (
            Path(__file__).resolve().parents[2]
            / "templates"
            / "report"
            / "us"
            / "professional"
        )
        return LLMReportGenerator(
            self.llm_client,
            self.model_config,
            str(default_dir),
        ).load_spec("us-professional").reporter_prompts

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

    def _review_report(
        self,
        report: str,
        llm,
        prompt_template: ChatPromptTemplate,
        required_sections: list[str],
        evidence_ids: set[str],
        max_revisions: int = DEFAULT_MAX_REPORT_REVISIONS,
        revision_prompt_template: str | None = None,
    ) -> tuple[str, Dict[str, Any]]:
        """Check report structure/citations and allow bounded corrective rewrites."""
        if revision_prompt_template is None:
            revision_prompt_template = self._reporter_prompts(
                self.llm_generator.load_spec("us-professional")
            )["revision"]
        errors = self._report_validation_errors(
            report,
            required_sections,
            evidence_ids,
        )
        revision_attempts = 0
        while errors and revision_attempts < max_revisions:
            correction_prompt = self.prompt_renderer.render_string(
                revision_prompt_template,
                {
                    "errors": errors,
                    "required_sections": required_sections,
                    "allowed_evidence_ids": sorted(evidence_ids),
                    "report": report,
                },
            )
            response = llm.invoke(
                prompt_template.format_messages(
                    messages=[HumanMessage(content=correction_prompt)]
                )
            )
            if getattr(response, "tool_calls", None):
                raise RuntimeError(
                    "Unbound report correction unexpectedly returned tool calls"
                )
            report = self._message_text(
                getattr(response, "content", response)
            )
            revision_attempts += 1
            errors = self._report_validation_errors(
                report,
                required_sections,
                evidence_ids,
            )

        if errors:
            raise ReportValidationError(errors)

        return report, {
            "status": "passed",
            "required_sections": required_sections,
            "cited_evidence_ids": sorted(set(_CITATION_PATTERN.findall(report))),
            "revision_attempts": revision_attempts,
            "max_revision_attempts": max_revisions,
        }

    @staticmethod
    def _report_validation_errors(
        report: str,
        required_sections: list[str],
        evidence_ids: set[str],
    ) -> list[str]:
        errors = []
        headings = [
            heading.strip().casefold()
            for heading in _HEADING_PATTERN.findall(report or "")
        ]
        for title in required_sections:
            if title.casefold() not in headings:
                errors.append(f"missing required section: {title}")

        citations = set(_CITATION_PATTERN.findall(report or ""))
        invalid_citations = sorted(citations - evidence_ids)
        if invalid_citations:
            errors.append(
                "unknown evidence citations: " + ", ".join(invalid_citations)
            )
        if evidence_ids and not citations:
            errors.append("report has no evidence citations")
        return errors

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
        tool_node = SafeToolNode(
            tools, handle_tool_errors=False, verbose=verbose
        )
        model_requests = 0

        def invoke_model(model, messages, purpose):
            nonlocal model_requests
            model_requests += 1
            started = time.monotonic()
            if verbose:
                logger.info(
                    "[REPORTER][LLM] request #%s start (%s, tool_rounds=%s)",
                    model_requests,
                    purpose,
                    max_tool_rounds,
                )
            try:
                response = model.invoke(
                    prompt_template.format_messages(messages=messages)
                )
            except Exception as exc:
                logger.exception(
                    "[REPORTER][LLM] request #%s failed after %.1fs",
                    model_requests,
                    time.monotonic() - started,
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
                    raise RuntimeError(
                        "LLM returned an empty report after tool rounds were exhausted"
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

    def _save_report_files(
        self,
        run_dir: str,
        result: Dict,
        lang: str,
        ticker: str,
        preset: str,
    ) -> List[str]:
        """保存 Markdown 与 HTML 报告。"""
        report_md = result.get("content", {}).get("report", "")
        if not report_md:
            return []

        output_dir = Path(run_dir) / "report"
        output_dir.mkdir(parents=True, exist_ok=True)
        timestamp = Path(run_dir).name
        generated = []

        md_file = output_dir / f"{ticker}_{preset}_{lang}_{timestamp}.md"
        md_file.write_text(report_md, encoding="utf-8")
        generated.append(str(md_file))

        try:
            import markdown

            html_content = markdown.markdown(
                report_md, extensions=["tables", "fenced_code"]
            )
            html_template = f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
    <meta charset="utf-8">
    <title>{ticker} Analysis Report</title>
    <style>
        body {{ font-family: sans-serif; line-height: 1.6; max-width: 900px; margin: 0 auto; padding: 20px; }}
        h1, h2, h3 {{ color: #1a1a2e; }}
        table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; }}
        th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
        pre {{ background: #f4f4f4; padding: 1rem; overflow-x: auto; }}
    </style>
</head>
<body>
{html_content}
</body>
</html>"""
            html_file = output_dir / f"{ticker}_{preset}_{lang}_{timestamp}.html"
            html_file.write_text(html_template, encoding="utf-8")
            generated.append(str(html_file))
        except ImportError as exc:
            logger.warning("[REPORTER][WARN] HTML generation skipped: %s", exc)

        return generated


def create_langgraph_report_generator(
    llm_client: Any,
    model_config: Dict,
    template_dir: str,
) -> LangGraphReportGenerator:
    """兼容旧调用方的生成器工厂。"""
    return LangGraphReportGenerator(
        llm_client=llm_client,
        model_config=model_config,
        template_dir=template_dir,
    )
