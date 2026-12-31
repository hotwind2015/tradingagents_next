"""报告生成图的离线测试。"""

from pathlib import Path
from types import SimpleNamespace

import pytest

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.tools import tool

from tradingagents.report import langgraph_generator
from tradingagents.report.langgraph_generator import (
    LangGraphReportGenerator,
    ReportValidationError,
)
from tradingagents.report.validation import (
    apply_section_patches,
    citation_review_notes,
    extract_citation_ids,
    find_forbidden_terms,
    validate_report,
)
from tradingagents.report.citations import collect_citation_records
from tradingagents.roles.project_manager import ProjectManager, _resolve_reporter_specs
from tradingagents.roles.report_generator import ReportConfig, ReportGenerator
from tradingagents.roles.base import RoleOutput
from tradingagents.models.recipe import RoleSpec
from tradingagents.run.orchestrator import _required_provider_evidence_types
from tradingagents.run.analyst_context import AnalystContext
from tradingagents.run.role_runner import RoleRunner


@tool
def alpha_tool() -> str:
    """Return a short deterministic value."""
    return "alpha"


@tool
def beta_tool() -> str:
    """Return another short deterministic value."""
    return "beta"


@tool
def failing_tool() -> str:
    """Raise a deterministic tool error."""
    raise ValueError("tool failed")


class ScriptedLLM:
    def __init__(self, bound_responses, final_response=None):
        self.bound_responses = list(bound_responses)
        self.final_response = final_response
        self.bound_inputs = []
        self.final_inputs = []

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        self.bound_inputs.append(messages)
        if not self.bound_responses:
            raise AssertionError("Unexpected additional tool-bound model request")
        return self.bound_responses.pop(0)


class ScriptedFinalLLM(ScriptedLLM):
    def invoke(self, messages):
        self.final_inputs.append(messages)
        if self.final_response is None:
            raise AssertionError("Unexpected unbound model request")
        return self.final_response


class ScriptedToolLLM(ScriptedFinalLLM):
    def bind_tools(self, tools):
        return ScriptedBoundLLM(self)


class ScriptedBoundLLM:
    def __init__(self, parent):
        self.parent = parent

    def invoke(self, messages):
        self.parent.bound_inputs.append(messages)
        if not self.parent.bound_responses:
            raise AssertionError("Unexpected additional tool-bound model request")
        return self.parent.bound_responses.pop(0)


def _generator() -> LangGraphReportGenerator:
    return LangGraphReportGenerator(
        llm_client=None,
        model_config={},
        template_dir=".",
    )


def _prompt() -> ChatPromptTemplate:
    return ChatPromptTemplate.from_messages(
        [
            ("system", "Write a report from the available tool results."),
            MessagesPlaceholder(variable_name="messages"),
        ]
    )


def _run(generator, llm, tools):
    return generator._run_graph(
        llm=llm,
        llm_with_tools=llm.bind_tools(tools),
        tools=tools,
        prompt_template=_prompt(),
        ticker="AAPL",
        preset="test",
    )


def test_tool_calls_are_batched_and_message_history_is_preserved():
    response = AIMessage(
        content="",
        tool_calls=[
            {"name": "alpha_tool", "args": {}, "id": "call-alpha"},
            {"name": "beta_tool", "args": {}, "id": "call-beta"},
        ],
    )
    llm = ScriptedToolLLM(
        bound_responses=[response, AIMessage(content="# Complete report")],
        final_response=AIMessage(content="# Forced report"),
    )

    result = _run(_generator(), llm, [alpha_tool, beta_tool])

    assert result["content"]["report"] == "# Complete report"
    assert result["metadata"]["tool_rounds"] == 1
    assert result["metadata"]["model_requests"] == 2
    assert len(llm.bound_inputs) == 2
    assert not llm.final_inputs

    followup_messages = llm.bound_inputs[1]
    assert any(isinstance(message, HumanMessage) for message in followup_messages)
    assert any(isinstance(message, AIMessage) and message.tool_calls for message in followup_messages)
    assert sum(isinstance(message, ToolMessage) for message in followup_messages) == 2


def test_tool_round_limit_forces_unbound_final_response(monkeypatch):
    monkeypatch.setattr(langgraph_generator, "DEFAULT_MAX_TOOL_ROUNDS", 1)
    llm = ScriptedToolLLM(
        bound_responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "alpha_tool", "args": {}, "id": "call-alpha"}
                ],
            )
        ],
        final_response=AIMessage(content="# Forced final report"),
    )

    result = _run(_generator(), llm, [alpha_tool])

    assert result["content"]["report"] == "# Forced final report"
    assert result["metadata"]["tool_rounds"] == 1
    assert result["metadata"]["model_requests"] == 2
    assert result["metadata"]["was_truncated"] is True
    assert len(llm.bound_inputs) == 1
    assert len(llm.final_inputs) == 1


def test_empty_model_response_fails_instead_of_returning_success():
    llm = ScriptedToolLLM(
        bound_responses=[AIMessage(content="")],
        final_response=AIMessage(content="# Unused"),
    )

    with pytest.raises(RuntimeError, match="empty report"):
        _run(_generator(), llm, [alpha_tool])


def test_extract_citation_ids_accepts_bracket_variants():
    text = (
        "A [ev-0001] B （ev-0002） C (ev-0003) "
        "D 【ev-0004】 E ev-0005"
    )

    assert extract_citation_ids(text) == [
        "ev-0001",
        "ev-0002",
        "ev-0003",
        "ev-0004",
        "ev-0005",
    ]


def test_extract_citation_ids_expands_numeric_ranges():
    assert extract_citation_ids("指标 ev-0014-0017 与 ev-0004") == [
        "ev-0014",
        "ev-0015",
        "ev-0016",
        "ev-0017",
        "ev-0004",
    ]


