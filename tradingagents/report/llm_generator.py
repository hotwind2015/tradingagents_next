"""LLM 报告生成器 - 用大模型生成报告各章节"""

from __future__ import annotations

import yaml
from pathlib import Path
from typing import Any, Optional
from dataclasses import dataclass, field
from tradingagents.utils import get_i18n


@dataclass
class SectionSpec:
    """章节规格定义"""
    id: str
    title: str
    prompt_template: str           # Jinja2 模板，渲染后作为 LLM prompt
    required_evidence: list[str]   # 需要的证据类型
    order: int = 0
    output_format: str = "markdown"  # markdown | html | json


@dataclass
class ReportSpec:
    """报告规格完整定义"""
    name: str
    description: str
    sections: list[SectionSpec]
    global_prompt: str = ""        # 全局系统提示词
    i18n_namespace: str = "report"
    reporter_prompts: dict[str, str] = field(default_factory=dict)
    max_tool_rounds: int = 2
    max_report_revisions: int = 1
    required_sections: list[str] = field(default_factory=list)


class LLMReportGenerator:
    """LLM 驱动的报告生成器"""
    
    def __init__(self, llm_client, model_config: dict, template_dir: str):
        self.llm_client = llm_client
        self.model_config = model_config
        self.template_dir = Path(template_dir)
        self.i18n = get_i18n()
        
    def load_spec(self, preset: str) -> ReportSpec:
        """加载报告规格"""
        # template_dir 已经是完整路径如 report/us/professional
        spec_path = (self.template_dir / "report_spec.yaml").resolve()
        if not spec_path.exists():
            spec_path = self._default_spec_path()
            
        with open(spec_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if not isinstance(data, dict):
            raise ValueError(f"Report spec must be a YAML mapping: {spec_path}")

        reporter_config = data.get("reporter")
        if reporter_config is None and spec_path != self._default_spec_path():
            with self._default_spec_path().open(encoding="utf-8") as f:
                default_data = yaml.safe_load(f)
            if not isinstance(default_data, dict):
                raise ValueError(
                    f"Default report spec must be a YAML mapping: "
                    f"{self._default_spec_path()}"
                )
            reporter_config = default_data.get("reporter")
        if not isinstance(reporter_config, dict):
            raise ValueError(
                f"Report spec must define a reporter mapping: {spec_path}"
            )
        prompts = reporter_config.get("prompts")
        required_prompts = ("system", "user", "forced_final")
        if not isinstance(prompts, dict):
            raise ValueError(
                f"reporter.prompts must be a mapping: {spec_path}"
            )
        missing_prompts = set(required_prompts) - prompts.keys()
        if missing_prompts:
            raise ValueError(
                f"reporter.prompts is missing {sorted(missing_prompts)}: {spec_path}"
            )
        if any(
            not isinstance(prompts[key], str) or not prompts[key].strip()
            for key in required_prompts
        ):
            raise ValueError(
                f"reporter.prompts values must be non-empty strings: {spec_path}"
            )

        max_tool_rounds = reporter_config.get("max_tool_rounds", 2)
        max_report_revisions = reporter_config.get("max_report_revisions", 1)
        for key, value in (
            ("max_tool_rounds", max_tool_rounds),
            ("max_report_revisions", max_report_revisions),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(
                    f"reporter.{key} must be a non-negative integer: {spec_path}"
                )
        if max_report_revisions > 1:
            raise ValueError(
                f"reporter.max_report_revisions cannot exceed 1: {spec_path}"
            )
            
        sections = [
            SectionSpec(
                id=s["id"],
                title=s["title"],
                prompt_template=s["prompt_template"],
                required_evidence=s.get("required_evidence", []),
                order=s.get("order", 0),
                output_format=s.get("output_format", "markdown"),
            )
            for s in data.get("sections", [])
        ]
        sections.sort(key=lambda x: x.order)

        required_sections = reporter_config.get("required_sections")
        if required_sections is None:
            required_sections = [section.title for section in sections]
        elif not isinstance(required_sections, list) or any(
            not isinstance(title, str) or not title.strip()
            for title in required_sections
        ):
            raise ValueError(
                f"reporter.required_sections must be a list of non-empty strings: "
                f"{spec_path}"
            )
        else:
            required_sections = [title.strip() for title in required_sections]
        
        return ReportSpec(
            name=data.get("name", preset),
            description=data.get("description", ""),
            sections=sections,
            global_prompt=data.get("global_prompt", ""),
            i18n_namespace=data.get("i18n_namespace", "report"),
            reporter_prompts={
                key: prompts[key]
                for key in (*required_prompts, "revision")
                if isinstance(prompts.get(key), str) and prompts[key].strip()
            },
            max_tool_rounds=max_tool_rounds,
            max_report_revisions=max_report_revisions,
            required_sections=required_sections,
        )

    @staticmethod
    def _default_spec_path() -> Path:
        return (
            Path(__file__).resolve().parents[2]
            / "templates"
            / "report"
            / "us"
            / "professional"
            / "report_spec.yaml"
        )
    
    def generate_section(self, section: SectionSpec, context: dict) -> str:
        """生成单个章节"""
        from tradingagents.prompt.renderer import PromptRenderer
        
        # 渲染 section prompt
        renderer = PromptRenderer(self.template_dir)
        prompt_text = renderer.render_string(section.prompt_template, context)
        
        # 组装完整 prompt
        system_prompt = self._build_system_prompt(section)
        full_prompt = f"{system_prompt}\n\n{prompt_text}"
        
        # 调用 LLM
        response = self.llm_client.invoke(full_prompt, self.model_config)
        return response.strip()
    
    def _build_system_prompt(self, section: SectionSpec) -> str:
        """构建系统提示词"""
        base = self.i18n.t(f"{section.i18n_namespace}.system_prompt", default="")
        if not base:
            base = "你是专业的投资研究报告撰写专家。请根据提供的结构化数据和分析师观点，撰写专业、客观、有深度的报告章节。"
        return base
    
    def generate_report(self, ctx, pm_decision, evidence_data: dict, 
                        analyst_outputs: dict, lang: str, 
                        preset: str = "us-professional") -> dict:
        """生成完整报告"""
        if lang:
            from tradingagents.utils import set_i18n
            set_i18n(lang)
            
        spec = self.load_spec(preset)
        
        # 构建上下文
        context = self._build_context(ctx, pm_decision, evidence_data, analyst_outputs)
        
        # 逐节生成
        sections_output = {}
        for section in spec.sections:
            # 筛选该章节需要的证据
            section_context = context.copy()
            section_context["section"] = section
            section_context["evidence"] = self._filter_evidence(evidence_data, section.required_evidence)
            
            content = self.generate_section(section, section_context)
            sections_output[section.id] = {
                "title": section.title,
                "content": content,
                "order": section.order,
            }
            
        # 组装最终报告
        return self._assemble_report(sections_output, spec, context)
    
    def _build_context(self, ctx, pm_decision, evidence_data: dict, analyst_outputs: dict) -> dict:
        """构建通用上下文"""
        return {
            "ticker": ctx.ticker,
            "run_time": getattr(ctx, 'run_time', None) or 
                       __import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            "i18n": self.i18n,
            "pm_decision": pm_decision,
            "analyst_outputs": analyst_outputs,
            "evidence_data": evidence_data,
            "compiled_sections": pm_decision.fields.get("compiled_sections", {}) if hasattr(pm_decision, 'fields') else {},
        }
    
    def _filter_evidence(self, evidence_data: dict, required_types: list[str]) -> dict:
        """筛选章节需要的证据"""
        if not required_types:
            return evidence_data
        return {k: v for k, v in evidence_data.items() if k in required_types}
    
    def _assemble_report(self, sections_output: dict, spec: ReportSpec, context: dict) -> dict:
        """组装最终报告"""
        # 生成目录
        toc = "\n".join([
            f"- [{s['title']}](#{s['title'].lower().replace(' ', '-')})"
            for s in sorted(sections_output.values(), key=lambda x: x['order'])
        ])
        
        # 生成正文
        body_parts = []
        for section_id in sorted(sections_output.keys(), key=lambda k: sections_output[k]['order']):
            s = sections_output[section_id]
            body_parts.append(f"## {s['title']}\n\n{s['content']}")
            
        full_markdown = f"# {context['ticker']} 投资分析报告\n\n{toc}\n\n" + "\n\n".join(body_parts)
        
        return {
            "content": {
                "markdown": full_markdown,
            },
            "sections": sections_output,
            "metadata": {
                "ticker": context["ticker"],
                "generated_at": context["run_time"],
                "preset": spec.name,
            }
        }