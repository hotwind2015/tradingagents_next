from __future__ import annotations

from datetime import datetime
from typing import Any, TYPE_CHECKING, TypedDict

from langgraph.graph import END, START, StateGraph
from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.utils.json_parser import extract_json
from tradingagents.utils import get_i18n

if TYPE_CHECKING:
    from tradingagents.run.context import AnalystContext


class ProjectManagerWorkflowState(TypedDict, total=False):
    decision: RoleOutput | None


class ProjectManager(RoleBase):
    role_id = "project_manager"
    consumes = []  # 空 = 默认消费所有 analyst 的输出
    template = "project_manager.j2"

    def __init__(self):
        self.args: dict[str, Any] = {}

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

    def run_reporters(self, ctx: "AnalystContext") -> list[RoleOutput]:
        """Run configured reporters through the injected role runner."""
        reporter_specs = ctx.shared_state.get("reporter_specs")
        if reporter_specs is None:
            reporter_specs = []
            for reporter_id in ctx.recipe.team.report_generator:
                reporter_spec = ctx.recipe.roles.get(reporter_id)
                if reporter_spec is None:
                    raise ValueError(
                        f"Configured reporter role {reporter_id!r} is not defined"
                    )
                reporter_specs.append(reporter_spec)
        if not reporter_specs:
            return []

        role_runner = ctx.shared_state.get("role_runner")
        if not callable(getattr(role_runner, "run", None)):
            raise RuntimeError("Reporter runner is not available in the PM context")

        state = ctx.shared_state.get("role_execution_state")
        return [
            role_runner.run(reporter_spec, ctx, state=state)
            for reporter_spec in reporter_specs
        ]

    def run_team(
        self,
        ctx: "AnalystContext",
        cached_decision: RoleOutput | None = None,
    ) -> RoleOutput:
        """Run the bounded Team workflow with LangGraph and RoleRunner nodes."""
        analyst_specs = self._ordered_analyst_specs(ctx.recipe)
        role_runner = ctx.shared_state.get("role_runner")
        if analyst_specs and not callable(getattr(role_runner, "run", None)):
            raise RuntimeError("Role runner is not available in the PM context")
        state = ctx.shared_state.get("role_execution_state")

        workflow = StateGraph(ProjectManagerWorkflowState)

        for index, analyst_spec in enumerate(analyst_specs):
            node_name = f"analyst_{index}"

            def run_analyst(
                workflow_state: ProjectManagerWorkflowState,
                spec=analyst_spec,
            ) -> dict:
                role_runner.run(spec, ctx, state=state)
                return {}

            workflow.add_node(node_name, run_analyst)
            if index == 0:
                workflow.add_edge(START, node_name)
            else:
                workflow.add_edge(f"analyst_{index - 1}", node_name)

        def make_pm_decision(
            workflow_state: ProjectManagerWorkflowState,
        ) -> dict:
            decision = workflow_state.get("decision")
            if decision is None:
                persist_prompt = getattr(role_runner, "persist_prompt", None)
                if callable(persist_prompt):
                    persist_prompt(self, ctx)
                decision = self.analyze(ctx)
                persist_output = ctx.shared_state.get("role_output_persister")
                if not callable(persist_output):
                    raise RuntimeError(
                        "Role output persister is not available in PM context"
                    )
                persist_output(self.role_id, decision)

            ctx.prior_outputs[self.role_id] = decision
            return {"decision": decision}

        def run_reporters(
            workflow_state: ProjectManagerWorkflowState,
        ) -> dict:
            self.run_reporters(ctx)
            return {}

        workflow.add_node("pm_decision", make_pm_decision)
        workflow.add_node("reporters", run_reporters)
        if analyst_specs:
            workflow.add_edge(f"analyst_{len(analyst_specs) - 1}", "pm_decision")
        else:
            workflow.add_edge(START, "pm_decision")
        workflow.add_edge("pm_decision", "reporters")
        workflow.add_edge("reporters", END)

        final_state = workflow.compile().invoke({"decision": cached_decision})
        return final_state["decision"]

    @staticmethod
    def _ordered_analyst_specs(recipe) -> list[Any]:
        """Order configured analysts by their produces/consumes dependencies."""
        analyst_ids = list(getattr(recipe.team, "analysts", []))
        if len(analyst_ids) != len(set(analyst_ids)):
            raise ValueError("Duplicate analyst role IDs in team.analysts")

        specs = {}
        for role_id in analyst_ids:
            spec = recipe.roles.get(role_id)
            if spec is None:
                raise ValueError(f"Configured analyst role {role_id!r} is not defined")
            specs[role_id] = spec

        producers: dict[str, list[str]] = {}
        for role_id in analyst_ids:
            for evidence_type in specs[role_id].produces:
                producers.setdefault(evidence_type, []).append(role_id)

        dependencies = {role_id: set() for role_id in analyst_ids}
        for role_id in analyst_ids:
            for evidence_type in specs[role_id].consumes:
                dependencies[role_id].update(producers.get(evidence_type, []))
            dependencies[role_id].discard(role_id)

        ordered_ids = []
        executed = set()
        while len(executed) < len(analyst_ids):
            progressed = False
            for role_id in analyst_ids:
                if role_id in executed or not dependencies[role_id] <= executed:
                    continue
                ordered_ids.append(role_id)
                executed.add(role_id)
                progressed = True
            if not progressed:
                unresolved = [
                    role_id for role_id in analyst_ids if role_id not in executed
                ]
                raise RuntimeError(
                    f"Analyst dependency cycle detected: {unresolved}"
                )
        return [specs[role_id] for role_id in ordered_ids]

    def analyze(self, ctx: "AnalystContext") -> RoleOutput:
        """Analyze completed role outputs and return the PM decision."""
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

        return decision

ProjectManager = ProjectManager