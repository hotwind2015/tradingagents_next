"""项目经理角色：编排分析师、审核报告草稿并落盘最终报告。"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, TYPE_CHECKING, TypedDict

import yaml
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import END, START, StateGraph

from tradingagents.config.languages import language_prompt_word, normalize_language
from tradingagents.evidence.context.tools import create_evidence_tools
from tradingagents.evidence.data_feedback import (
    aggregate_data_feedback,
    write_data_feedback,
)
from tradingagents.logging.setup import mark_error_logged
from tradingagents.report.adjustment_log import (
    append_adjustment_log,
    build_adjustment_log,
    collect_manual_adjustments,
)
from tradingagents.report.citations import collect_citation_records
from tradingagents.report.output import (
    next_review_attempt,
    preserve_legacy_review,
    save_report_files,
    update_review_history,
    write_review_attempt,
    write_review_metadata,
)
from tradingagents.report.validation import (
    ReportValidationError,
    apply_literal_replacements,
    apply_section_patches_detailed,
    citation_review_notes,
    extract_citation_ids,
    literal_text_contains,
    normalize_literal_replacements,
    report_fixes_from_rule_issues,
    sections_overlap,
    validate_report,
)
from tradingagents.validation import blocking_enforced, run_validation_rules
from tradingagents.models.recipe import AnalystOrchestrationConfig, RoleSpec
from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.llm.context import budget_kwargs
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
_REVIEW_SCHEMA_VERSION = 2
_BIASES = {"positive", "neutral", "cautious"}
_CONFIDENCE_LEVELS = {"low", "medium", "high"}
_SEVERITIES = {"high", "medium", "low"}
_IMPACTS = {"text_only", "analysis"}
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
            template="report/default/report_spec.yaml",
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
            "review_notes": [],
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
        review_notes: list[str] | None = None,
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
        prompt_ctx["review_notes"] = list(review_notes or [])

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

        budget = budget_kwargs(ctx.model_config)
        budget_audit: dict[str, Any] = {}
        response_text = LangChainAnalystMixin._invoke_with_tools(
            llm=llm,
            tools=tools,
            messages=messages,
            max_tool_rounds=max_tool_rounds,
            forced_final_prompt=forced_final_prompt,
            verbose=self.verbose,
            role_id=self.role_id,
            audit=budget_audit,
            **budget,
        )
        try:
            review = self._parse_and_check_review(response_text, draft_report)
        except ValueError as validation_error:
            if max_output_repairs == 0:
                raise
            logger.warning(
                get_i18n().t(
                    "roles.project_manager.review_format_repair",
                    role=self.role_id.upper(),
                    error=validation_error,
                )
            )
            repaired = LangChainAnalystMixin._repair_output(
                llm=llm,
                repair_prompt=output_repair_prompt,
                response_text=response_text,
                validation_error=str(validation_error),
                verbose=self.verbose,
                role_id=self.role_id,
                max_context_tokens=budget["max_context_tokens"],
                max_response_tokens=budget["max_response_tokens"],
                max_tool_output_tokens=budget["max_tool_output_tokens"],
            )
            review = self._parse_and_check_review(repaired, draft_report)

        valid_ids = set(ctx.evidence.evidence_ids)
        self._filter_cited_evidence(review, valid_ids)
        self._filter_literal_replacement_evidence(review, valid_ids)

        review.fields["forbidden_terms"] = spec.get("forbidden_terms", {})
        review.fields["disclosure_groups"] = spec.get("disclosure_groups", [])
        review.fields["draft_sha256"] = self._text_digest(draft_report)
        if budget_audit:
            review.fields["context_budget"] = budget_audit
        return review

    def _parse_and_check_review(
        self,
        raw_response: str,
        draft_report: str,
    ) -> RoleOutput:
        """解析审核结果并拒绝会把整节截断的章节补丁。

        A section patch replaces the whole body under a heading; a model that
        returns only the subsection it meant to edit would delete the rest.
        Checking against the draft lets the bounded format repair resend the
        complete section before finalize ever runs.
        """
        review = self.parse_review_output(raw_response)
        _, results = apply_section_patches_detailed(
            draft_report,
            review.fields.get("section_patches", []) or [],
            strict=False,
        )
        rejected = [
            str(result.get("error") or result.get("section"))
            for result in results
            if result.get("status") == "rejected"
        ]
        if rejected:
            raise ValueError("; ".join(rejected))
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
            impact = item.get("impact")
            if impact is None:
                impact = (
                    "analysis"
                    if severity == "high" and category in {"evidence", "consistency"}
                    else "text_only"
                )
            if impact not in _IMPACTS:
                raise ValueError("PM review issue impact must be text_only or analysis")
            issues.append(
                {
                    "issue_id": str(
                        item.get("issue_id") or f"i-{len(issues) + 1:04d}"
                    ),
                    "severity": severity,
                    "category": category,
                    "impact": impact,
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

        literal_replacements = normalize_literal_replacements(
            data.get("literal_replacements", [])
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
                "review_schema_version": _REVIEW_SCHEMA_VERSION,
                "issues": issues,
                "analytical_bias": analytical_bias,
                "confidence": confidence,
                "section_patches": patches,
                "literal_replacements": literal_replacements,
                "data_gaps": data_gaps,
                "review_summary": review_summary.strip(),
            },
            narrative=review_summary.strip(),
            cited_evidence=[str(item) for item in cited_evidence],
        )

    def parse_output(self, raw_response: str) -> RoleOutput:
        """兼容 AnalystRole 协议；PM 的实际输出是审核结果。"""
        return self.parse_review_output(raw_response)

    def _filter_cited_evidence(
        self,
        review: RoleOutput,
        valid_ids: set[str],
    ) -> list[str]:
        """Ignore data-feedback IDs in cited_evidence, but reject unknown ev-*."""
        invalid = sorted(set(review.cited_evidence) - valid_ids)
        if not invalid:
            return []
        non_evidence = [item for item in invalid if not item.startswith("ev-")]
        unknown_evidence = [item for item in invalid if item.startswith("ev-")]
        if non_evidence:
            warning = (
                "Ignored non-evidence IDs in PM review cited_evidence: "
                + ", ".join(non_evidence)
            )
            logger.warning(warning)
            review.fields.setdefault("review_warnings", []).append(warning)
            review.cited_evidence[:] = [
                item for item in review.cited_evidence if item not in non_evidence
            ]
        if unknown_evidence:
            raise ValueError(
                "PM review cited unknown evidence IDs: "
                + ", ".join(unknown_evidence)
            )
        return non_evidence

    def _filter_literal_replacement_evidence(
        self,
        review: RoleOutput,
        valid_ids: set[str],
    ) -> list[str]:
        """Drop non-evidence IDs from literal replacements instead of failing.

        PM reviews sometimes put data-feedback IDs such as ``df-0013`` into
        ``evidence_ids`` when correcting a feedback reference. Those IDs are
        not evidence records, so they are kept as audit warnings only.
        """
        replacement_evidence = {
            evidence_id
            for replacement in review.fields.get("literal_replacements", [])
            for evidence_id in replacement.get("evidence_ids", [])
        }
        invalid = sorted(replacement_evidence - valid_ids)
        if not invalid:
            return []
        warning = (
            "Ignored non-evidence IDs in literal_replacements.evidence_ids: "
            + ", ".join(invalid)
        )
        logger.warning(warning)
        review.fields.setdefault("literal_replacement_warnings", []).append(warning)
        for replacement in review.fields.get("literal_replacements", []):
            replacement["evidence_ids"] = [
                evidence_id
                for evidence_id in replacement.get("evidence_ids", [])
                if evidence_id in valid_ids
            ]
        return invalid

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
        """从当前草稿确定性重算校验错误，作为审核输入。

        V-022: reporter 的 ``validation_errors`` 是由草稿派生的字段。resume
        命中 reporter 缓存时，该字段可能残留旧草稿的结果（例如
        ``report has no evidence citations``），而当前草稿其实已修复。审核
        输入不能信任这个派生缓存，必须以当前草稿为准重新执行确定性校验。
        """
        rules = self._load_review_rules(ctx, draft_report)
        forbidden_terms, disclosure_groups = rules if rules is not None else (None, None)
        errors = validate_report(
            draft_report,
            required_sections=draft_output.fields.get("required_sections", []),
            evidence_ids=ctx.evidence.evidence_ids,
            forbidden_terms=forbidden_terms,
            disclosure_groups=disclosure_groups,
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
        """应用 PM 补丁、重新校验并写入最终报告与审核审计记录。"""
        draft_output = self._find_reporter_output(ctx)
        review_digest = str(review.fields.get("draft_sha256") or "")
        if review_digest and review_digest != self._text_digest(draft_report):
            raise RuntimeError(
                "PM review is stale: it was produced for a different draft. "
                "Re-run the review instead of applying old section patches."
            )
        include_adjustment_log = self._include_adjustment_log(ctx, draft_output)
        preserve_legacy_review(ctx.run_dir)
        attempt = next_review_attempt(ctx.run_dir)
        review_id = f"rr-{attempt:04d}"
        if attempt > 1:
            logger.warning(
                get_i18n().t(
                    "roles.project_manager.review_attempt_started",
                    attempt=attempt,
                )
            )
        attempt_path = (
            Path(ctx.run_dir) / "report" / "attempts" / f"{attempt:03d}" / "review.json"
        )
        history_path = Path(ctx.run_dir) / "report" / "review_history.json"
        required_sections = draft_output.fields.get("required_sections", [])
        current_rules = self._load_review_rules(ctx, draft_report)
        if current_rules is None:
            forbidden_terms = review.fields.get("forbidden_terms")
            disclosure_groups = review.fields.get("disclosure_groups")
        else:
            forbidden_terms, disclosure_groups = current_rules
        review.fields["forbidden_terms"] = forbidden_terms
        review.fields["disclosure_groups"] = disclosure_groups
        patches = review.fields.get("section_patches", []) or []
        replacements = review.fields.get("literal_replacements", []) or []
        issues = review.fields.get("issues", []) or []

        validation_before = validate_report(
            draft_report,
            required_sections=required_sections,
            evidence_ids=ctx.evidence.evidence_ids,
            forbidden_terms=forbidden_terms,
            disclosure_groups=disclosure_groups,
        )
        report_after_patches, patch_results = apply_section_patches_detailed(
            draft_report, patches, strict=False
        )
        patch_errors = [
            str(result.get("error") or result.get("section"))
            for result in patch_results
            if result.get("status") == "rejected"
        ]
        final_report, replacement_results = apply_literal_replacements(
            report_after_patches, replacements
        )

        report_rule_output = SimpleNamespace(
            role_id="report_generator",
            fields={},
            narrative=final_report,
        )
        report_rule_validation = run_validation_rules(
            report_rule_output,
            ctx.evidence,
            role_id="report_generator",
            stage="report_final",
            logger_instance=logger,
            report_text=final_report,
            config={"prior_outputs": ctx.prior_outputs},
        )

        errors = validate_report(
            final_report,
            required_sections=required_sections,
            evidence_ids=ctx.evidence.evidence_ids,
            forbidden_terms=forbidden_terms,
            disclosure_groups=disclosure_groups,
        )
        errors.extend(
            self._literal_replacement_errors(
                replacement_results, final_report, draft_report
            )
        )
        errors.extend(patch_errors)
        report_fixes = report_fixes_from_rule_issues(
            report_rule_validation, final_report
        )
        review_notes = citation_review_notes(final_report)
        if review_notes:
            logger.warning(
                "report finalize manual review: " + "; ".join(review_notes)
            )
        if report_rule_validation:
            for issue in report_rule_validation.get("issues", []):
                if issue.get("blocking"):
                    errors.append(
                        f"report rule {issue.get('rule_id')}: {issue.get('message')}"
                    )

        unresolved_high = [
            issue
            for issue in issues
            if issue.get("severity") == "high"
            and not self._issue_addressed(issue, patches, replacement_results)
        ]
        unresolved_analysis = [
            issue
            for issue in issues
            if issue.get("impact") == "analysis"
            and not self._issue_addressed(issue, patches, replacement_results)
        ]
        enforce_blocking = blocking_enforced()
        suppressed_review_issues: list[str] = []
        if unresolved_high:
            message = (
                "unresolved high-severity review issues: "
                + "; ".join(issue["problem"] for issue in unresolved_high)
            )
            if enforce_blocking:
                errors.append(message)
            else:
                suppressed_review_issues.append(message)
        if unresolved_analysis:
            details = "; ".join(
                f"[{issue.get('location') or 'report'}] {issue['problem']}"
                + (
                    f" -> required fix: {issue['required_fix']}"
                    if issue.get("required_fix")
                    else ""
                )
                for issue in unresolved_analysis
            )
            message = (
                "analysis-impacting review issues require user-initiated "
                "re-analysis: " + details
            )
            if enforce_blocking:
                errors.append(message)
            else:
                suppressed_review_issues.append(message)
        if suppressed_review_issues:
            logger.warning(
                get_i18n().t(
                    "run.report_review_suppressed",
                    issues="; ".join(suppressed_review_issues),
                )
            )
        errors = self._dedupe(errors)
        all_errors = list(errors)
        suppressed_finalize_errors: list[str] = []
        blocking_errors = list(errors)
        if errors and not enforce_blocking:
            suppressed_finalize_errors = list(errors)
            logger.warning(
                get_i18n().t(
                    "run.report_validation_suppressed",
                    errors="; ".join(errors),
                )
            )
            blocking_errors = []

        preset = draft_output.fields.get("preset", "default")
        audit = {
            "schema_version": "2",
            "review_id": review_id,
            "attempt": attempt,
            "run_id": getattr(ctx, "run_id", None),
            "ticker": getattr(ctx, "ticker", None),
            "lang": getattr(ctx, "lang", None),
            "preset": preset,
            "reviewed_at": datetime.now().isoformat(timespec="seconds"),
            "attempt_path": str(attempt_path),
            "history_path": str(history_path),
            "draft_snapshot": str(attempt_path.with_name("draft.md")),
            "reviewer": {
                "role_id": self.role_id,
                "model_tier": getattr(ctx, "model_tier", "unknown"),
            },
            "draft": {
                "path": draft_output.fields.get("draft_path", ""),
                "sha256": self._text_digest(draft_report),
                "chars": len(draft_report),
            },
            "review": {
                "review_schema_version": review.fields.get(
                    "review_schema_version", _REVIEW_SCHEMA_VERSION
                ),
                "verdict": review.fields.get("verdict"),
                "analytical_bias": review.fields.get("analytical_bias"),
                "confidence": review.fields.get("confidence"),
                "issues": issues,
                "section_patches": patches,
                "literal_replacements": replacements,
                "data_gaps": review.fields.get("data_gaps", []),
                "review_summary": review.narrative,
            },
            "application": {
                "section_patches": patch_results,
                "literal_replacements": replacement_results,
            },
            "adjustment_log": {
                "included": False,
                "count": 0,
                "path": "",
                "body_sha256": "",
                "full_sha256": "",
            },
            "validation": {
                "before": validation_before,
                "after": all_errors,
                "rules": report_rule_validation,
                "fixes": report_fixes,
                "validation_only": not enforce_blocking,
                "suppressed": suppressed_review_issues
                + suppressed_finalize_errors,
                "suppressed_errors": suppressed_finalize_errors,
                "manual_review": review_notes,
                "status": "failed" if blocking_errors else "passed",
            },
            "warnings": self._dedupe(
                [
                    f"literal replacement {result['id']} left "
                    f"{result['remaining_outside_scope']} occurrence(s) of "
                    f"{result['old']!r} outside its scope"
                    for result in replacement_results
                    if result.get("status") == "applied"
                    and result.get("occurrence") == "all"
                    and int(result.get("remaining_outside_scope") or 0) > 0
                ]
                + list(review.fields.get("literal_replacement_warnings", []))
                + list(review.fields.get("review_warnings", []))
                + review_notes
                + suppressed_review_issues
                + suppressed_finalize_errors
            ),
            "final": {
                "path": "",
                "sha256": "",
                "chars": 0,
                "generated_files": [],
            },
            # Backward-compatible summary fields.
            "verdict": review.fields.get("verdict"),
            "analytical_bias": review.fields.get("analytical_bias"),
            "confidence": review.fields.get("confidence"),
            "issues": issues,
            "section_patches_applied": sum(
                1
                for result in patch_results
                if result.get("status") in {"applied", "appended"}
            ),
            "literal_replacements_applied": sum(
                1
                for result in replacement_results
                if result.get("status") == "applied"
            ),
            "data_gaps": review.fields.get("data_gaps", []),
            "review_summary": review.narrative,
            "cited_evidence": review.cited_evidence,
            "validation_errors": all_errors,
            "manual_review": review_notes,
            "required_sections": required_sections,
            "generated_files": [],
            "status": "failed" if blocking_errors else "passed",
        }

        if blocking_errors:
            audit["status"] = "failed"
            attempt_files = write_review_attempt(
                ctx.run_dir,
                attempt,
                audit,
                draft_report,
            )
            audit["attempt_final_paths"] = attempt_files["final_paths"]
            history = update_review_history(
                ctx.run_dir,
                self._review_history_entry(audit),
            )
            audit["last_passed_final"] = history.get("final")
            audit["review_path"] = write_review_metadata(ctx.run_dir, audit)
            logger.error(
                get_i18n().t(
                    "run.report_validation_failed",
                    errors="; ".join(blocking_errors),
                )
            )
            raise mark_error_logged(ReportValidationError(blocking_errors))

        final_report_with_log = final_report
        adjustment_log_path = ""
        adjustment_log_count = 0
        if include_adjustment_log:
            adjustment_block, adjustment_log_count = build_adjustment_log(
                lang=normalize_language(getattr(ctx, "lang", "zh-CN")),
                attempt=attempt,
                review_id=review_id,
                verdict=review.fields.get("verdict"),
                validation_errors=all_errors,
                validation_only=not enforce_blocking,
                citation_count=len(extract_citation_ids(final_report)),
                manual_review_count=len(review_notes),
                section_patch_results=patch_results,
                replacement_results=replacement_results,
                manual_adjustments=collect_manual_adjustments(ctx.prior_outputs),
                issues=issues,
                generated_at=audit["reviewed_at"],
            )
            final_report_with_log = append_adjustment_log(
                final_report, adjustment_block
            )
            log_path = Path(ctx.run_dir) / "report" / "adjustment_log.md"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text(adjustment_block + "\n", encoding="utf-8")
            adjustment_log_path = str(log_path)

            # The appendix is code-generated and stripped from validation; this
            # second pass catches marker or escaping regressions.
            final_errors = validate_report(
                final_report_with_log,
                required_sections=required_sections,
                evidence_ids=ctx.evidence.evidence_ids,
                forbidden_terms=forbidden_terms,
                disclosure_groups=disclosure_groups,
            )
            new_errors = [error for error in final_errors if error not in all_errors]
            if new_errors:
                raise RuntimeError(
                    "Generated adjustment log introduced validation errors: "
                    + "; ".join(new_errors)
                )

        audit["adjustment_log"] = {
            "included": include_adjustment_log,
            "count": adjustment_log_count,
            "path": adjustment_log_path,
            "body_sha256": self._text_digest(final_report),
            "full_sha256": self._text_digest(final_report_with_log),
        }

        generated_files = save_report_files(
            run_dir=ctx.run_dir,
            report_md=final_report_with_log,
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
            final_report=final_report,
        )
        audit["citations"] = citations
        audit["generated_files"] = generated_files
        audit["final"] = {
            "path": generated_files[0],
            "sha256": self._text_digest(final_report_with_log),
            "chars": len(final_report_with_log),
            "generated_files": generated_files,
        }
        audit["status"] = "passed"
        attempt_files = write_review_attempt(
            ctx.run_dir,
            attempt,
            audit,
            draft_report,
            final_report_with_log,
            generated_files,
        )
        audit["attempt_final_paths"] = attempt_files["final_paths"]
        history = update_review_history(
            ctx.run_dir,
            self._review_history_entry(audit),
            final={
                "path": generated_files[0],
                "sha256": audit["final"]["sha256"],
                "review_id": review_id,
                "attempt": attempt,
                "generated_files": generated_files,
                "attempt_final_paths": attempt_files["final_paths"],
            },
        )
        audit["last_passed_final"] = history.get("final")
        audit["review_path"] = write_review_metadata(ctx.run_dir, audit)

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
                "report_metadata": audit,
            },
            narrative=review.narrative,
            cited_evidence=review.cited_evidence,
        )

    def record_review_failure(
        self,
        ctx: "AnalystContext",
        draft_output: RoleOutput,
        draft_report: str,
        error: Exception,
    ) -> None:
        """Persist and log a PM review failure that happened before finalize."""
        attempt = next_review_attempt(ctx.run_dir)
        review_id = f"rr-{attempt:04d}"
        attempt_path = (
            Path(ctx.run_dir) / "report" / "attempts" / f"{attempt:03d}" / "review.json"
        )
        history_path = Path(ctx.run_dir) / "report" / "review_history.json"
        preset = draft_output.fields.get("preset", "default")
        message = str(error)
        audit = {
            "schema_version": "2",
            "review_id": review_id,
            "attempt": attempt,
            "run_id": getattr(ctx, "run_id", None),
            "ticker": getattr(ctx, "ticker", None),
            "lang": getattr(ctx, "lang", None),
            "preset": preset,
            "reviewed_at": datetime.now().isoformat(timespec="seconds"),
            "attempt_path": str(attempt_path),
            "history_path": str(history_path),
            "draft_snapshot": str(attempt_path.with_name("draft.md")),
            "reviewer": {
                "role_id": self.role_id,
                "model_tier": getattr(ctx, "model_tier", "unknown"),
            },
            "draft": {
                "path": draft_output.fields.get("draft_path", ""),
                "sha256": self._text_digest(draft_report),
                "chars": len(draft_report),
            },
            "failure_stage": "pm_review",
            "error": message,
            "review": {
                "review_schema_version": _REVIEW_SCHEMA_VERSION,
                "verdict": None,
                "analytical_bias": None,
                "confidence": None,
                "issues": [],
                "section_patches": [],
                "literal_replacements": [],
                "data_gaps": [],
                "review_summary": "",
            },
            "application": {
                "section_patches": [],
                "literal_replacements": [],
            },
            "validation": {
                "before": [],
                "after": [message],
                "status": "failed",
            },
            "warnings": [],
            "final": {
                "path": "",
                "sha256": "",
                "chars": 0,
                "generated_files": [],
            },
            "verdict": None,
            "analytical_bias": None,
            "confidence": None,
            "issues": [],
            "section_patches_applied": 0,
            "literal_replacements_applied": 0,
            "data_gaps": [],
            "review_summary": "",
            "cited_evidence": [],
            "validation_errors": [message],
            "required_sections": draft_output.fields.get("required_sections", []),
            "generated_files": [],
            "status": "failed",
        }
        try:
            attempt_files = write_review_attempt(
                ctx.run_dir,
                attempt,
                audit,
                draft_report,
            )
            audit["attempt_final_paths"] = attempt_files["final_paths"]
            history = update_review_history(
                ctx.run_dir,
                self._review_history_entry(audit),
            )
            audit["last_passed_final"] = history.get("final")
            audit["review_path"] = write_review_metadata(ctx.run_dir, audit)
        except Exception:
            logger.exception(
                "Failed to persist PM review failure audit for attempt %s",
                attempt,
            )
        logger.error(
            get_i18n().t("run.report_review_failed", error=message)
        )

    def run_team(
        self,
        ctx: "AnalystContext",
        cached_decision: RoleOutput | None = None,
    ) -> RoleOutput:
        """运行 analysts -> reporters(draft) -> pm_review -> finalize。"""
        if getattr(ctx, "run_dir", None) is not None:
            preserve_legacy_review(ctx.run_dir)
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
        if cached_review is not None and (
            cached_review.fields.get("verdict") not in _VERDICTS
            or cached_review.fields.get("review_schema_version")
            != _REVIEW_SCHEMA_VERSION
        ):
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
            draft_output = self._find_reporter_output(ctx)
            draft = draft_output.fields.get("draft_report", "")
            if not draft:
                raise RuntimeError(
                    "Reporter produced no draft report for PM review"
                )
            current_digest = self._text_digest(draft)
            stale_from_state = review is not None and not self._review_matches_draft(
                review, current_digest
            )
            if stale_from_state:
                cached_digest = str(review.fields.get("draft_sha256") or "")
                logger.warning(
                    "Cached PM review is stale (reviewed draft %s, current draft "
                    "%s); re-running review.",
                    cached_digest[:12] or "unknown",
                    current_digest[:12],
                )
                review = None
            if review is None and cached_review is not None and not stale_from_state:
                if self._review_matches_draft(cached_review, current_digest):
                    review = cached_review
                else:
                    cached_digest = str(
                        cached_review.fields.get("draft_sha256") or ""
                    )
                    logger.warning(
                        "Cached PM review is stale (reviewed draft %s, current "
                        "draft %s); re-running review.",
                        cached_digest[:12] or "unknown",
                        current_digest[:12],
                    )
            if review is None:
                try:
                    review = self.review_report(
                        ctx,
                        draft,
                        self._validation_errors_for_review(
                            ctx, draft_output, draft
                        ),
                        citation_review_notes(draft),
                    )
                except Exception as exc:
                    self.record_review_failure(
                        ctx, draft_output, draft, exc
                    )
                    mark_error_logged(exc)
                    raise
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
            mark_error_logged(exc)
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
            mark_error_logged(exc)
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
        return language_prompt_word(ctx.lang)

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
    def _review_matches_draft(review: RoleOutput, draft_digest: str) -> bool:
        """Return True when a cached review was produced for this draft."""
        cached = str(review.fields.get("draft_sha256") or "")
        return bool(cached) and cached == draft_digest

    @staticmethod
    def _issue_addressed(
        issue: dict[str, Any],
        patches: list[dict[str, Any]],
        replacement_results: list[dict[str, Any]],
    ) -> bool:
        """Return True when a patch or applied replacement targets the issue."""
        location = str(issue.get("location", "")).strip()
        applied_replacements = [
            result
            for result in replacement_results
            if result.get("status") == "applied"
        ]
        if not location or location.casefold() in {"全文", "whole report", "global"}:
            return bool(patches) or bool(applied_replacements)

        for patch in patches:
            section = str(patch.get("section", ""))
            if section and sections_overlap(section, location):
                return True

        issue_id = str(issue.get("issue_id", ""))
        issue_text = " ".join(
            str(issue.get(key, ""))
            for key in ("location", "problem", "required_fix")
        ).casefold()
        for result in applied_replacements:
            if issue_id and issue_id in (result.get("fixes_issues") or []):
                return True
            old = str(result.get("old", "")).casefold()
            if old and old in issue_text:
                return True
        return False

    @staticmethod
    def _review_history_entry(audit: dict[str, Any]) -> dict[str, Any]:
        issues = audit.get("issues") or []
        return {
            "attempt": audit.get("attempt"),
            "review_id": audit.get("review_id"),
            "status": audit.get("status"),
            "verdict": audit.get("verdict"),
            "draft_sha256": (audit.get("draft") or {}).get("sha256"),
            "final_sha256": (audit.get("final") or {}).get("sha256"),
            "review_path": audit.get("attempt_path"),
            "draft_path": audit.get("draft_snapshot"),
            "generated_files": audit.get("generated_files", []),
            "validation_status": (audit.get("validation") or {}).get("status"),
            "adjustment_log": audit.get("adjustment_log") or {},
            "issue_count": len(issues),
            "high_issue_count": sum(
                1 for issue in issues if issue.get("severity") == "high"
            ),
            "analysis_impact_count": sum(
                1 for issue in issues if issue.get("impact") == "analysis"
            ),
        }

    @staticmethod
    def _literal_replacement_errors(
        replacement_results: list[dict[str, Any]],
        final_report: str = "",
        draft_report: str = "",
    ) -> list[str]:
        """Validate applied literal replacements against draft and final text.

        ``old`` disappearing between draft and final is legitimate: a section
        patch may have already removed the offending text. ``old`` missing from
        the draft itself means the review targeted text that never existed, so
        it must not be silently marked "already satisfied"; that would mask a
        stale or hallucinated review issue.
        """
        errors: list[str] = []
        for result in replacement_results:
            if result.get("status") != "applied":
                old = str(result.get("old") or "")
                in_draft = bool(old) and literal_text_contains(draft_report, old)
                in_final = bool(old) and literal_text_contains(final_report, old)
                if in_draft and not in_final:
                    result["status"] = "already_satisfied"
                    result["error"] = (
                        "old text was already removed by a section patch"
                    )
                    continue
                if old and not in_draft:
                    result["status"] = "stale_target"
                    errors.append(
                        f"literal replacement {result.get('id')} targets text "
                        f"that is absent from the draft; the review issue is "
                        f"stale or hallucinated and must be re-reviewed: "
                        f"{old[:120]!r}"
                    )
                    continue
                errors.append(
                    f"literal replacement {result.get('id')} failed: "
                    f"{result.get('error') or 'unknown error'}"
                )
                continue
            leftovers = int(result.get("remaining_outside_scope") or 0)
            if result.get("occurrence") == "all" and leftovers > 0:
                errors.append(
                    f"literal replacement {result.get('id')} left {leftovers} "
                    f"occurrence(s) of {result.get('old')!r} outside its scope"
                )
        return errors

    @staticmethod
    def _dedupe(errors: list[str]) -> list[str]:
        ordered: list[str] = []
        seen: set[str] = set()
        for error in errors:
            if error not in seen:
                seen.add(error)
                ordered.append(error)
        return ordered

    @staticmethod
    def _include_adjustment_log(ctx: Any, draft_output: RoleOutput) -> bool:
        """Read the Reporter-level switch, preferring the current recipe."""
        value = None
        recipe = getattr(ctx, "recipe", None)
        roles = getattr(recipe, "roles", {}) if recipe is not None else {}
        reporter_spec = roles.get(draft_output.role_id) if roles else None
        if reporter_spec is not None:
            args = getattr(reporter_spec, "args", {}) or {}
            value = args.get("include_adjustment_log")
        if value is None:
            value = (draft_output.fields or {}).get("include_adjustment_log")
        if value is None:
            return True
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in {"true", "1", "yes", "on"}
        return bool(value)

    @staticmethod
    def _text_digest(text: str) -> str:
        return hashlib.sha256((text or "").encode("utf-8")).hexdigest()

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