def test_extract_citation_ids_expands_short_range_next_to_chinese():
    # Regression: ``\b`` used to cut ``ev-0008-14仅`` down to ``ev-0008-``.
    assert extract_citation_ids("（ev-0008-14仅宏观日期）") == [
        f"ev-{value:04d}" for value in range(8, 15)
    ]
    assert extract_citation_ids("(ev-0008-0014)") == [
        f"ev-{value:04d}" for value in range(8, 15)
    ]


def test_extract_citation_ids_expands_slash_shorthand():
    assert extract_citation_ids("ev-0002/03缺失近年数据") == ["ev-0002", "ev-0003"]
    assert extract_citation_ids("ev-0015/16/17/24/25") == [
        "ev-0015",
        "ev-0016",
        "ev-0017",
        "ev-0024",
        "ev-0025",
    ]


def test_extract_citation_ids_in_english_sentences():
    assert extract_citation_ids(
        "Net inflow peaked at 17.32亿元 [ev-0028]; see also ev-0002/03."
    ) == ["ev-0028", "ev-0002", "ev-0003"]
    assert extract_citation_ids("See (ev-0014-0017).") == [
        f"ev-{value:04d}" for value in range(14, 18)
    ]


def test_extract_citation_ids_ignores_template_placeholders():
    text = "证据引用采用 ev-XXXX 逐条标注；另见 [ev-0001] 和 ev-NNNN。"
    assert extract_citation_ids(text) == ["ev-0001"]

    errors = validate_report(
        "## Summary\n正文 [ev-0001]，撰写说明采用 ev-XXXX。",
        required_sections=["Summary"],
        evidence_ids={"ev-0001"},
    )
    assert errors == []
    notes = citation_review_notes(
        "## Summary\n正文 [ev-0001]，撰写说明采用 ev-XXXX。"
    )
    assert len(notes) == 1
    assert "ev-XXXX" in notes[0]


def test_validate_report_flags_malformed_citation_format():
    errors = validate_report(
        "## Summary\nConclusion ev-abc",
        required_sections=["Summary"],
        evidence_ids={"ev-0001"},
    )
    assert "unrecognized citation format: ev-abc" in errors


def test_validate_report_detects_missing_section_and_invalid_citation():
    errors = validate_report(
        "# AAPL Report\n## Summary\nConclusion [ev-9999]",
        required_sections=["Summary", "Technicals"],
        evidence_ids={"ev-0001"},
    )

    assert errors == [
        "missing required section: Technicals",
        "unknown evidence citations: ev-9999",
    ]


def test_validate_report_accepts_section_alternatives_and_negated_terms():
    report = (
        "# AAPL Report\n"
        "## 核心观点|Core View\n"
        "This report does not constitute investment advice and does not "
        "provide stop loss or position sizing.\n"
        "Conclusion [ev-0001]"
    )

    errors = validate_report(
        report,
        required_sections=["核心观点|Core View"],
        evidence_ids={"ev-0001"},
        forbidden_terms={"en": ["stop loss", "position sizing", "BUY"]},
        disclosure_groups=[["investment advice"]],
    )

    assert errors == []


def test_pm_review_terms_allow_reference_trading_language():
    import yaml

    spec = yaml.safe_load(
        Path("templates/review/pm_review_spec.yaml").read_text(encoding="utf-8")
    )
    terms = spec["forbidden_terms"]

    assert find_forbidden_terms(
        "内部人买入；建议买入；强烈卖出；仓位建议 50%；止损价 100；BUY。",
        terms,
    ) == []
    assert set(
        find_forbidden_terms(
            "保证收益；稳赚不赔；必涨；内幕消息；guaranteed return。", terms
        )
    ) == {"保证收益", "稳赚不赔", "必涨", "内幕消息", "guaranteed return"}


def test_find_forbidden_terms_ignores_descriptive_market_language():
    terms = {
        "zh": ["建议加仓", "止损价", "仓位建议"],
        "en": ["BUY", "stop loss level"],
    }
    report = (
        "机构加仓而非减持；段永平 78% 仓位集中持有 AAPL；"
        "跌破支撑将引发算法止损抛售。"
        "The price may hold above the 200 SMA. BUY now."
    )

    assert find_forbidden_terms(report, terms) == ["BUY"]


def test_apply_section_patches_replaces_matching_section_and_appends_missing():
    report = "# AAPL\n\n## Summary\n\nold body [ev-0001]\n\n## Risk\n\nold risk\n"

    patched = apply_section_patches(
        report,
        [
            {"section": "Summary", "replacement_markdown": "new summary [ev-0001]"},
            {"section": "Technicals", "replacement_markdown": "new technicals"},
        ],
    )

    assert "new summary [ev-0001]" in patched
    assert "old body" not in patched
    assert "## Technicals" in patched
    assert "old risk" in patched


def test_report_prompt_context_lists_required_sections_and_analysts():
    spec = SimpleNamespace(
        sections=[],
        required_sections=["Summary|摘要", "Risk|风险"],
        max_tool_rounds=3,
    )

    context = LangGraphReportGenerator._prompt_context(
        ticker="AAPL",
        spec=spec,
        pm_decision=None,
        ctx=SimpleNamespace(
            recipe=SimpleNamespace(
                team=SimpleNamespace(report_generator=["report_generator"])
            ),
            prior_outputs={
                "market_analyst": RoleOutput(
                    role_id="market_analyst",
                    narrative="market view",
                    fields={"trend": "up"},
                    cited_evidence=["ev-0001"],
                ),
                "project_manager": RoleOutput(
                    role_id="project_manager", narrative="pm"
                ),
                "report_generator": RoleOutput(
                    role_id="report_generator", narrative="draft"
                ),
            },
        ),
        lang="en-US",
    )

    assert context["ticker"] == "AAPL"
    assert context["required_sections"] == ["Summary|摘要", "Risk|风险"]
    assert context["analyst_roles"] == "market_analyst"
    assert context["max_tool_rounds"] == 3
    assert context["analyst_outputs"] == {
        "market_analyst": {
            "role_id": "market_analyst",
            "narrative": "market view",
            "fields": {"trend": "up"},
            "cited_evidence": ["ev-0001"],
        }
    }


