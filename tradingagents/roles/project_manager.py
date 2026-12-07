"""项目经理角色：编排分析师、审核报告草稿并落盘最终报告。"""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from datetime import datetime
from pathlib import Path
from typing import Any, TYPE_CHECKING, TypedDict

import yaml
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import END, START, StateGraph

from tradingagents.evidence.context.tools import create_evidence_tools
from tradingagents.evidence.data_feedback import (
    aggregate_data_feedback,
    write_data_feedback,
)
from tradingagents.report.citations import collect_citation_records
from tradingagents.report.output import save_report_files, write_review_metadata
from tradingagents.report.validation import (
    ReportValidationError,
    apply_section_patches,
    validate_report,
)
from tradingagents.models.recipe import AnalystOrchestrationConfig, RoleSpec
from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.roles.langchain_base import (
    LangChainAnalystMixin,
    _escape_langchain_template,
)
from tradingagents.utils import get_i18n
from tradingagents.utils.json_parser import extract_json

if TYPE_CHECKING:
    from tradingagents.run.analyst_context import AnalystContext

logger = logging.getLogger(__name__)

_VERDICTS = {"approved", "needs_revision"}
_BIASES = {"positive", "neutral", "cautious"}
_CONFIDENCE_LEVELS = {"low", "medium", "high"}
_SEVERITIES = {"high", "medium", "low"}
_CATEGORIES = {
    "trading_advice",
    "citation",
    "evidence",
    "consistency",
    "missing_data",
    "structure",
}


def _resolve_reporter_specs(
    recipe,
    i18n,
    pm_args: dict[str, Any] | None = None,
) -> list[RoleSpec]:
    """Resolve configured reporters from the team or a single PM inline config."""
    reporter_specs = []
    seen_reporters = set()
    for reporter_id in recipe.team.report_generator:
        if reporter_id in seen_reporters:
            raise ValueError(
                i18n.t("run.duplicate_reporter_role", role_id=reporter_id)
            )
        seen_reporters.add(reporter_id)
        reporter_spec = recipe.roles.get(reporter_id)
        if reporter_spec is None:
            raise ValueError(
                i18n.t("run.reporter_role_not_found", role_id=reporter_id)
            )
        reporter_specs.append(reporter_spec)
    if reporter_specs:
        return reporter_specs

    if pm_args is None:
        project_manager = recipe.roles.get(recipe.team.project_manager)
        pm_args = project_manager.args if project_manager is not None else {}
    reporter_configs = (
        pm_args.get("reporters")
        or pm_args.get("reporter")
        or []
    )
    if isinstance(reporter_configs, dict):
        reporter_configs = [reporter_configs]
    if not reporter_configs:
        return []
    if not isinstance(reporter_configs, list) or len(reporter_configs) != 1:
        raise ValueError(i18n.t("run.multiple_inline_reporters_unsupported"))

    reporter_config = reporter_configs[0]
    if not isinstance(reporter_config, dict):
        raise ValueError(i18n.t("run.inline_reporter_config_invalid"))

    reporter_id = reporter_config.get("role_id", "report_generator")
    reporter_spec = recipe.roles.get(reporter_id)
    reporter_args = {
        key: value
        for key, value in reporter_config.items()
        if key not in {"role_id", "model_tier"}
    }
    if reporter_spec is None:
        reporter_spec = RoleSpec(
            role_id=reporter_id,
            display_name_key="report.sections.report_generator",
            consumes=[],
            produces=["report_files"],
            template="report/us/simple/report_spec.yaml",
            model_tier=reporter_config.get("model_tier", "deep"),
            args=reporter_args,
        )
    else:
        reporter_spec = RoleSpec.model_validate(
            {
                **reporter_spec.model_dump(),
                "args": {**reporter_spec.args, **reporter_args},
                "model_tier": reporter_config.get(
                    "model_tier",
                    reporter_spec.model_tier,
                ),
            }
        )
    return [reporter_spec]


class ProjectManagerWorkflowState(TypedDict, total=False):
    review: RoleOutput | None
    final_report: RoleOutput | None


