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
        spec_path = self.template_dir / "report_spec.yaml"
        # 转为绝对路径
        spec_path = spec_path.resolve()
        if not spec_path.exists():
            # 回退到默认
            spec_path = Path("templates") / "report" / "shared" / "professional" / "report_spec.yaml"
            spec_path = spec_path.resolve()
            
        with open(spec_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
            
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
        
        return ReportSpec(
            name=data.get("name", preset),
            description=data.get("description", ""),
            sections=sections,
            global_prompt=data.get("global_prompt", ""),
            i18n_namespace=data.get("i18n_namespace", "report"),
        )
    
    def generate_section(self, section: SectionSpec, context: dict) -> str:
        """生成单个章节"""
        from tradingagents.prompt.renderer import PromptRenderer
        
        # 渲染 section prompt
        renderer = PromptRenderer(str(self.template_dir))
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