def test_generate_writes_draft_and_reports_validation_errors(tmp_path):
    class SpecLoader:
        template_dir = "."

        def load_spec(self, preset):
            return SimpleNamespace(
                sections=[],
                required_sections=["Summary"],
                max_tool_rounds=1,
                reporter_prompts={
                    "system": "system",
                    "user": "user",
                    "forced_final": "final",
                },
            )

    class FakeLLM:
        def bind_tools(self, tools):
            return self

    report = "# AAPL Report\n## Summary\nConclusion [ev-0001]"
    generator = _generator()
    generator.llm_generator = SpecLoader()
    generator._build_tools = lambda *args: []
    generator._init_llm = lambda: FakeLLM()
    generator._build_prompt_template = lambda *args, **kwargs: _prompt()
    generator._run_graph = lambda **kwargs: {
        "content": {"report": report},
        "metadata": {"model_requests": 1},
    }
    ctx = SimpleNamespace(
        ticker="AAPL",
        run_dir=tmp_path,
        shared_state={},
        evidence=SimpleNamespace(evidence_ids={"ev-0001"}),
        prior_outputs={},
    )

    result = generator.generate(
        ctx=ctx,
        pm_decision=None,
        lang="en-US",
        preset="test",
    )

    assert result["draft_report"] == report
    assert Path(result["draft_path"]).read_text(encoding="utf-8") == report
    assert result["validation_errors"] == []
    assert result["required_sections"] == ["Summary"]
    assert result["metadata"]["report_validation"]["status"] == "draft"
    assert result["metadata"]["report_validation"]["cited_evidence_ids"] == [
        "ev-0001"
    ]
    assert not list(tmp_path.glob("report/*_test_en-US_*.md"))


def test_tool_errors_are_logged_and_returned_to_the_model():
    llm = ScriptedToolLLM(
        bound_responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "failing_tool", "args": {}, "id": "call-failure"}
                ],
            ),
            AIMessage(content="# Report with data caveat"),
        ],
        final_response=AIMessage(content="# Unused"),
    )

    result = _run(_generator(), llm, [failing_tool])

    tool_results = [
        message
        for message in llm.bound_inputs[1]
        if isinstance(message, ToolMessage)
    ]
    assert result["content"]["report"] == "# Report with data caveat"
    assert len(tool_results) == 1
    assert "TOOL_ERROR: ValueError: tool failed" in tool_results[0].content


def test_evidence_tool_names_are_unique(tmp_path):
    from tradingagents.evidence.context.tools import create_evidence_tools
    from tradingagents.models.evidence import EvidenceManifest

    run_dir = tmp_path / "run"
    (run_dir / "raw").mkdir(parents=True)
    manifest = EvidenceManifest(
        run_id=run_dir.name,
        recipe_id="test",
        recipe_version="1",
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(),
        encoding="utf-8",
    )
    tools = create_evidence_tools(
        evidence_view=None,
        run_dir=str(run_dir),
    )

    names = [tool.name for tool in tools]
    assert len(names) == len(set(names))


def test_required_provider_evidence_types_excludes_role_produces():
    producer = RoleSpec(
        role_id="producer",
        display_name_key="test.producer",
        consumes=[],
        produces=["synthetic_type"],
        template="producer.j2",
    )
    consumer = RoleSpec(
        role_id="consumer",
        display_name_key="test.consumer",
        consumes=["synthetic_type", "provider_only"],
        produces=[],
        template="consumer.j2",
    )
    recipe = SimpleNamespace(
        team=SimpleNamespace(
            analysts=["consumer", "producer"],
            project_manager="pm",
        ),
        roles={
            "consumer": consumer,
            "producer": producer,
            "pm": RoleSpec(
                role_id="pm",
                display_name_key="test.pm",
                consumes=[],
                produces=["final_report"],
                template="pm.j2",
            ),
        },
    )

    assert _required_provider_evidence_types(recipe) == {"provider_only"}


def test_project_manager_runs_each_configured_reporter_through_runner():
    reporter_spec = SimpleNamespace(role_id="report_generator")
    ctx = SimpleNamespace(
        recipe=SimpleNamespace(
            team=SimpleNamespace(report_generator=["report_generator"]),
            roles={"report_generator": reporter_spec},
        ),
        shared_state={},
    )
    reporter_output = object()
    calls = []

    def run_role(spec, parent_ctx, state=None):
        calls.append((spec, parent_ctx))
        return reporter_output

    ctx.shared_state["role_runner"] = SimpleNamespace(run=run_role)

    outputs = ProjectManager().run_reporters(ctx)

    assert outputs == [reporter_output]
    assert calls == [(reporter_spec, ctx)]


def _pm_workflow_ctx(tmp_path, analysts, reporter_spec):
    return SimpleNamespace(
        run_id=tmp_path.name,
        run_dir=tmp_path,
        ticker="AAPL",
        lang="en-US",
        recipe=SimpleNamespace(
            team=SimpleNamespace(
                analysts=[spec.role_id for spec in analysts],
                report_generator=[reporter_spec.role_id],
            ),
            roles={
                **{spec.role_id: spec for spec in analysts},
                reporter_spec.role_id: reporter_spec,
            },
        ),
        evidence=SimpleNamespace(evidence_ids={"ev-0001"}),
        prior_outputs={},
        shared_state={
            "role_runner": None,
            "role_output_persister": None,
        },
    )


