from __future__ import annotations

import json
import tempfile
from datetime import datetime
from typing import Any, TYPE_CHECKING, Dict, List
from tradingagents.evidence.view import EvidenceView
from tradingagents.roles.base import ProjectManager as ProjectManagerBase, RoleOutput, RoleBase
from tradingagents.utils.json_parser import extract_json
from tradingagents.utils import get_i18n, set_i18n

if TYPE_CHECKING:
    from tradingagents.run.context import AnalystContext

# LangGraph imports
try:
    from langgraph.graph import StateGraph, START, END
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.prebuilt import ToolNode
    from langchain_core.messages import HumanMessage, SystemMessage, AIMessage, ToolMessage
    from langchain_core.tools import BaseTool
    LANGGRAPH_AVAILABLE = True
except ImportError:
    LANGGRAPH_AVAILABLE = False


class ProjectManager(RoleBase):
    role_id = "project_manager"
    consumes = []  # 空 = 默认消费所有 analyst 的输出
    template = "project_manager.j2"

    def __init__(self):
        # 纯决策者，内部使用 LangGraph 编排报告生成
        pass

    def configure(self, args: dict[str, Any]) -> None:
        """接收 recipe.args 配置"""
        self.args = args or {}

    def prepare_context(self, ctx: "AnalystContext") -> dict[str, Any]:
        """准备 LLM 决策上下文：仅收集分析师输出，不处理证据、不编译章节"""
        # 1. 收集分析师输出
        analyst_data = {}
        all_cited_ids = set()

        for role_id, output in ctx.prior_outputs.items():
            analyst_data[role_id] = {
                "role_id": output.role_id,
                "display_name": self._get_display_name(role_id),
                "narrative": output.narrative,
                "fields": output.fields,
                "cited_evidence": output.cited_evidence,
            }
            all_cited_ids.update(output.cited_evidence)

        # 2. 仅收集引用的证据 ID 列表（供 LLM 参考，不做深度提取）
        evidence_refs = {"cited_ids": list(all_cited_ids)}

        return {
            "ticker": ctx.ticker,
            "analyst_data": analyst_data,
            "evidence_refs": evidence_refs,
            "output_language": ctx.lang,
            "run_time": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            "i18n": get_i18n(),
        }

    def parse_output(self, raw_response: str) -> RoleOutput:
        """解析 LLM 输出为 PM 决策"""
        from tradingagents.roles.base import RoleOutput
        
        # 尝试提取 JSON
        data = extract_json(raw_response)
        if not data:
            # 回退：用原始文本构建决策
            data = {
                "decision": raw_response[:2000],
                "rating": "HOLD",
                "confidence": 0.5,
                "reasoning": raw_response[:1000],
            }
        
        return RoleOutput(
            role_id=self.role_id,
            narrative=data.get("reasoning", raw_response[:1000]),
            fields={
                "decision": data.get("decision", ""),
                "rating": data.get("rating", "HOLD"),
                "confidence": data.get("confidence", 0.5),
                "reasoning": data.get("reasoning", ""),
                "key_factors": data.get("key_factors", []),
                "risk_factors": data.get("risk_factors", []),
            },
            cited_evidence=[],
        )

    def _get_display_name(self, role_id: str) -> str:
        """获取分析师显示名称"""
        i18n = get_i18n()
        names = {
            "market_analyst": i18n.t("report.analyst_views.market_analyst", default="Market Analyst"),
            "sentiment_analyst": i18n.t("report.analyst_views.sentiment_analyst", default="Sentiment Analyst"),
            "news_analyst": i18n.t("report.analyst_views.news_analyst", default="News Analyst"),
            "fundamentals_analyst": i18n.t("report.analyst_views.fundamentals_analyst", default="Fundamentals Analyst"),
            "risk_manager": i18n.t("report.analyst_views.risk_manager", default="Risk Manager"),
            "trader": i18n.t("report.analyst_views.trader", default="Trader"),
            "research_manager": i18n.t("report.analyst_views.research_manager", default="Research Manager"),
        }
        return names.get(role_id, role_id)

    def _get_reporter_roles(self, ctx) -> list[str]:
        """从配置中获取 reporter role 列表"""
        # 优先从 PM args 读取（新配置格式）
        if self.args and "reporters" in self.args and self.args["reporters"]:
            return [r.get("role_id", "report_generator") for r in self.args["reporters"]]
        
        # 兼容旧配置：从 recipe 配置中获取
        if hasattr(ctx, 'team'):
            team = ctx.team
            if hasattr(team, 'report_generator'):
                reporters = team.report_generator
                if isinstance(reporters, list):
                    return reporters
                elif isinstance(reporters, str):
                    return [reporters]
        return []

    def _run_reporter_graph(self, ctx, reporter_roles: list[str]) -> dict:
        """运行报告生成 LangGraph - 内部实现报告生成逻辑"""
        # 获取 LLM client
        llm_client = ctx.shared_state.get("llm_client")
        if not llm_client:
            raise RuntimeError("LLM client not found in shared_state")
        
        # 初始化 Loader（工具需要）
        from tradingagents.evidence.context.loader import RunContextLoader
        from tradingagents.evidence.context import tools as evidence_tools
        loader = RunContextLoader(ctx.run_dir)
        evidence_tools.set_loader(loader)
        
        # 确定 preset 和 template_dir（默认使用专业版）
        preset = "us-professional"
        template_dir = "templates/report/us/professional"
        
        # 获取模型配置
        model_config = ctx.model_config or {}
        
        # 初始化 LangGraph 报告生成器
        from tradingagents.report.langgraph_generator import LangGraphReportGenerator
        
        # 从 PM args 读取 reporter 配置
        reporter_config = None
        if self.args and "reporters" in self.args and self.args["reporters"]:
            reporter_config = self.args["reporters"][0]  # 取第一个 reporter 配置
        
        # 确定 preset 和 template_dir（优先用 reporter_config，其次回退默认）
        preset = "us-simple"
        template_dir = "templates/report/us/simple"
        if reporter_config:
            preset = reporter_config.get("preset", preset)
            template_dir = reporter_config.get("template_dir", template_dir)
        
        langgraph_generator = LangGraphReportGenerator(
            llm_client=ctx.shared_state.get("llm_client"),
            model_config=ctx.model_config or {},
            template_dir=template_dir
        )
        
        # 生成报告
        lang = getattr(ctx, 'lang', 'zh-CN')
        print(f"[DEBUG] _run_reporter_graph: calling langgraph_generator.generate with lang={lang}, preset={preset}")
        result = langgraph_generator.generate(
            ctx=ctx,
            pm_decision=ctx.prior_outputs.get("project_manager"),
            lang=lang,
            preset=preset,
            reporter_config=reporter_config
        )
        
        print(f"[DEBUG] _run_reporter_graph: result keys = {list(result.keys()) if isinstance(result, dict) else 'not dict'}")
        if isinstance(result, dict):
            print(f"[DEBUG] _run_reporter_graph: result keys = {list(result.keys())}")
            if "content" in result:
                print(f"[DEBUG] _run_reporter_graph: content keys = {list(result.get('content', {}).keys())}")
        
        # 落盘（generate 内部已保存，这里直接返回 generated_files）
        generated_files = result.get("generated_files", [])
        
        return {
            "generated_files": generated_files,
            "metadata": result.get("metadata", {})
        }

    def analyze(self, ctx: "AnalystContext") -> RoleOutput:
        """保存报告文件"""
        from pathlib import Path
        import tempfile
        
        # 优先使用 shared_state 中的 output_dir，否则用 run_dir
        output_dir = ctx.shared_state.get("output_dir")
        if output_dir:
            run_dir = Path(output_dir)
        else:
            run_dir = getattr(ctx, 'run_dir', None)
            if not run_dir:
                from pathlib import Path
                run_dir = Path.cwd() / "runs" / getattr(ctx, 'run_id', 'unknown')
        
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        
        suffix = "us-professional"
        base_name = f"complete_report.{suffix}.{lang}"
        
        generated_files = []
        
        content = result.get("content", {})
        print(f"[DEBUG] _save_report_files: result keys = {list(result.keys())}")
        print(f"[DEBUG] _save_report_files: content keys = {list(result.get('content', {}).keys())}")
        print(f"[DEBUG] _save_report_files: run_dir = {run_dir}")
        
        for fmt, content in result.get("content", {}).items():
            if fmt == "markdown":
                ext = "md"
            elif fmt == "html":
                ext = "html"
            else:
                ext = fmt
            
            target_path = run_dir / f"complete_report.{ext}"
            
            with tempfile.NamedTemporaryFile(
                mode='w', encoding='utf-8', 
                dir=run_dir, delete=False, suffix=f'.{ext}'
            ) as tmp:
                tmp.write(content)
                tmp_path = Path(tmp.name)
            
            if target_path.exists():
                target_path.unlink()
            tmp_path.rename(target_path)
            generated_files.append(str(target_path))
            print(f"[DEBUG] Saved report to: {target_path}")
        
        return generated_files

 
    def analyze(self, ctx: "AnalystContext") -> RoleOutput:
        """完整流程：LLM 决策 -> 内部 LangGraph 编排报告生成"""
        # 1. 准备 LLM 上下文
        prompt_ctx = self.prepare_context(ctx)

        prompt_ctx["output_language"] = ctx.lang
        prompt_ctx["ticker"] = ctx.ticker

        # 2. 渲染提示词
        from tradingagents.prompt.renderer import PromptRenderer
        renderer = ctx.shared_state.get("prompt_renderer") or PromptRenderer(ctx.recipe.template_dir if hasattr(ctx.recipe, 'template_dir') else "templates")
        prompt_text = renderer.render(self.template, prompt_ctx)

        # 3. 调用 LLM
        llm_client = ctx.shared_state.get("llm_client")
        if not llm_client:
            raise RuntimeError("LLM client not found in shared_state")

        raw_response = llm_client.invoke(prompt_text, ctx.model_config)

        # 4. 解析 LLM 输出
        decision = self.parse_output(raw_response)

        # 报告生成由独立的 ReportGenerator 节点处理，PM 只返回决策数据
        return decision

ProjectManager = ProjectManager