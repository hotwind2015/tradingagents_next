"""ReportRole - 报告生成特殊角色

作为 LangGraph 节点，消费证据和分析师输出，生成专业投资报告
"""

from __future__ import annotations

from typing import Any, Dict, List
from dataclasses import dataclass
from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.report.langgraph_generator import LangGraphReportGenerator


@dataclass
class ReportConfig:
    """报告生成配置"""
    preset: str = "default"
    template_dir: str = "templates/report/default"
    output_formats: List[str] = None
    model_config: Dict = None
    verbose: bool = False
    include_adjustment_log: bool = True
    
    def __post_init__(self):
        if self.output_formats is None:
            self.output_formats = ["md", "html"]
        if self.model_config is None:
            self.model_config = {}


class ReportGenerator(RoleBase):
    """报告生成角色 - 像其他分析师一样消费上下文，产出报告文件"""
    
    role_id = "report_generator"
    consumes = []  # 消费所有分析师输出 + 证据
    # 真实 Reporter 提示词由 LangGraphReportGenerator 按 preset 渲染并持久化。
    manages_own_prompt = True
    template = "report/default/report_spec.yaml"
    
    def __init__(self, config: ReportConfig = None):
        self.config = config or ReportConfig()
        self.langgraph_generator = None  # 延迟初始化，需要 llm_client
    
    def configure(self, args: Dict[str, Any]) -> None:
        """从 recipe.args 配置"""
        if "preset" in args:
            self.config.preset = args["preset"]
        if "template_dir" in args:
            self.config.template_dir = args["template_dir"]
        if "output_formats" in args:
            self.config.output_formats = args["output_formats"]
        if "model_config" in args:
            self.config.model_config = args["model_config"]
        if "verbose" in args:
            verbose = args["verbose"]
            if isinstance(verbose, str):
                verbose = verbose.lower() in ("true", "1", "yes", "on")
            if not isinstance(verbose, bool):
                raise ValueError("report_generator.args.verbose must be a boolean")
            self.config.verbose = verbose
        if "include_adjustment_log" in args:
            include_log = args["include_adjustment_log"]
            if isinstance(include_log, str):
                include_log = include_log.lower() in ("true", "1", "yes", "on")
            if not isinstance(include_log, bool):
                raise ValueError(
                    "report_generator.args.include_adjustment_log must be a boolean"
                )
            self.config.include_adjustment_log = include_log
    
    def prepare_context(self, ctx: "AnalystContext") -> Dict[str, Any]:
        """准备上下文 - 不需要，LangGraph 直接用 ctx"""
        return {}
    
    def analyze(self, ctx: "AnalystContext") -> RoleOutput:
        """生成报告主入口"""
        llm_client = ctx.shared_state.get("llm_client")
        chat_model = ctx.shared_state.get("langchain_llm")
        if llm_client is None and chat_model is None:
            raise RuntimeError(
                "Neither 'llm_client' nor 'langchain_llm' was found in shared_state"
            )
        
        run_dir = getattr(ctx, 'run_dir', None)
        if not run_dir:
            from pathlib import Path
            run_dir = Path.cwd() / "runs" / getattr(ctx, 'run_id', 'unknown')
        
        model_config = {
            **(getattr(ctx, "model_config", {}) or {}),
            **self.config.model_config,
        }
        if self.langgraph_generator is None:
            self.langgraph_generator = LangGraphReportGenerator(
                llm_client=llm_client,
                model_config=model_config,
                template_dir=self.config.template_dir,
                chat_model=chat_model,
            )
        
        lang = getattr(ctx, 'lang', 'zh-CN')
        result = self.langgraph_generator.generate(
            ctx=ctx,
            pm_decision=ctx.prior_outputs.get("project_manager"),
            lang=lang,
            preset=self.config.preset,
            reporter_config={"verbose": self.config.verbose},
        )
        
        draft_report = result.get("draft_report", "")
        if not draft_report.strip():
            raise RuntimeError("Report generator completed without a draft report")

        return RoleOutput(
            role_id=self.role_id,
            narrative=f"报告草稿已生成，等待 PM 审核: {result.get('draft_path', '')}",
            fields={
                "draft_report": draft_report,
                "draft_path": result.get("draft_path", ""),
                "validation_errors": result.get("validation_errors", []),
                "required_sections": result.get("required_sections", []),
                "preset": result.get("preset", self.config.preset),
                "include_adjustment_log": self.config.include_adjustment_log,
                "report_metadata": result.get("metadata", {}),
                "sections": list(result.get("sections", {}).keys()),
                "generated_files": [],
            },
            cited_evidence=[],
        )
    
    def parse_output(self, raw_response: str) -> RoleOutput:
        """不直接用 LLM，由 LangGraph 内部处理"""
        return RoleOutput(role_id=self.role_id, narrative=raw_response)