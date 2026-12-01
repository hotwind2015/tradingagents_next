"""LangGraph 驱动的报告生成器。"""

from __future__ import annotations

import json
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
from tradingagents.utils import set_i18n


WRAP_UP = (
    "现在停止调用工具。仅根据已有工具结果撰写完整的中文 Markdown 投资报告。"
    "报告需包含执行摘要、技术面、基本面、情绪面、风险提示和结论建议；"
    "关键事实必须引用已有证据 ID，不得补造数据。若数据不足，明确说明限制。"
)

DEFAULT_MAX_TOOL_ROUNDS = 2
DEFAULT_LLM_TIMEOUT_SECONDS = 120


class ReportState(TypedDict):
    """报告图状态。"""

    messages: Annotated[List[BaseMessage], add_messages]
    tool_rounds: int
    max_tool_rounds: int
    final_report: Optional[str]
    was_truncated: bool


class SafeToolNode(ToolNode):
    """记录工具执行耗时，并将工具异常作为结果交还给模型。"""

    def _execute_tool_sync(self, tool_request, input_type, config):
        tool_call = getattr(tool_request, "tool_call", {})
        tool_name = getattr(tool_request, "name", None) or tool_call.get(
            "name", "unknown"
        )
        tool_call_id = getattr(tool_request, "id", None) or tool_call.get(
            "id", "unknown"
        )
        started = time.monotonic()
        print(f"[REPORTER][TOOL] start {tool_name}", flush=True)
        try:
            result = super()._execute_tool_sync(tool_request, input_type, config)
        except Exception as exc:
            error_msg = f"TOOL_ERROR: {type(exc).__name__}: {exc}"
            print(
                f"[REPORTER][TOOL] failed {tool_name} "
                f"after {time.monotonic() - started:.1f}s: {error_msg}",
                flush=True,
            )
            return ToolMessage(
                content=error_msg,
                tool_call_id=tool_call_id,
                name=tool_name,
            )

        print(
            f"[REPORTER][TOOL] done {tool_name} "
            f"after {time.monotonic() - started:.1f}s",
            flush=True,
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

        if reporter_config:
            preset = reporter_config.get("preset", preset)
            template_dir = reporter_config.get("template_dir", template_dir)

        spec_loader = self.llm_generator
        if str(spec_loader.template_dir) != str(Path(template_dir)):
            spec_loader = LLMReportGenerator(
                self.llm_client, self.model_config, template_dir
            )
        spec = spec_loader.load_spec(preset)

        tools = self._build_tools(ctx, pm_decision)
        llm = self._init_llm()
        llm_with_tools = llm.bind_tools(tools)
        prompt_template = self._build_prompt_template(
            ticker, spec, pm_decision, ctx, lang
        )

        result = self._run_graph(
            llm=llm,
            llm_with_tools=llm_with_tools,
            tools=tools,
            prompt_template=prompt_template,
            ticker=ticker,
            preset=preset,
        )

        output_dir = ctx.shared_state.get("output_dir") or run_dir
        generated_files = self._save_report_files(
            str(output_dir), result, lang, ticker, preset
        )
        return {
            "generated_files": generated_files,
            "metadata": result.get("metadata", {}),
            "content": result.get("content", {}),
            "sections": result.get("sections", {}),
        }

    def _init_llm(self):
        """创建超时和重试策略明确的 LangChain ChatOpenAI 客户端。"""
        from langchain_openai import ChatOpenAI
        from tradingagents.config.settings import get_env_settings

        env = get_env_settings()
        config = self.model_config or {}
        api_key = env.llm_api_key.get_secret_value() if env.llm_api_key else None
        return ChatOpenAI(
            base_url=env.llm_base_url,
            api_key=api_key,
            model=config.get("model") or env.llm_model,
            temperature=config.get("temperature", 0.2),
            max_tokens=config.get("max_tokens", 4000),
            timeout=config.get("timeout", DEFAULT_LLM_TIMEOUT_SECONDS),
            max_retries=config.get("max_retries", 0),
        )

    def _build_tools(self, ctx, pm_decision) -> List[BaseTool]:
        """构建只读取当前 run 输出和证据的工具集。"""
        return create_evidence_tools(
            evidence_view=ctx.evidence,
            run_dir=str(ctx.run_dir),
            pm_decision=pm_decision,
            analyst_outputs=ctx.prior_outputs,
        )

    def _build_prompt_template(
        self,
        ticker: str,
        spec: ReportSpec,
        pm_decision,
        ctx,
        lang: str,
    ) -> ChatPromptTemplate:
        """构建简短提示，鼓励合并独立工具调用并尽早综合。"""
        pm_fields = getattr(pm_decision, "fields", {}) or {}
        pm_rating = pm_fields.get("final_rating", pm_fields.get("rating", "HOLD"))
        lang_name = {"zh-CN": "中文", "en-US": "English"}.get(lang, "中文")
        analyst_roles = sorted(
            role_id
            for role_id in getattr(ctx, "prior_outputs", {})
            if role_id not in {"project_manager", "report_generator"}
        )
        analyst_list = ", ".join(analyst_roles) or "通过工具查询"
        section_hints = [
            f"- {section.title} ({section.id})"
            for section in spec.sections
        ]
        sections_text = "\n".join(section_hints) or "根据数据选择合适章节"

        system_message = f"""你是专业的投资研究报告撰写专家，请用 {lang_name} 为 {ticker} 撰写报告。

PM 评级：{pm_rating}
已有分析师：{analyst_list}

规则：
- 只使用工具返回的分析输出和证据；关键事实必须引用证据 ID，如 [ev-0001]。
- 先用 list_available_context、list_analyst_outputs、list_evidence 了解可用数据；若请求互相独立，可在同一轮一起调用。
- 再按需读取相关分析师全文和证据字段，不要为了完成清单而读取全部数据。
- 信息足够时立即输出报告，不要重复查询、反复规划或延长分析。
- 最多进行 {DEFAULT_MAX_TOOL_ROUNDS} 轮工具调用；工具结果有限时说明数据限制。
- 报告结构可参考：
{sections_text}
- 报告必须是完整 Markdown，包含执行摘要、技术面、基本面、情绪面、风险提示和结论建议。"""

        return ChatPromptTemplate.from_messages(
            [
                ("system", system_message),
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
    ) -> Dict:
        """运行有限轮次的工具图，并用未绑定工具的模型收尾。"""
        max_tool_rounds = DEFAULT_MAX_TOOL_ROUNDS
        tool_node = SafeToolNode(tools, handle_tool_errors=False)
        model_requests = 0

        def invoke_model(model, messages, purpose):
            nonlocal model_requests
            model_requests += 1
            started = time.monotonic()
            print(
                f"[REPORTER][LLM] request #{model_requests} start "
                f"({purpose}, tool_rounds={max_tool_rounds})",
                flush=True,
            )
            try:
                response = model.invoke(
                    prompt_template.format_messages(messages=messages)
                )
            except Exception as exc:
                print(
                    f"[REPORTER][LLM] request #{model_requests} failed "
                    f"after {time.monotonic() - started:.1f}s: "
                    f"{type(exc).__name__}: {exc}",
                    flush=True,
                )
                raise
            print(
                f"[REPORTER][LLM] request #{model_requests} done "
                f"after {time.monotonic() - started:.1f}s",
                flush=True,
            )
            return response

        def llm_node(state: ReportState) -> Dict:
            tool_rounds = state.get("tool_rounds", 0)
            messages = state["messages"]
            if tool_rounds >= state.get("max_tool_rounds", max_tool_rounds):
                print(
                    f"[REPORTER][WRAP_UP] tool round limit reached "
                    f"({tool_rounds}/{max_tool_rounds}); invoking without tools",
                    flush=True,
                )
                response = invoke_model(
                    llm,
                    messages + [HumanMessage(content=WRAP_UP)],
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
                print(
                    f"[REPORTER][TOOLS] model requested "
                    f"{len(response.tool_calls)} tool(s)",
                    flush=True,
                )
                for tool_call in response.tool_calls:
                    args = json.dumps(tool_call.get("args", {}), ensure_ascii=False)
                    print(
                        f"[REPORTER][TOOLS] {tool_call.get('name', 'unknown')}"
                        f"({args[:240]})",
                        flush=True,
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
            "messages": [
                HumanMessage(
                    content=(
                        f"请为 {ticker} 生成完整分析报告。先从可用工具获取必要的"
                        "分析师输出和证据，信息足够后尽快完成。"
                    )
                )
            ],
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
        print(
            f"[REPORTER][START] ticker={ticker} preset={preset} "
            f"max_tool_rounds={max_tool_rounds}",
            flush=True,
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
            "model_requests": model_requests,
            "ticker": ticker,
            "preset": preset,
            "was_truncated": final_state.get("was_truncated", False),
        }
        print(
            f"[REPORTER][DONE] model_requests={model_requests} "
            f"tool_rounds={metadata['tool_rounds']} "
            f"report_chars={len(final_report)} "
            f"forced_final={metadata['was_truncated']}",
            flush=True,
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
            print(f"[REPORTER][WARN] HTML generation skipped: {exc}", flush=True)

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