class ProjectManager(RoleBase):
    """PM 负责团队编排与报告审核，不再输出投资评级或交易决策。"""

    role_id = "project_manager"
    consumes = []  # 空 = 默认消费所有 analyst 的输出
    produces = {"final_report"}
    template = "review/pm_review_spec.yaml"
    verbose = False

    def __init__(self):
        self.args: dict[str, Any] = {}
        self.orchestration = AnalystOrchestrationConfig()

    def configure(self, args: dict[str, Any]) -> None:
        """接收 recipe.args 配置。"""
        self.args = args or {}
        verbose = self.args.get("verbose", False)
        if isinstance(verbose, str):
            verbose = verbose.lower() in ("true", "1", "yes", "on")
        if not isinstance(verbose, bool):
            raise ValueError("project_manager.args.verbose must be a boolean")
        self.verbose = verbose
        self.orchestration = AnalystOrchestrationConfig.model_validate(
            self.args.get("orchestration") or {}
        )

    def prepare_context(self, ctx: "AnalystContext") -> dict[str, Any]:
        """准备审核上下文；草稿和校验错误由 review_report 注入。"""
        return {
            "ticker": ctx.ticker,
            "run_id": ctx.run_id,
            "output_language": self._output_language(ctx),
            "current_date": datetime.now().strftime("%Y-%m-%d"),
            "analyst_outputs": self._analyst_payload(ctx),
            "evidence_index": self._evidence_index(ctx),
            "validation_errors": [],
            "allowed_evidence_ids": sorted(ctx.evidence.evidence_ids),
            "draft_report": "",
            "data_feedback": ctx.shared_state.get("data_feedback")
            or {"summary": {}, "items": []},
        }

    def review_report(
        self,
        ctx: "AnalystContext",
        draft_report: str,
        validation_errors: list[str] | None = None,
    ) -> RoleOutput:
        """使用 YAML + Jinja2 审核 spec 对报告草稿做一次有界语义审核。"""
        if not isinstance(draft_report, str) or not draft_report.strip():
            raise ValueError("PM review requires a non-empty report draft")

        renderer = ctx.shared_state.get("prompt_renderer")
        if renderer is None:
            raise RuntimeError(
                "Missing 'prompt_renderer' in AnalystContext.shared_state"
            )

        prompt_ctx = self.prepare_context(ctx)
        prompt_ctx["draft_report"] = draft_report
        prompt_ctx["validation_errors"] = list(validation_errors or [])

        renderer.validate_variables(self.template, set(prompt_ctx.keys()))
        rendered = renderer.render(self.template, prompt_ctx)
        spec = yaml.safe_load(rendered)
        if not isinstance(spec, dict):
            raise ValueError("PM review spec must be a YAML mapping")
        prompts = spec.get("prompts")
        if not isinstance(prompts, dict):
            raise ValueError("PM review spec is missing prompts")
        system_prompt = prompts.get("system")
        user_prompt = prompts.get("user")
        forced_final_prompt = prompts.get("forced_final")
        output_repair_prompt = prompts.get("output_repair")
        if not all(
            isinstance(value, str) and value.strip()
            for value in (
                system_prompt,
                user_prompt,
                forced_final_prompt,
                output_repair_prompt,
            )
        ):
            raise ValueError(
                "PM review spec must define non-empty system, user, "
                "forced_final, and output_repair messages"
            )

        max_tool_rounds = spec.get("max_tool_rounds", 1)
        if (
            isinstance(max_tool_rounds, bool)
            or not isinstance(max_tool_rounds, int)
            or max_tool_rounds < 0
        ):
            raise ValueError("PM review max_tool_rounds must be a non-negative integer")
        max_output_repairs = spec.get("max_output_repairs", 1)
        if isinstance(max_output_repairs, bool) or max_output_repairs not in {0, 1}:
            raise ValueError("PM review max_output_repairs must be 0 or 1")

        self._persist_review_prompt(ctx, system_prompt, user_prompt)

        prompt = ChatPromptTemplate.from_messages(
            [
                ("system", _escape_langchain_template(system_prompt)),
                ("human", _escape_langchain_template(user_prompt)),
            ]
        )
        messages = prompt.format_messages()

        tools = create_evidence_tools(
            evidence_view=ctx.evidence,
            run_dir=str(ctx.run_dir),
            pm_decision=None,
            analyst_outputs=ctx.prior_outputs,
            include_analysis_outputs=True,
        )
        llm = ctx.shared_state.get("langchain_llm")
        if llm is None:
            raise RuntimeError(
                "Missing 'langchain_llm' in AnalystContext.shared_state"
            )

        response_text = LangChainAnalystMixin._invoke_with_tools(
            llm=llm,
            tools=tools,
            messages=messages,
            max_tool_rounds=max_tool_rounds,
            forced_final_prompt=forced_final_prompt,
            verbose=self.verbose,
            role_id=self.role_id,
        )
        try:
            review = self.parse_review_output(response_text)
        except ValueError as validation_error:
            if max_output_repairs == 0:
                raise
            logger.warning(
                "%s[OUTPUT] review failed validation; attempting one bounded "
                "format repair: %s",
                self.role_id.upper(),
                validation_error,
            )
            repaired = LangChainAnalystMixin._repair_output(
                llm=llm,
                repair_prompt=output_repair_prompt,
                response_text=response_text,
                validation_error=str(validation_error),
                verbose=self.verbose,
                role_id=self.role_id,
            )
            review = self.parse_review_output(repaired)

        valid_ids = set(ctx.evidence.evidence_ids)
        invalid = sorted(set(review.cited_evidence) - valid_ids)
        if invalid:
            raise ValueError(
                "PM review cited unknown evidence IDs: " + ", ".join(invalid)
            )

        review.fields["forbidden_terms"] = spec.get("forbidden_terms", {})
        review.fields["disclosure_groups"] = spec.get("disclosure_groups", [])
        return review

    def parse_review_output(self, raw_response: str) -> RoleOutput:
        data = extract_json(raw_response)
        if not isinstance(data, dict):
            raise ValueError("PM review response did not contain a valid JSON object")

        verdict = data.get("verdict")
        if verdict not in _VERDICTS:
            raise ValueError("PM review verdict must be approved or needs_revision")

        analytical_bias = data.get("analytical_bias")
        if analytical_bias not in _BIASES:
            raise ValueError(
                "PM review analytical_bias must be positive, neutral, or cautious"
            )
        confidence = data.get("confidence")
        if confidence not in _CONFIDENCE_LEVELS:
            raise ValueError("PM review confidence must be low, medium, or high")

        issues_raw = data.get("issues", [])
        if not isinstance(issues_raw, list):
            raise ValueError("PM review issues must be a list")
        issues = []
        for item in issues_raw:
            if not isinstance(item, dict):
                raise ValueError("PM review issues entries must be objects")
            severity = item.get("severity", "medium")
            if severity not in _SEVERITIES:
                raise ValueError("PM review issue severity must be high, medium, or low")
            category = item.get("category", "evidence")
            if category not in _CATEGORIES:
                raise ValueError(
                    "PM review issue category must be trading_advice, citation, "
                    "evidence, consistency, missing_data, or structure"
                )
            problem = item.get("problem")
            if not isinstance(problem, str) or not problem.strip():
                raise ValueError("PM review issue is missing a problem description")
            issues.append(
                {
                    "severity": severity,
                    "category": category,
                    "location": str(item.get("location", "")),
                    "problem": problem.strip(),
                    "required_fix": str(item.get("required_fix", "")).strip(),
                }
            )

        patches_raw = data.get("section_patches", [])
        if not isinstance(patches_raw, list):
            raise ValueError("PM review section_patches must be a list")
        patches = []
        for item in patches_raw:
            if not isinstance(item, dict):
                raise ValueError("PM review section_patches entries must be objects")
            section = item.get("section")
            replacement = item.get("replacement_markdown")
            if not isinstance(section, str) or not section.strip():
                raise ValueError("PM review section patch is missing a section title")
            if not isinstance(replacement, str) or not replacement.strip():
                raise ValueError(
                    f"PM review section patch for {section!r} is empty"
                )
            patches.append(
                {
                    "section": section.strip(),
                    "replacement_markdown": replacement,
                }
            )

        if verdict == "needs_revision" and not issues:
            raise ValueError("PM review needs_revision requires at least one issue")
        if verdict == "approved" and any(
            issue["severity"] == "high" for issue in issues
        ):
            raise ValueError("PM review cannot approve with unresolved high-severity issues")

        cited_evidence = data.get("cited_evidence", [])
        if not isinstance(cited_evidence, list):
            raise ValueError("PM review cited_evidence must be a list")
        data_gaps = data.get("data_gaps", [])
        if not isinstance(data_gaps, list):
            raise ValueError("PM review data_gaps must be a list")
        review_summary = data.get("review_summary")
        if not isinstance(review_summary, str) or not review_summary.strip():
            raise ValueError("PM review is missing a review_summary")

        return RoleOutput(
            role_id=self.role_id,
            stance=analytical_bias,
            fields={
                "verdict": verdict,
                "issues": issues,
                "analytical_bias": analytical_bias,
                "confidence": confidence,
                "section_patches": patches,
                "data_gaps": data_gaps,
                "review_summary": review_summary.strip(),
            },
            narrative=review_summary.strip(),
            cited_evidence=[str(item) for item in cited_evidence],
        )

    def parse_output(self, raw_response: str) -> RoleOutput:
        """兼容 AnalystRole 协议；PM 的实际输出是审核结果。"""
        return self.parse_review_output(raw_response)

    def _load_review_rules(
        self,
        ctx: "AnalystContext",
        draft_report: str,
    ) -> tuple[dict[str, Any], list[Any]] | None:
        """Load current forbidden terms/disclosures from the review spec.

        Resume may reuse a cached review produced with an older spec, so
        finalize refreshes these deterministic rules from the active template.
        """
        renderer = ctx.shared_state.get("prompt_renderer")
        if renderer is None:
            return None
        prompt_ctx = self.prepare_context(ctx)
        prompt_ctx["draft_report"] = draft_report
        prompt_ctx["validation_errors"] = []
        rendered = renderer.render(self.template, prompt_ctx)
        spec = yaml.safe_load(rendered)
        if not isinstance(spec, dict):
            return None
        return (
            spec.get("forbidden_terms", {}),
            spec.get("disclosure_groups", []),
        )

    def _validation_errors_for_review(
        self,
        ctx: "AnalystContext",
        draft_output: RoleOutput,
        draft_report: str,
    ) -> list[str]:
        """Combine reporter validation with current deterministic review rules."""
        errors = list(draft_output.fields.get("validation_errors", []) or [])
        rules = self._load_review_rules(ctx, draft_report)
        if rules is not None:
            forbidden_terms, disclosure_groups = rules
            errors.extend(
                validate_report(
                    draft_report,
                    required_sections=draft_output.fields.get(
                        "required_sections", []
                    ),
                    evidence_ids=ctx.evidence.evidence_ids,
                    forbidden_terms=forbidden_terms,
                    disclosure_groups=disclosure_groups,
                )
            )
        ordered: list[str] = []
        seen: set[str] = set()
        for error in errors:
            if error not in seen:
                seen.add(error)
                ordered.append(error)
        return ordered

    def finalize_report(
        self,
        ctx: "AnalystContext",
        draft_report: str,
        review: RoleOutput,
    ) -> RoleOutput:
        """应用 PM 补丁、重新校验并写入最终报告。"""
        draft_output = self._find_reporter_output(ctx)
        required_sections = draft_output.fields.get("required_sections", [])
        current_rules = self._load_review_rules(ctx, draft_report)
        if current_rules is None:
            forbidden_terms = review.fields.get("forbidden_terms")
            disclosure_groups = review.fields.get("disclosure_groups")
        else:
            forbidden_terms, disclosure_groups = current_rules
        review.fields["forbidden_terms"] = forbidden_terms
        review.fields["disclosure_groups"] = disclosure_groups
        patches = review.fields.get("section_patches", [])
        issues = review.fields.get("issues", [])

        final_report = apply_section_patches(draft_report, patches)
        errors = validate_report(
            final_report,
            required_sections=required_sections,
            evidence_ids=ctx.evidence.evidence_ids,
            forbidden_terms=forbidden_terms,
            disclosure_groups=disclosure_groups,
        )

        unresolved_high = [
            issue
            for issue in issues
            if issue.get("severity") == "high"
            and not self._issue_covered_by_patch(issue, patches)
        ]
        if unresolved_high:
            errors.append(
                "unresolved high-severity review issues: "
                + "; ".join(issue["problem"] for issue in unresolved_high)
            )

        preset = draft_output.fields.get("preset", "us-simple")
        metadata = {
            "verdict": review.fields.get("verdict"),
            "analytical_bias": review.fields.get("analytical_bias"),
            "confidence": review.fields.get("confidence"),
            "issues": issues,
            "section_patches_applied": len(patches),
            "data_gaps": review.fields.get("data_gaps", []),
            "review_summary": review.narrative,
            "cited_evidence": review.cited_evidence,
            "validation_errors": errors,
            "required_sections": required_sections,
            "generated_files": [],
        }

        if errors:
            metadata["status"] = "failed"
            metadata["review_path"] = write_review_metadata(
                ctx.run_dir, metadata
            )
            raise ReportValidationError(errors)

        generated_files = save_report_files(
            run_dir=ctx.run_dir,
            report_md=final_report,
            lang=ctx.lang,
            ticker=ctx.ticker,
            preset=preset,
        )
        if not generated_files:
            raise RuntimeError("PM finalize produced no report files")

        citations = collect_citation_records(
            review,
            [draft_output],
            set(ctx.evidence.evidence_ids),
            logger,
            get_i18n(),
        )
        metadata["citations"] = citations
        metadata["status"] = "passed"
        metadata["generated_files"] = generated_files
        metadata["review_path"] = write_review_metadata(ctx.run_dir, metadata)

        return RoleOutput(
            role_id=self.role_id,
            stance=str(review.fields.get("analytical_bias", "neutral")),
            fields={
                "verdict": review.fields.get("verdict"),
                "analytical_bias": review.fields.get("analytical_bias"),
                "confidence": review.fields.get("confidence"),
                "issues": issues,
                "data_gaps": review.fields.get("data_gaps", []),
                "review_summary": review.narrative,
                "generated_files": generated_files,
                "citations": citations,
                "report_metadata": metadata,
            },
            narrative=review.narrative,
            cited_evidence=review.cited_evidence,
        )

    def run_team(
        self,
        ctx: "AnalystContext",
        cached_decision: RoleOutput | None = None,
    ) -> RoleOutput:
        """运行 analysts -> reporters(draft) -> pm_review -> finalize。"""
        mode, max_parallel, respect_dependencies = self._execution_config()
        analyst_specs = self._ordered_analyst_specs(
            ctx.recipe,
            respect_dependencies,
        )
        role_runner = ctx.shared_state.get("role_runner")
        if analyst_specs and not callable(getattr(role_runner, "run", None)):
            raise RuntimeError("Role runner is not available in the PM context")
        state = ctx.shared_state.get("role_execution_state")
        if isinstance(state, dict):
            state.setdefault("lock", threading.RLock())

        plan = self.build_orchestration_plan(
            ctx.recipe,
            mode,
            max_parallel,
            respect_dependencies,
        )
        plan["run_id"] = getattr(ctx, "run_id", None)
        self._write_orchestration_plan(ctx, plan)
        i18n = get_i18n()
        logger.info(
            i18n.t(
                "run.orchestration_mode",
                mode=mode,
                max_parallel=max_parallel,
                respect_dependencies=respect_dependencies,
            )
        )
        batches_text, dependencies_text = self._orchestration_log_text(plan)
        if batches_text:
            logger.info(
                i18n.t("run.orchestration_batches", batches=batches_text)
            )
        if dependencies_text:
            logger.info(
                i18n.t(
                    "run.orchestration_dependencies",
                    dependencies=dependencies_text,
                )
            )

        cached_review = cached_decision
        if cached_review is not None and cached_review.fields.get("verdict") not in _VERDICTS:
            cached_review = None

        workflow = StateGraph(ProjectManagerWorkflowState)
        last_analyst_node: str | None = None

        if analyst_specs:
            if mode == "sequential":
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
                    last_analyst_node = node_name
            elif mode == "auto":
                levels = self._analyst_levels(
                    ctx.recipe,
                    respect_dependencies,
                )
                total_levels = len(levels)
                for index, level_specs in enumerate(levels):
                    node_name = f"analyst_batch_{index}"

                    def run_batch(
                        workflow_state: ProjectManagerWorkflowState,
                        specs=level_specs,
                        batch_index=index + 1,
                        batch_total=total_levels,
                    ) -> dict:
                        self._run_analyst_batch(
                            ctx,
                            specs,
                            max_parallel,
                            state,
                            batch_index,
                            batch_total,
                        )
                        return {}

                    workflow.add_node(node_name, run_batch)
                    if index == 0:
                        workflow.add_edge(START, node_name)
                    else:
                        workflow.add_edge(f"analyst_batch_{index - 1}", node_name)
                    last_analyst_node = node_name
            else:
                specs_by_id, analyst_ids, dependencies = self._analyst_graph(
                    ctx.recipe,
                    respect_dependencies,
                )
                parallel_specs = [specs_by_id[role_id] for role_id in analyst_ids]

                def run_parallel(
                    workflow_state: ProjectManagerWorkflowState,
                ) -> dict:
                    self._run_analysts_parallel(
                        ctx,
                        parallel_specs,
                        dependencies,
                        max_parallel,
                        state,
                    )
                    return {}

                workflow.add_node("analysts_parallel", run_parallel)
                workflow.add_edge(START, "analysts_parallel")
                last_analyst_node = "analysts_parallel"

        def run_reporters(
            workflow_state: ProjectManagerWorkflowState,
        ) -> dict:
            self.run_reporters(ctx)
            return {}

        def make_pm_review(
            workflow_state: ProjectManagerWorkflowState,
        ) -> dict:
            review = workflow_state.get("review")
            if review is None:
                if cached_review is not None:
                    review = cached_review
                else:
                    draft_output = self._find_reporter_output(ctx)
                    draft = draft_output.fields.get("draft_report", "")
                    if not draft:
                        raise RuntimeError(
                            "Reporter produced no draft report for PM review"
                        )
                    review = self.review_report(
                        ctx,
                        draft,
                        self._validation_errors_for_review(
                            ctx, draft_output, draft
                        ),
                    )
                    persist_output = ctx.shared_state.get(
                        "role_output_persister"
                    )
                    if callable(persist_output):
                        persist_output(self.role_id, review)
            ctx.prior_outputs[self.role_id] = review
            return {"review": review}

        def finalize(
            workflow_state: ProjectManagerWorkflowState,
        ) -> dict:
            review = workflow_state.get("review")
            if review is None:
                raise RuntimeError("PM review did not produce a review result")
            draft_output = self._find_reporter_output(ctx)
            draft = draft_output.fields.get("draft_report", "")
            if not draft:
                raise RuntimeError("Reporter produced no draft report for finalize")
            final_output = self.finalize_report(ctx, draft, review)
            ctx.prior_outputs[self.role_id] = final_output
            return {"final_report": final_output}

        workflow.add_node("reporters", run_reporters)
        workflow.add_node("pm_review", make_pm_review)
        workflow.add_node("finalize", finalize)

        if last_analyst_node is not None:
            workflow.add_edge(last_analyst_node, "reporters")
        else:
            workflow.add_edge(START, "reporters")
        workflow.add_edge("reporters", "pm_review")
        workflow.add_edge("pm_review", "finalize")
        workflow.add_edge("finalize", END)

        final_state = workflow.compile().invoke({"review": cached_review})
        return final_state["final_report"]

    def run_reporters(self, ctx: "AnalystContext") -> list[RoleOutput]:
        """Run configured reporters through the injected role runner."""
        self._build_data_feedback(ctx)
        reporter_specs = _resolve_reporter_specs(
            ctx.recipe,
            get_i18n(),
            self.args or None,
        )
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

    def _build_data_feedback(self, ctx: "AnalystContext") -> dict[str, Any]:
        """合并分析师数据诉求，写入 run 级反馈文件并注入后续角色。"""
        shared_state = getattr(ctx, "shared_state", None)
        if not isinstance(shared_state, dict):
            shared_state = {}
        existing = shared_state.get("data_feedback")
        if isinstance(existing, dict):
            return existing

        evidence = getattr(ctx, "evidence", None)
        evidence_items: list[Any] = []
        if evidence is not None:
            raw_items = getattr(evidence, "items", None)
            if isinstance(raw_items, list):
                evidence_items = raw_items
            else:
                to_prompt_items = getattr(evidence, "to_prompt_items", None)
                if callable(to_prompt_items):
                    evidence_items = to_prompt_items()
        feedback = aggregate_data_feedback(
            getattr(ctx, "prior_outputs", {}) or {},
            evidence_items,
            getattr(ctx, "run_id", "unknown"),
        )
        run_dir = getattr(ctx, "run_dir", None)
        path = write_data_feedback(run_dir, feedback) if run_dir else None
        shared_state["data_feedback"] = feedback
        ctx.shared_state = shared_state
        logger.info(
            get_i18n().t(
                "run.data_feedback_aggregated",
                count=feedback.get("summary", {}).get("total", 0),
                path=path or "-",
            )
        )
        return feedback

    def _execution_config(self) -> tuple[str, int, bool]:
        return (
            self.orchestration.analyst_mode,
            self.orchestration.max_parallel,
            self.orchestration.respect_dependencies,
        )

    @staticmethod
    def _analyst_graph(
        recipe,
        respect_dependencies: bool = True,
    ) -> tuple[dict[str, Any], list[str], dict[str, set[str]]]:
        analyst_ids = list(getattr(recipe.team, "analysts", []))
        if len(analyst_ids) != len(set(analyst_ids)):
            raise ValueError("Duplicate analyst role IDs in team.analysts")

        specs: dict[str, Any] = {}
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
        if respect_dependencies:
            for role_id in analyst_ids:
                for evidence_type in specs[role_id].consumes:
                    dependencies[role_id].update(producers.get(evidence_type, []))
                dependencies[role_id].discard(role_id)
        return specs, analyst_ids, dependencies

    @staticmethod
    def _topological_order(
        analyst_ids: list[str],
        dependencies: dict[str, set[str]],
    ) -> list[str]:
        ordered_ids: list[str] = []
        executed: set[str] = set()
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
        return ordered_ids

    @staticmethod
    def _ordered_analyst_specs(
        recipe,
        respect_dependencies: bool = True,
    ) -> list[Any]:
        """Order configured analysts by their produces/consumes dependencies."""
        specs, analyst_ids, dependencies = ProjectManager._analyst_graph(
            recipe,
            respect_dependencies,
        )
        ordered_ids = ProjectManager._topological_order(
            analyst_ids,
            dependencies,
        )
        return [specs[role_id] for role_id in ordered_ids]

    @staticmethod
    def _levels_from_graph(
        analyst_ids: list[str],
        dependencies: dict[str, set[str]],
    ) -> list[list[str]]:
        remaining = set(analyst_ids)
        completed: set[str] = set()
        levels: list[list[str]] = []
        while remaining:
            ready = [
                role_id
                for role_id in analyst_ids
                if role_id in remaining and dependencies[role_id] <= completed
            ]
            if not ready:
                raise RuntimeError(
                    f"Analyst dependency cycle detected: {sorted(remaining)}"
                )
            levels.append(ready)
            remaining.difference_update(ready)
            completed.update(ready)
        return levels

    @staticmethod
    def _analyst_levels(
        recipe,
        respect_dependencies: bool = True,
    ) -> list[list[Any]]:
        specs, analyst_ids, dependencies = ProjectManager._analyst_graph(
            recipe,
            respect_dependencies,
        )
        return [
            [specs[role_id] for role_id in level]
            for level in ProjectManager._levels_from_graph(
                analyst_ids,
                dependencies,
            )
        ]

    @staticmethod
    def build_orchestration_plan(
        recipe,
        mode: str = "sequential",
        max_parallel: int = 4,
        respect_dependencies: bool = True,
    ) -> dict[str, Any]:
        """构建可供 CLI、日志和 run 产物使用的编排计划。"""
        specs, analyst_ids, dependencies = ProjectManager._analyst_graph(
            recipe,
            respect_dependencies,
        )
        order = ProjectManager._topological_order(analyst_ids, dependencies)
        dependency_levels = ProjectManager._levels_from_graph(
            analyst_ids,
            dependencies,
        )
        initial_ready = dependency_levels[0] if dependency_levels else []
        return {
            "mode": mode,
            "max_parallel": max_parallel,
            "respect_dependencies": respect_dependencies,
            "analyst_order": order,
            "initial_ready": initial_ready,
            "dependency_levels": dependency_levels,
            "dependencies": {
                role_id: sorted(dependencies[role_id])
                for role_id in analyst_ids
            },
            "roles": {
                role_id: {
                    "consumes": list(specs[role_id].consumes),
                    "produces": list(specs[role_id].produces),
                }
                for role_id in analyst_ids
            },
        }

    @staticmethod
    def _write_orchestration_plan(
        ctx: "AnalystContext",
        plan: dict[str, Any],
    ) -> Path | None:
        run_dir = getattr(ctx, "run_dir", None)
        if run_dir is None:
            return None
        path = Path(run_dir) / "outputs" / "orchestration_plan.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(plan, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        return path

    @staticmethod
    def _orchestration_log_text(plan: dict[str, Any]) -> tuple[str, str]:
        levels = plan.get("dependency_levels") or []
        batches = " | ".join(
            f"{index}: {', '.join(level)}"
            for index, level in enumerate(levels, start=1)
        )
        dependencies = "; ".join(
            f"{role_id} <- {', '.join(deps)}"
            for role_id, deps in (plan.get("dependencies") or {}).items()
            if deps
        )
        return batches, dependencies

    def _run_analyst_batch(
        self,
        ctx: "AnalystContext",
        specs: list[Any],
        max_parallel: int,
        state: dict[str, Any] | None,
        batch_index: int,
        batch_total: int,
    ) -> None:
        role_runner = ctx.shared_state.get("role_runner")
        if not callable(getattr(role_runner, "run", None)):
            raise RuntimeError("Role runner is not available in the PM context")
        roles = ", ".join(spec.role_id for spec in specs)
        i18n = get_i18n()
        logger.info(
            i18n.t(
                "run.analyst_batch_started",
                batch=batch_index,
                total=batch_total,
                roles=roles,
            )
        )
        started = time.perf_counter()
        try:
            if len(specs) == 1 or max_parallel == 1:
                for spec in specs:
                    role_runner.run(spec, ctx, state=state)
            else:
                with ThreadPoolExecutor(
                    max_workers=min(max_parallel, len(specs))
                ) as executor:
                    futures = [
                        executor.submit(role_runner.run, spec, ctx, state)
                        for spec in specs
                    ]
                    try:
                        for future in as_completed(futures):
                            future.result()
                    except Exception:
                        for future in futures:
                            future.cancel()
                        raise
        except Exception as exc:
            logger.error(
                i18n.t(
                    "run.analyst_batch_failed",
                    batch=batch_index,
                    total=batch_total,
                    error=exc,
                )
            )
            raise
        logger.info(
            i18n.t(
                "run.analyst_batch_completed",
                batch=batch_index,
                total=batch_total,
                seconds=time.perf_counter() - started,
                roles=roles,
            )
        )

    def _run_analysts_parallel(
        self,
        ctx: "AnalystContext",
        specs: list[Any],
        dependencies: dict[str, set[str]],
        max_parallel: int,
        state: dict[str, Any] | None,
    ) -> None:
        role_runner = ctx.shared_state.get("role_runner")
        if not callable(getattr(role_runner, "run", None)):
            raise RuntimeError("Role runner is not available in the PM context")
        specs_by_id = {spec.role_id: spec for spec in specs}
        order = [spec.role_id for spec in specs]
        pending = set(order)
        completed: set[str] = set()
        running: dict[Any, str] = {}
        i18n = get_i18n()
        logger.info(
            i18n.t(
                "run.analyst_parallel_started",
                roles=", ".join(order),
                max_parallel=max_parallel,
            )
        )
        started = time.perf_counter()
        try:
            with ThreadPoolExecutor(max_workers=max_parallel) as executor:
                while pending or running:
                    ready = [
                        role_id
                        for role_id in order
                        if role_id in pending
                        and dependencies[role_id] <= completed
                    ]
                    for role_id in ready:
                        if len(running) >= max_parallel:
                            break
                        future = executor.submit(
                            role_runner.run,
                            specs_by_id[role_id],
                            ctx,
                            state,
                        )
                        running[future] = role_id
                        pending.remove(role_id)
                    if not running:
                        raise RuntimeError(
                            "No runnable analyst roles; dependency cycle or "
                            "blocked graph"
                        )
                    done, _ = wait(
                        running.keys(),
                        return_when=FIRST_COMPLETED,
                    )
                    for future in done:
                        role_id = running.pop(future)
                        try:
                            future.result()
                        except Exception:
                            for other in running:
                                other.cancel()
                            raise
                        completed.add(role_id)
        except Exception as exc:
            logger.error(
                i18n.t(
                    "run.analyst_parallel_failed",
                    error=exc,
                )
            )
            raise
        logger.info(
            i18n.t(
                "run.analyst_parallel_completed",
                seconds=time.perf_counter() - started,
            )
        )

    def _find_reporter_output(self, ctx: "AnalystContext") -> RoleOutput:
        reporter_ids = {
            spec.role_id
            for spec in _resolve_reporter_specs(ctx.recipe, get_i18n(), self.args or None)
        }
        for role_id in reporter_ids:
            output = ctx.prior_outputs.get(role_id)
            if output and output.fields.get("draft_report"):
                return output
        raise RuntimeError("No reporter draft output found in PM context")

    def _persist_review_prompt(
        self,
        ctx: "AnalystContext",
        system_prompt: str,
        user_prompt: str,
    ) -> None:
        persister = ctx.shared_state.get("prompt_persister")
        if persister is None:
            return
        text = f"## system\n{system_prompt}\n\n## user\n{user_prompt}"
        persister.save(self.role_id, 1, text, {"template": self.template})

    @staticmethod
    def _output_language(ctx: "AnalystContext") -> str:
        return "简体中文" if ctx.lang == "zh-CN" else "English"

    def _analyst_payload(self, ctx: "AnalystContext") -> dict[str, Any]:
        reporter_ids = {
            spec.role_id
            for spec in _resolve_reporter_specs(ctx.recipe, get_i18n(), self.args or None)
        }
        excluded = {"project_manager"} | reporter_ids

        payload: dict[str, Any] = {}
        for role_id, output in ctx.prior_outputs.items():
            if role_id in excluded:
                continue
            narrative = output.narrative or ""
            payload[role_id] = {
                "role_id": output.role_id,
                "display_name": ProjectManager._get_display_name(role_id),
                "narrative": narrative[:4000],
                "narrative_truncated": len(narrative) > 4000,
                "fields": output.fields,
                "cited_evidence": output.cited_evidence,
            }
        return json.loads(json.dumps(payload, ensure_ascii=False, default=str))

    @staticmethod
    def _evidence_index(ctx: "AnalystContext") -> list[dict[str, Any]]:
        items = ctx.evidence.to_prompt_items()
        return json.loads(json.dumps(items, ensure_ascii=False, default=str))

    @staticmethod
    def _issue_covered_by_patch(
        issue: dict[str, Any],
        patches: list[dict[str, Any]],
    ) -> bool:
        location = str(issue.get("location", "")).casefold()
        if not location or location in {"全文", "whole report", "global"}:
            return bool(patches)
        for patch in patches:
            section = str(patch.get("section", "")).casefold()
            if section and (section in location or location in section):
                return True
        return False

    @staticmethod
    def _get_display_name(role_id: str) -> str:
        """获取分析师显示名称。"""
        i18n = get_i18n()
        names = {
            "market_analyst": i18n.t(
                "report.analyst_views.market_analyst", default="Market Analyst"
            ),
            "sentiment_analyst": i18n.t(
                "report.analyst_views.sentiment_analyst", default="Sentiment Analyst"
            ),
            "news_analyst": i18n.t(
                "report.analyst_views.news_analyst", default="News Analyst"
            ),
            "fundamentals_analyst": i18n.t(
                "report.analyst_views.fundamentals_analyst",
                default="Fundamentals Analyst",
            ),
            "risk_manager": i18n.t(
                "report.analyst_views.risk_manager", default="Risk Manager"
            ),
            "trader": i18n.t(
                "report.analyst_views.trader", default="Price Structure Analyst"
            ),
            "research_manager": i18n.t(
                "report.analyst_views.research_manager", default="Research Manager"
            ),
        }
        return names.get(role_id, role_id)


ProjectManager = ProjectManager