def _approved_review():
    return RoleOutput(
        role_id="project_manager",
        stance="neutral",
        narrative="review ok",
        cited_evidence=["ev-0001"],
        fields={
            "verdict": "approved",
            "review_schema_version": 2,
            "issues": [],
            "analytical_bias": "neutral",
            "confidence": "medium",
            "section_patches": [],
            "literal_replacements": [],
            "data_gaps": [],
            "review_summary": "review ok",
            "forbidden_terms": {},
            "disclosure_groups": [],
        },
    )


def test_project_manager_runs_analysts_reporters_review_and_finalize(tmp_path):
    producer = RoleSpec(
        role_id="producer",
        display_name_key="test.producer",
        consumes=[],
        produces=["market_analysis"],
        template="producer.j2",
    )
    consumer = RoleSpec(
        role_id="consumer",
        display_name_key="test.consumer",
        consumes=["market_analysis"],
        produces=[],
        template="consumer.j2",
    )
    reporter_spec = SimpleNamespace(role_id="report_generator")
    events = []

    class FakeRoleRunner:
        def run(self, spec, parent_ctx, state=None):
            events.append((spec.role_id, "run"))
            if spec.role_id == "report_generator":
                output = RoleOutput(
                    role_id=spec.role_id,
                    narrative="draft",
                    fields={
                        "draft_report": "# AAPL\n\n## Summary\n\nConclusion [ev-0001]",
                        "required_sections": [],
                        "validation_errors": [],
                        "preset": "us-simple",
                        "report_metadata": {
                            "report_validation": {
                                "cited_evidence_ids": ["ev-0001"]
                            }
                        },
                    },
                )
            else:
                output = RoleOutput(role_id=spec.role_id, narrative="analysis")
            parent_ctx.prior_outputs[spec.role_id] = output
            return output

    ctx = _pm_workflow_ctx(tmp_path, [consumer, producer], reporter_spec)
    ctx.shared_state["role_runner"] = FakeRoleRunner()
    ctx.shared_state["role_output_persister"] = lambda role_id, output: events.append(
        ("persist", role_id)
    )

    manager = ProjectManager()
    review = _approved_review()

    def fake_review(ctx_arg, draft, errors, review_notes=None):
        events.append(("review", "project_manager"))
        assert draft.startswith("# AAPL")
        assert errors == []
        return review

    manager.review_report = fake_review

    final = manager.run_team(ctx)

    assert events == [
        ("producer", "run"),
        ("consumer", "run"),
        ("report_generator", "run"),
        ("review", "project_manager"),
        ("persist", "project_manager"),
    ]
    assert final.role_id == "project_manager"
    assert final.fields["generated_files"]
    assert final.fields["citations"] == [
        ("ev-0001", "conclusion"),
        ("ev-0001", "report_generator"),
    ]
    assert any(path.endswith(".md") for path in final.fields["generated_files"])
    assert (tmp_path / "outputs" / "report_review.json").exists()


def test_project_manager_reuses_cached_review_and_refinalizes(tmp_path):
    analyst_spec = RoleSpec(
        role_id="analyst",
        display_name_key="test.analyst",
        template="analyst.j2",
    )
    reporter_spec = SimpleNamespace(role_id="report_generator")
    calls = []

    class FakeRoleRunner:
        def run(self, spec, parent_ctx, state=None):
            calls.append(spec.role_id)
            if spec.role_id == "report_generator":
                output = RoleOutput(
                    role_id=spec.role_id,
                    narrative="draft",
                    fields={
                        "draft_report": "# AAPL\n\n## Summary\n\nConclusion [ev-0001]",
                        "required_sections": [],
                        "validation_errors": [],
                        "preset": "us-simple",
                        "report_metadata": {
                            "report_validation": {
                                "cited_evidence_ids": ["ev-0001"]
                            }
                        },
                    },
                )
            else:
                output = RoleOutput(role_id=spec.role_id, narrative="analysis")
            parent_ctx.prior_outputs[spec.role_id] = output
            return output

    ctx = _pm_workflow_ctx(tmp_path, [analyst_spec], reporter_spec)
    ctx.shared_state["role_runner"] = FakeRoleRunner()
    ctx.shared_state["role_output_persister"] = lambda *_: pytest.fail(
        "cached PM review must not be persisted again"
    )

    manager = ProjectManager()
    manager.review_report = lambda *args, **kwargs: pytest.fail(
        "cached review must not trigger a new PM review"
    )

    cached_review = _approved_review()
    cached_review.fields["draft_sha256"] = ProjectManager._text_digest(
        "# AAPL\n\n## Summary\n\nConclusion [ev-0001]"
    )
    final = manager.run_team(ctx, cached_decision=cached_review)

    assert calls == ["analyst", "report_generator"]
    assert ctx.prior_outputs["project_manager"] is final
    assert final.fields["generated_files"]
    assert final.fields["citations"] == [
        ("ev-0001", "conclusion"),
        ("ev-0001", "report_generator"),
    ]


