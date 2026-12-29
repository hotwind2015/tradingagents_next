"""PM 分析师编排模式测试。"""

from __future__ import annotations

import json
import time
from types import SimpleNamespace

from tradingagents.models.recipe import RoleSpec
from tradingagents.roles.base import RoleOutput
from tradingagents.roles.project_manager import ProjectManager


def _spec(role_id: str, consumes: list[str], produces: list[str]) -> RoleSpec:
    return RoleSpec(
        role_id=role_id,
        display_name_key=f"test.{role_id}",
        consumes=consumes,
        produces=produces,
        template=f"{role_id}.j2",
    )


def _recipe(analysts: list[RoleSpec]) -> SimpleNamespace:
    return SimpleNamespace(
        team=SimpleNamespace(
            analysts=[spec.role_id for spec in analysts],
        ),
        roles={spec.role_id: spec for spec in analysts},
    )


def test_analyst_levels_respect_dependencies_and_team_order():
    a = _spec("a", [], ["a_out"])
    b = _spec("b", [], ["b_out"])
    c = _spec("c", ["a_out"], ["c_out"])
    d = _spec("d", ["b_out"], ["d_out"])
    e = _spec("e", ["c_out", "d_out"], ["e_out"])

    levels = ProjectManager._analyst_levels(_recipe([a, b, c, d, e]))

    assert [[spec.role_id for spec in level] for level in levels] == [
        ["a", "b"],
        ["c", "d"],
        ["e"],
    ]


class _TimedRunner:
    def __init__(self, delay: float = 0.08):
        self.delay = delay
        self.started: dict[str, float] = {}
        self.finished: dict[str, float] = {}
        self.seen_outputs: dict[str, set[str]] = {}

    def run(self, spec, parent_ctx, state=None):
        self.started[spec.role_id] = time.perf_counter()
        self.seen_outputs[spec.role_id] = set(parent_ctx.prior_outputs)
        time.sleep(self.delay)
        self.finished[spec.role_id] = time.perf_counter()
        parent_ctx.prior_outputs[spec.role_id] = object()
        return None


def test_batch_runs_independent_analysts_concurrently():
    a = _spec("a", [], ["a_out"])
    b = _spec("b", [], ["b_out"])
    runner = _TimedRunner()
    ctx = SimpleNamespace(
        prior_outputs={},
        shared_state={"role_runner": runner},
    )

    ProjectManager()._run_analyst_batch(
        ctx,
        [a, b],
        max_parallel=2,
        state=None,
        batch_index=1,
        batch_total=1,
    )

    assert abs(runner.started["a"] - runner.started["b"]) < runner.delay
    assert set(runner.started) == {"a", "b"}


def test_run_team_auto_mode_runs_batches(tmp_path):
    a = _spec("a", [], ["a_out"])
    b = _spec("b", [], ["b_out"])
    reporter = RoleSpec(
        role_id="report_generator",
        display_name_key="test.report_generator",
        template="report.j2",
    )
    recipe = SimpleNamespace(
        team=SimpleNamespace(
            analysts=["a", "b"],
            project_manager="project_manager",
            report_generator=["report_generator"],
        ),
        roles={
            "a": a,
            "b": b,
            "report_generator": reporter,
        },
    )
    calls: list[str] = []

    class FakeRunner:
        def run(self, spec, parent_ctx, state=None):
            calls.append(spec.role_id)
            if spec.role_id == "report_generator":
                output = RoleOutput(
                    role_id=spec.role_id,
                    fields={
                        "draft_report": "# AAPL\n\n## Summary\n\nConclusion [ev-0001]",
                        "report_metadata": {
                            "report_validation": {
                                "cited_evidence_ids": ["ev-0001"]
                            }
                        },
                    },
                )
            else:
                output = RoleOutput(role_id=spec.role_id)
            parent_ctx.prior_outputs[spec.role_id] = output
            return output

    ctx = SimpleNamespace(
        run_id=tmp_path.name,
        run_dir=tmp_path,
        ticker="AAPL",
        lang="en-US",
        recipe=recipe,
        evidence=SimpleNamespace(evidence_ids={"ev-0001"}, items=[]),
        prior_outputs={},
        shared_state={"role_runner": FakeRunner()},
    )
    manager = ProjectManager()
    manager.configure(
        {
            "orchestration": {
                "analyst_mode": "auto",
                "max_parallel": 2,
                "respect_dependencies": True,
            }
        }
    )
    manager.review_report = lambda *args, **kwargs: RoleOutput(
        role_id="project_manager",
        fields={"verdict": "approved"},
    )
    manager.finalize_report = lambda *args, **kwargs: RoleOutput(
        role_id="project_manager",
        fields={},
    )

    final = manager.run_team(ctx)

    assert final.role_id == "project_manager"
    assert set(calls) == {"a", "b", "report_generator"}
    assert set(ctx.prior_outputs) >= {"a", "b", "report_generator", "project_manager"}
    assert (tmp_path / "outputs" / "data_feedback.json").is_file()
    plan = json.loads(
        (tmp_path / "outputs" / "orchestration_plan.json").read_text(
            encoding="utf-8"
        )
    )
    assert plan["mode"] == "auto"
    assert plan["max_parallel"] == 2
    assert plan["dependency_levels"] == [["a", "b"]]


def test_parallel_scheduler_waits_for_dependencies():
    a = _spec("a", [], ["a_out"])
    b = _spec("b", [], ["b_out"])
    c = _spec("c", ["a_out"], [])
    runner = _TimedRunner()
    ctx = SimpleNamespace(
        prior_outputs={},
        shared_state={"role_runner": runner},
    )
    dependencies = {
        "a": set(),
        "b": set(),
        "c": {"a"},
    }

    ProjectManager()._run_analysts_parallel(
        ctx,
        [a, b, c],
        dependencies,
        max_parallel=2,
        state=None,
    )

    assert "a" in runner.seen_outputs["c"]
    assert runner.started["c"] >= runner.finished["a"]
    assert runner.started["a"] < runner.finished["b"]