def test_project_manager_reruns_review_when_cached_draft_is_stale(tmp_path):
    analyst_spec = RoleSpec(
        role_id="analyst",
        display_name_key="test.analyst",
        template="analyst.j2",
    )
    reporter_spec = SimpleNamespace(role_id="report_generator")
    calls = []

    class FakeRoleRunner:
        def run(self, spec, parent_ctx, state=None):
            calls.append(spec.role_id)
            if spec.role_id == "report_generator":
                output = RoleOutput(
                    role_id=spec.role_id,
                    narrative="draft",
                    fields={
                        "draft_report": "# AAPL\n\n## Summary\n\nConclusion [ev-0001]",
                        "required_sections": [],
                        "validation_errors": [],
                        "preset": "us-simple",
                        "report_metadata": {
                            "report_validation": {
                                "cited_evidence_ids": ["ev-0001"]
                            }
                        },
                    },
                )
            else:
                output = RoleOutput(role_id=spec.role_id, narrative="analysis")
            parent_ctx.prior_outputs[spec.role_id] = output
            return output

    ctx = _pm_workflow_ctx(tmp_path, [analyst_spec], reporter_spec)
    ctx.shared_state["role_runner"] = FakeRoleRunner()
    persisted = []
    ctx.shared_state["role_output_persister"] = lambda role_id, output: persisted.append(
        role_id
    )

    manager = ProjectManager()
    reruns = []

    def fake_review(*args, **kwargs):
        reruns.append(True)
        review = _approved_review()
        review.fields["draft_sha256"] = ProjectManager._text_digest(
            "# AAPL\n\n## Summary\n\nConclusion [ev-0001]"
        )
        return review

    manager.review_report = fake_review

    cached_review = _approved_review()
    cached_review.fields["draft_sha256"] = "stale-draft-digest"
    final = manager.run_team(ctx, cached_decision=cached_review)

    assert reruns == [True]
    assert persisted == ["project_manager"]
    assert final.fields["generated_files"]


def test_project_manager_orders_analysts_by_declared_dependencies():
    consumer = RoleSpec(
        role_id="consumer",
        display_name_key="test.consumer",
        consumes=["market_analysis"],
        produces=["final_analysis"],
        template="consumer.j2",
    )
    producer = RoleSpec(
        role_id="producer",
        display_name_key="test.producer",
        consumes=[],
        produces=["market_analysis"],
        template="producer.j2",
    )
    independent = RoleSpec(
        role_id="independent",
        display_name_key="test.independent",
        consumes=[],
        produces=["sentiment_analysis"],
        template="independent.j2",
    )
    independent_consumer = RoleSpec(
        role_id="independent_consumer",
        display_name_key="test.independent_consumer",
        consumes=["sentiment_analysis"],
        produces=[],
        template="independent_consumer.j2",
    )
    recipe = SimpleNamespace(
        team=SimpleNamespace(
            analysts=[
                "consumer",
                "producer",
                "independent",
                "independent_consumer",
            ],
        ),
        roles={
            "consumer": consumer,
            "producer": producer,
            "independent": independent,
            "independent_consumer": independent_consumer,
        },
    )

    ordered = ProjectManager._ordered_analyst_specs(recipe)

    assert [spec.role_id for spec in ordered] == [
        "producer",
        "independent",
        "independent_consumer",
        "consumer",
    ]


def test_project_manager_fails_on_analyst_dependency_cycle():
    first = RoleSpec(
        role_id="first",
        display_name_key="test.first",
        consumes=["second_output"],
        produces=["first_output"],
        template="first.j2",
    )
    second = RoleSpec(
        role_id="second",
        display_name_key="test.second",
        consumes=["first_output"],
        produces=["second_output"],
        template="second.j2",
    )
    recipe = SimpleNamespace(
        team=SimpleNamespace(analysts=["first", "second"]),
        roles={"first": first, "second": second},
    )

    with pytest.raises(RuntimeError, match="dependency cycle"):
        ProjectManager._ordered_analyst_specs(recipe)


def test_project_manager_stops_before_review_when_reporter_fails(tmp_path):
    reporter_spec = SimpleNamespace(role_id="report_generator")
    events = []

    class FailingReporterRunner:
        def run(self, spec, parent_ctx, state=None):
            events.append(("run", spec.role_id))
            raise RuntimeError("reporter failed")

    ctx = _pm_workflow_ctx(tmp_path, [], reporter_spec)
    ctx.shared_state["role_runner"] = FailingReporterRunner()
    ctx.shared_state["role_output_persister"] = lambda *_: events.append(
        ("persist", "project_manager")
    )
    manager = ProjectManager()
    manager.review_report = lambda *args, **kwargs: pytest.fail(
        "PM review must not run after reporter failure"
    )

    with pytest.raises(RuntimeError, match="reporter failed"):
        manager.run_team(ctx)

    assert events == [("run", "report_generator")]


def test_analyst_failure_stops_pm_and_reporter_steps():
    analyst_spec = RoleSpec(
        role_id="analyst",
        display_name_key="test.analyst",
        template="analyst.j2",
    )
    events = []

    class FailingRoleRunner:
        def run(self, spec, parent_ctx, state=None):
            events.append(("run", spec.role_id))
            raise RuntimeError("analyst failed")

    ctx = SimpleNamespace(
        recipe=SimpleNamespace(
            team=SimpleNamespace(
                analysts=["analyst"],
                report_generator=["report_generator"],
            ),
            roles={
                "analyst": analyst_spec,
                "report_generator": SimpleNamespace(role_id="report_generator"),
            },
        ),
        prior_outputs={},
        shared_state={
            "role_runner": FailingRoleRunner(),
            "role_output_persister": lambda *_: events.append(("persist", "pm")),
        },
    )
    manager = ProjectManager()
    manager.analyze = lambda _: pytest.fail("PM must not run after analyst failure")

    with pytest.raises(RuntimeError, match="analyst failed"):
        manager.run_team(ctx)

    assert events == [("run", "analyst")]


def test_project_manager_finalize_failure_persists_review_metadata(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRADINGAGENTS_VALIDATION_BLOCKING", "1")

    reporter_spec = SimpleNamespace(role_id="report_generator")

    class FakeRoleRunner:
        def run(self, spec, parent_ctx, state=None):
            output = RoleOutput(
                role_id=spec.role_id,
                narrative="draft",
                fields={
                    "draft_report": "# AAPL\n\n## Summary\n\nConclusion [ev-9999]",
                    "required_sections": [],
                    "validation_errors": [],
                    "preset": "us-simple",
                },
            )
            parent_ctx.prior_outputs[spec.role_id] = output
            return output

    ctx = _pm_workflow_ctx(tmp_path, [], reporter_spec)
    ctx.shared_state["role_runner"] = FakeRoleRunner()
    ctx.shared_state["role_output_persister"] = lambda *_: None
    manager = ProjectManager()
    manager.review_report = lambda *args, **kwargs: _approved_review()

    with pytest.raises(ReportValidationError, match="unknown evidence citations"):
        manager.run_team(ctx)

    review_path = tmp_path / "outputs" / "report_review.json"
    assert review_path.exists()
    assert "unknown evidence citations" in review_path.read_text(encoding="utf-8")


def test_reporter_specs_resolve_from_team_or_single_pm_inline_config():
    class FakeI18n:
        def t(self, key, **kwargs):
            return key.format(**kwargs)

    team_reporter = RoleSpec(
        role_id="report_generator",
        display_name_key="report.sections.report_generator",
        template="report/us/simple/report_spec.yaml",
    )
    team_recipe = SimpleNamespace(
        team=SimpleNamespace(
            project_manager="project_manager",
            report_generator=["report_generator"],
        ),
        roles={
            "project_manager": SimpleNamespace(args={}),
            "report_generator": team_reporter,
        },
    )
    assert _resolve_reporter_specs(team_recipe, FakeI18n()) == [team_reporter]

    team_recipe.team.report_generator.append("report_generator")
    with pytest.raises(ValueError, match="duplicate_reporter_role"):
        _resolve_reporter_specs(team_recipe, FakeI18n())

    inline_recipe = SimpleNamespace(
        team=SimpleNamespace(project_manager="project_manager", report_generator=[]),
        roles={
            "project_manager": SimpleNamespace(
                args={
                    "reporters": [
                        {
                            "preset": "us-simple",
                            "template_dir": "templates/report/us/simple",
                        }
                    ]
                }
            )
        },
    )
    inline_specs = _resolve_reporter_specs(inline_recipe, FakeI18n())

    assert len(inline_specs) == 1
    assert inline_specs[0].role_id == "report_generator"
    assert inline_specs[0].args["preset"] == "us-simple"

    inline_recipe.roles["project_manager"].args["reporters"].append(
        {"preset": "us-professional"}
    )
    with pytest.raises(ValueError, match="multiple_inline_reporters_unsupported"):
        _resolve_reporter_specs(inline_recipe, FakeI18n())


def test_role_runner_caches_output_and_updates_parent_context(tmp_path):
    class FakeRole:
        role_id = "fake_analyst"
        template = "fake_role.j2"
        calls = 0

        def configure(self, args):
            self.args = args

        def prepare_context(self, ctx):
            return {"ticker": ctx.ticker}

        def analyze(self, ctx):
            type(self).calls += 1
            assert ctx.shared_state["llm_client"] == "fake-client"
            assert ctx.shared_state["langchain_llm"] == "fake-chat-model"
            return RoleOutput(
                role_id=self.role_id,
                narrative="complete",
            )

    class FakePluginManager:
        def get(self, plugin_type, role_id):
            assert plugin_type == "role"
            assert role_id == "fake_analyst"
            return FakeRole

    class FakeStateManager:
        def __init__(self):
            self.outputs = {}

        def load_output(self, role_id):
            return self.outputs.get(role_id)

        def save_output(self, role_id, output):
            self.outputs[role_id] = output

    class FakeRenderer:
        def validate_variables(self, template, variables):
            assert template == "fake_role.j2"
            assert {"ticker", "output_language"} <= variables

        def render(self, template, context):
            return f"{template}:{context['ticker']}"

    class FakePersister:
        def __init__(self):
            self.saved = []

        def save(self, *args):
            self.saved.append(args)

    class FakeLogger:
        def info(self, message):
            pass

        def error(self, message):
            pass

    class FakeI18n:
        def t(self, key, **kwargs):
            return key

    class FakeResolvedConfig:
        def to_runtime_dict(self):
            return {"model": "fake-model"}

    class FakeLLMService:
        def resolve(self, tier):
            return FakeResolvedConfig()

        def client(self, tier):
            return "fake-client"

        def chat_model(self, tier):
            return "fake-chat-model"

    spec = RoleSpec(
        role_id="fake_analyst",
        display_name_key="analyst.fake",
        consumes=[],
        produces=["fake_output"],
        template="fake_role.j2",
    )
    parent_ctx = AnalystContext(
        run_id="run-1",
        run_dir=tmp_path,
        ticker="AAPL",
        lang="en-US",
        recipe=SimpleNamespace(),
        evidence=object(),
    )
    state_manager = FakeStateManager()
    persister = FakePersister()
    runner = RoleRunner(
        plugin_manager=FakePluginManager(),
        state_manager=state_manager,
        renderer=FakeRenderer(),
        persister=persister,
        llm_service=FakeLLMService(),
        output_language="English",
        ticker="AAPL",
        i18n=FakeI18n(),
        logger=FakeLogger(),
    )

    first_state = {"role_outputs": []}
    first_output = runner.run(spec, parent_ctx, state=first_state)
    second_state = {"role_outputs": []}
    cached_output = runner.run(spec, parent_ctx, state=second_state)

    assert first_output is cached_output
    assert FakeRole.calls == 1
    assert first_state["role_outputs"] == [first_output]
    assert second_state["role_outputs"] == [first_output]
    assert parent_ctx.prior_outputs["fake_analyst"] is first_output
    assert len(persister.saved) == 1


def test_report_role_returns_draft_without_writing_final_files(tmp_path):
    draft_file = tmp_path / "report" / "draft_AAPL_us-simple_zh-CN.md"
    draft_file.parent.mkdir()
    draft_file.write_text("# Draft", encoding="utf-8")

    class FakeGenerator:
        def generate(self, **kwargs):
            return {
                "draft_path": str(draft_file),
                "draft_report": "# Draft",
                "validation_errors": [],
                "required_sections": ["Summary"],
                "preset": "us-simple",
                "metadata": {},
                "sections": {},
            }

    ctx = SimpleNamespace(
        shared_state={"langchain_llm": object()},
        run_dir=tmp_path,
        run_id=tmp_path.name,
        lang="zh-CN",
        prior_outputs={},
        model_config={},
    )
    role = ReportGenerator(ReportConfig(template_dir="templates/report/us/simple"))
    role.langgraph_generator = FakeGenerator()

    result = role.analyze(ctx)

    assert result.fields["draft_report"] == "# Draft"
    assert result.fields["draft_path"] == str(draft_file)
    assert result.fields["required_sections"] == ["Summary"]
    assert result.fields["generated_files"] == []
    assert not list(tmp_path.rglob("*.report"))


def test_role_runner_skips_prompt_persistence_for_self_managed_role(tmp_path):
    class OwnPromptRole:
        role_id = "report_generator"
        manages_own_prompt = True
        template = "report/us/simple/report_spec.yaml"

        def configure(self, args):
            pass

        def prepare_context(self, ctx):
            return {}

        def analyze(self, ctx):
            return RoleOutput(role_id=self.role_id, narrative="done")

    class FakePluginManager:
        def get(self, plugin_type, role_id):
            return OwnPromptRole

    class FakeStateManager:
        def load_output(self, role_id):
            return None

        def save_output(self, role_id, output):
            pass

    class FailPersister:
        def save(self, *args):
            pytest.fail("self-managed role must not use generic prompt persistence")

    class FakeI18n:
        def t(self, key, **kwargs):
            return key

    class FakeLogger:
        def info(self, message):
            pass

        def error(self, message):
            pass

    class FakeResolvedConfig:
        def to_runtime_dict(self):
            return {}

    class FakeLLMService:
        def resolve(self, tier):
            return FakeResolvedConfig()

        def client(self, tier):
            return object()

        def chat_model(self, tier):
            return object()

    spec = RoleSpec(
        role_id="report_generator",
        display_name_key="report.analyst_views.report_generator",
        template="report/us/simple/report_spec.yaml",
    )
    parent_ctx = AnalystContext(
        run_id="run-1",
        run_dir=tmp_path,
        ticker="AAPL",
        lang="en-US",
        recipe=SimpleNamespace(),
        evidence=object(),
    )
    runner = RoleRunner(
        plugin_manager=FakePluginManager(),
        state_manager=FakeStateManager(),
        renderer=SimpleNamespace(),
        persister=FailPersister(),
        llm_service=FakeLLMService(),
        output_language="English",
        ticker="AAPL",
        i18n=FakeI18n(),
        logger=FakeLogger(),
    )

    output = runner.run(spec, parent_ctx)

    assert output.role_id == "report_generator"


def test_pm_and_report_citations_are_filtered_and_collected():
    class FakeLogger:
        def __init__(self):
            self.warnings = []

        def warning(self, message):
            self.warnings.append(message)

    class FakeI18n:
        def t(self, key, **kwargs):
            return f"{key}:{kwargs['fake_ids']}"

    pm_output = RoleOutput(
        role_id="project_manager",
        cited_evidence=["ev-0001", "ev-9999"],
    )
    reporter_output = RoleOutput(
        role_id="report_generator",
        fields={
            "report_metadata": {
                "report_validation": {
                    "cited_evidence_ids": ["ev-0001", "ev-8888"],
                }
            }
        },
    )
    logger = FakeLogger()

    citations = collect_citation_records(
        pm_output,
        [reporter_output],
        {"ev-0001"},
        logger,
        FakeI18n(),
    )

    assert citations == [
        ("ev-0001", "conclusion"),
        ("ev-0001", "report_generator"),
    ]
    assert pm_output.cited_evidence == ["ev-0001"]
    assert len(logger.warnings) == 2


def test_collect_citation_records_uses_final_report_when_supplied():
    class FakeLogger:
        def __init__(self):
            self.warnings = []

        def warning(self, message):
            self.warnings.append(message)

    class FakeI18n:
        def t(self, key, **kwargs):
            return f"{key}:{kwargs['fake_ids']}"

    pm_output = RoleOutput(role_id="project_manager", cited_evidence=["ev-0001"])
    reporter_output = RoleOutput(
        role_id="report_generator",
        fields={
            "report_metadata": {
                "report_validation": {"cited_evidence_ids": ["ev-0001"]}
            }
        },
    )
    logger = FakeLogger()
    citations = collect_citation_records(
        pm_output,
        [reporter_output],
        {"ev-0001", "ev-0009"},
        logger,
        FakeI18n(),
        final_report="body cites [ev-0001] and patched [ev-0009]",
    )
    assert ("ev-0009", "report_generator") in citations
    assert ("ev-0001", "report_generator") in citations
    assert logger.warnings == []


def test_generator_requires_injected_chat_model():
    with pytest.raises(RuntimeError, match="injected chat_model"):
        _generator()._init_llm()

    sentinel = object()
    generator = LangGraphReportGenerator(
        llm_client=None,
        model_config={},
        template_dir=".",
        chat_model=sentinel,
    )
    assert generator._init_llm() is sentinel


def test_create_rate_limited_chat_openai_uses_runtime_config(monkeypatch):
    from tradingagents.llm import langchain_client

    captured = {}

    def fake_chat_openai(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(
        langchain_client, "RateLimitedChatOpenAI", fake_chat_openai
    )
    monkeypatch.setattr(
        "tradingagents.config.settings.get_env_settings",
        lambda: SimpleNamespace(
            llm_base_url="https://example.invalid/v1",
            llm_api_key=None,
            llm_model="env-model",
        ),
    )

    langchain_client.create_rate_limited_chat_openai(
        {
            "model": "test-model",
            "rpm": 12,
            "max_retries": 2,
            "retry_delay": 1.5,
            "timeout": 300,
            "rate_limit_key": "openai",
        }
    )

    assert captured["model"] == "test-model"
    assert captured["max_retries"] == 0
    assert captured["rate_limit_rpm"] == 12
    assert captured["rate_limit_retries"] == 2
    assert captured["rate_limit_retry_delay"] == 1.5
    assert captured["timeout"] == 300
    assert captured["rate_limit_key"] == "openai"


def test_langchain_client_throttles_and_retries_rate_limit_errors(monkeypatch):
    from langchain_core.messages import HumanMessage
    from langchain_openai import ChatOpenAI

    from tradingagents.llm import langchain_client

    class FakeLimiter:
        def __init__(self):
            self.waits = 0

        def wait(self):
            self.waits += 1

    limiter = FakeLimiter()
    attempts = []
    delays = []

    def fake_generate(self, messages, stop=None, run_manager=None, **kwargs):
        attempts.append(messages)
        if len(attempts) == 1:
            raise RuntimeError("Error code: 429 rate_limit")
        return "response"

    monkeypatch.setattr(
        langchain_client,
        "get_limiter",
        lambda key, rpm: limiter,
    )
    monkeypatch.setattr(ChatOpenAI, "_generate", fake_generate)
    monkeypatch.setattr(langchain_client.time, "sleep", delays.append)

    client = langchain_client.RateLimitedChatOpenAI(
        api_key="test-key",
        base_url="https://example.invalid/v1",
        model="test-model",
        max_retries=0,
        rate_limit_retries=1,
        rate_limit_retry_delay=2,
    )
    result = client._generate([HumanMessage(content="test")])

    assert result == "response"
    assert len(attempts) == 2
    assert limiter.waits == 2
    assert delays == [2]


def test_langchain_client_does_not_retry_non_rate_limit_errors(monkeypatch):
    from langchain_openai import ChatOpenAI

    from tradingagents.llm import langchain_client

    class FakeLimiter:
        waits = 0

        def wait(self):
            self.waits += 1

    limiter = FakeLimiter()
    attempts = []

    def fake_generate(self, messages, stop=None, run_manager=None, **kwargs):
        attempts.append(messages)
        raise RuntimeError("invalid request")

    monkeypatch.setattr(
        langchain_client,
        "get_limiter",
        lambda key, rpm: limiter,
    )
    monkeypatch.setattr(ChatOpenAI, "_generate", fake_generate)
    client = langchain_client.RateLimitedChatOpenAI(
        api_key="test-key",
        base_url="https://example.invalid/v1",
        model="test-model",
        max_retries=0,
        rate_limit_retries=2,
        rate_limit_retry_delay=0,
    )

    with pytest.raises(RuntimeError, match="invalid request"):
        client._generate([])

    assert len(attempts) == 1
    assert limiter.waits == 1

def test_validate_report_accepts_numeric_required_sections_in_any_language():
    report = (
        "# ANT Report\n"
        "## 1. Core View & Uncertainty\n"
        "## 2. Fundamentals & Valuation\n"
        "Conclusion [ev-0001]"
    )

    errors = validate_report(
        report,
        required_sections=["1", "2"],
        evidence_ids={"ev-0001"},
    )

    assert errors == []


def test_validate_report_flags_missing_numeric_section():
    report = "# ANT Report\n## 1. Core View & Uncertainty\n[ev-0001]"

    errors = validate_report(
        report,
        required_sections=["1", "2"],
        evidence_ids={"ev-0001"},
    )

    assert errors == ["missing required section: 2"]


def test_validate_report_numeric_section_matches_subsection_number():
    report = (
        "# ANT Report\n"
        "## 1. Core View & Uncertainty\n"
        "### 1.2 Detail\n"
        "[ev-0001]"
    )

    errors = validate_report(
        report,
        required_sections=["1.2"],
        evidence_ids={"ev-0001"},
    )

    assert errors == []


def test_validate_report_accepts_analytical_stance_disclosure_alias():
    report = (
        "# ANT Report\n"
        "## 1. Core View & Uncertainty\n"
        "Analytical Stance: Cautious\n"
        "Conclusion [ev-0001]"
    )

    errors = validate_report(
        report,
        required_sections=["1"],
        evidence_ids={"ev-0001"},
        disclosure_groups=[
            [
                "分析倾向",
                "Analytical Bias",
                "Analytical Stance",
                "Investment Stance",
            ]
        ],
    )

    assert errors == []

def test_validate_report_accepts_analysis_tendency_disclosure_alias():
    report = (
        "# NVDA Report\n"
        "## 1. Core View & Uncertainties\n"
        "**Analysis Tendency:** Cautious / Bearish Lean\n"
        "Conclusion [ev-0001]"
    )

    errors = validate_report(
        report,
        required_sections=["1"],
        evidence_ids={"ev-0001"},
        disclosure_groups=[
            [
                "分析倾向",
                "Analytical Bias",
                "Analytical Stance",
                "Analysis Tendency",
            ]
        ],
    )

    assert errors == []

def test_validate_report_accepts_analysis_bias_disclosure_alias():
    report = (
        "# NVDA Report\n"
        "## 1. Core View & Uncertainties\n"
        "**Analysis Bias:** Cautious / Bearish Lean\n"
        "Conclusion [ev-0001]"
    )

    errors = validate_report(
        report,
        required_sections=["1"],
        evidence_ids={"ev-0001"},
        disclosure_groups=[
            [
                "分析倾向",
                "Analytical Bias",
                "Analytical Stance",
                "Analysis Bias",
                "Analysis Tendency",
            ]
        ],
    )

    assert errors == []
