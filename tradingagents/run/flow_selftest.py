"""离线流程回归矩阵与格式化报告。"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

from tradingagents.evidence.view import EvidenceView
from tradingagents.models.evidence import EvidenceItem, EvidenceManifest
from tradingagents.roles.base import RoleOutput
from tradingagents.roles.project_manager import ProjectManager
from tradingagents.run.adjustments import apply_data_ref_adjustment
from tradingagents.run.flow_status import inspect_run


@dataclass
class AssertionResult:
    name: str
    expected: Any
    actual: Any
    passed: bool


@dataclass
class ScenarioResult:
    scenario_id: str
    title: str
    status: str
    duration_ms: int
    assertions: list[AssertionResult] = field(default_factory=list)
    error: str | None = None
    artifacts: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["assertions"] = [asdict(item) for item in self.assertions]
        return payload


@dataclass
class SuiteResult:
    suite: str
    generated_at: str
    duration_ms: int
    scenarios: list[ScenarioResult] = field(default_factory=list)
    workdir: str = ""

    @property
    def summary(self) -> dict[str, int]:
        passed = sum(1 for item in self.scenarios if item.status == "passed")
        return {
            "total": len(self.scenarios),
            "passed": passed,
            "failed": len(self.scenarios) - passed,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "suite": self.suite,
            "generated_at": self.generated_at,
            "duration_ms": self.duration_ms,
            "workdir": self.workdir,
            "summary": self.summary,
            "scenarios": [item.to_dict() for item in self.scenarios],
        }


def _expect(name: str, actual: Any, expected: Any) -> AssertionResult:
    return AssertionResult(
        name=name,
        expected=expected,
        actual=actual,
        passed=actual == expected,
    )


def _expect_true(name: str, actual: Any) -> AssertionResult:
    return AssertionResult(
        name=name,
        expected=True,
        actual=bool(actual),
        passed=bool(actual),
    )


def _manifest(run_dir: Path, ticker: str = "TSLA") -> EvidenceView:
    raw_dir = run_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / "ev-0001.json").write_text(
        json.dumps(
            {
                "raw_payload": {
                    "归母净利润": 644782963.88,
                    "净利润": 759578483.47,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    item = EvidenceItem(
        evidence_id="ev-0001",
        evidence_type="fundamentals_raw",
        provider="selftest",
        method="fixture",
        summary="selftest evidence",
        raw_ref="raw/ev-0001.json",
        fetched_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
    )
    manifest = EvidenceManifest(
        run_id=run_dir.name,
        recipe_id="selftest",
        recipe_version="1",
        ticker=ticker,
        items=[item],
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(),
        encoding="utf-8",
    )
    return EvidenceView(manifest.items, raw_dir)


def _manifest_payload(
    run_dir: Path,
    payload: dict[str, Any],
    *,
    evidence_type: str = "news_raw",
    ticker: str = "TEST",
) -> EvidenceView:
    raw_dir = run_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / "ev-0001.json").write_text(
        json.dumps({"raw_payload": payload}, ensure_ascii=False),
        encoding="utf-8",
    )
    item = EvidenceItem(
        evidence_id="ev-0001",
        evidence_type=evidence_type,
        provider="selftest",
        method="fixture",
        summary="selftest evidence",
        raw_ref="raw/ev-0001.json",
        fetched_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
    )
    manifest = EvidenceManifest(
        run_id=run_dir.name,
        recipe_id="selftest",
        recipe_version="1",
        ticker=ticker,
        items=[item],
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(),
        encoding="utf-8",
    )
    return EvidenceView(manifest.items, raw_dir)


def _write_role(run_dir: Path, role_id: str, **fields: Any) -> None:
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True, exist_ok=True)
    payload = {
        "data_ref_validation": {"status": "verified", "downstream_allowed": True},
        **fields,
    }
    (outputs / f"{role_id}.json").write_text(
        RoleOutput(role_id=role_id, fields=payload).model_dump_json(indent=2),
        encoding="utf-8",
    )


def _write_plan(run_dir: Path, roles: list[str]) -> None:
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True, exist_ok=True)
    (outputs / "orchestration_plan.json").write_text(
        json.dumps({"analyst_order": roles}, ensure_ascii=False),
        encoding="utf-8",
    )


def _base_run(run_dir: Path, roles: list[str] | None = None) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "outputs").mkdir()
    (run_dir / "report").mkdir()
    _manifest(run_dir)
    _write_plan(run_dir, list(roles or ["market_analyst"]))


def _scenario_status_created(workdir: Path) -> tuple[list[AssertionResult], dict[str, str]]:
    run_dir = workdir / "run"
    run_dir.mkdir()
    status = inspect_run(run_dir)
    return [
        _expect("phase", status.phase, "created"),
        _expect("status", status.status, "pending"),
        _expect("next_action", status.next_action, "fetch_evidence"),
    ], {"run_dir": str(run_dir)}


def _scenario_status_partial(workdir: Path) -> tuple[list[AssertionResult], dict[str, str]]:
    run_dir = workdir / "run"
    _base_run(run_dir, ["market_analyst", "news_analyst", "fundamentals_analyst"])
    _write_role(run_dir, "market_analyst")
    _write_role(run_dir, "news_analyst")
    status = inspect_run(run_dir)
    return [
        _expect("phase", status.phase, "analysts"),
        _expect("status", status.status, "in_progress"),
        _expect("next_action", status.next_action, "run_analysts"),
        _expect_true("missing_role", status.roles["fundamentals_analyst"]["present"] is False),
    ], {"run_dir": str(run_dir)}


def _scenario_status_reporter(workdir: Path) -> tuple[list[AssertionResult], dict[str, str]]:
    run_dir = workdir / "run"
    _base_run(run_dir, ["market_analyst"])
    _write_role(run_dir, "market_analyst")
    status = inspect_run(run_dir)
    return [
        _expect("phase", status.phase, "reporter"),
        _expect("next_action", status.next_action, "run_reporter"),
    ], {"run_dir": str(run_dir)}


def _scenario_status_review(workdir: Path) -> tuple[list[AssertionResult], dict[str, str]]:
    run_dir = workdir / "run"
    _base_run(run_dir, ["market_analyst"])
    _write_role(run_dir, "market_analyst")
    _write_role(run_dir, "report_generator", draft_report="# draft")
    status = inspect_run(run_dir)
    return [
        _expect("phase", status.phase, "review"),
        _expect("next_action", status.next_action, "run_review"),
        _expect_true("reporter_ready", status.reporter["ready"]),
    ], {"run_dir": str(run_dir)}


def _scenario_status_finalize_failed(
    workdir: Path,
) -> tuple[list[AssertionResult], dict[str, str]]:
    run_dir = workdir / "run"
    _base_run(run_dir, ["market_analyst"])
    _write_role(run_dir, "market_analyst")
    _write_role(run_dir, "report_generator", draft_report="# draft")
    _write_role(
        run_dir,
        "project_manager",
        verdict="approved",
        review_schema_version=2,
        issues=[],
    )
    (run_dir / "outputs" / "report_review.json").write_text(
        json.dumps(
            {
                "attempt": 1,
                "review_id": "rr-0001",
                "status": "failed",
                "validation_errors": ["literal replacement left text"],
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "report" / "review_history.json").write_text(
        json.dumps(
            {
                "attempts": [
                    {"attempt": 1, "review_id": "rr-0001", "status": "failed"}
                ]
            }
        ),
        encoding="utf-8",
    )
    status = inspect_run(run_dir)
    return [
        _expect("phase", status.phase, "finalize"),
        _expect("status", status.status, "failed"),
        _expect("next_action", status.next_action, "inspect_finalize_error"),
        _expect_true(
            "last_error",
            bool(status.last_error and "literal replacement" in status.last_error),
        ),
    ], {"run_dir": str(run_dir)}


def _scenario_status_completed(workdir: Path) -> tuple[list[AssertionResult], dict[str, str]]:
    run_dir = workdir / "run"
    _base_run(run_dir, ["market_analyst"])
    _write_role(run_dir, "market_analyst")
    _write_role(run_dir, "report_generator", draft_report="# draft")
    _write_role(
        run_dir,
        "project_manager",
        verdict="approved",
        review_schema_version=2,
        issues=[],
    )
    final_path = run_dir / "report" / "final.md"
    final_path.write_text("# final", encoding="utf-8")
    (run_dir / "report" / "review_history.json").write_text(
        json.dumps(
            {
                "attempts": [
                    {"attempt": 1, "review_id": "rr-0001", "status": "passed"}
                ],
                "final": {
                    "path": str(final_path),
                    "sha256": "x",
                    "review_id": "rr-0001",
                    "attempt": 1,
                },
            }
        ),
        encoding="utf-8",
    )
    status = inspect_run(run_dir)
    return [
        _expect("phase", status.phase, "completed"),
        _expect("status", status.status, "completed"),
        _expect("next_action", status.next_action, "complete"),
    ], {"run_dir": str(run_dir)}


def _scenario_status_blocked(workdir: Path) -> tuple[list[AssertionResult], dict[str, str]]:
    run_dir = workdir / "run"
    _base_run(run_dir, ["market_analyst"])
    _write_role(
        run_dir,
        "market_analyst",
        data_ref_validation={"status": "rejected", "downstream_allowed": False},
    )
    status = inspect_run(run_dir)
    return [
        _expect("blocked_roles", status.blocked_roles, ["market_analyst"]),
        _expect("next_action", status.next_action, "adjust"),
    ], {"run_dir": str(run_dir)}


def _scenario_adjust_invalidates(workdir: Path) -> tuple[list[AssertionResult], dict[str, str]]:
    run_dir = workdir / "run"
    _base_run(run_dir, ["fundamentals_analyst", "research_manager", "trader", "risk_manager"])
    outputs = run_dir / "outputs"
    (outputs / "orchestration_plan.json").write_text(
        json.dumps(
            {
                "analyst_order": [
                    "fundamentals_analyst",
                    "research_manager",
                    "trader",
                    "risk_manager",
                ],
                "dependencies": {
                    "fundamentals_analyst": [],
                    "research_manager": ["fundamentals_analyst"],
                    "trader": ["research_manager"],
                    "risk_manager": ["research_manager", "trader"],
                },
            }
        ),
        encoding="utf-8",
    )
    _write_role(
        run_dir,
        "fundamentals_analyst",
        data_refs=[
            {
                "ref_id": "fund-001",
                "metric": "归属于母公司股东的净利润",
                "value": 7.60,
                "unit": "亿元",
                "period": "2026Q3",
                "basis": "attributable",
                "evidence_ids": ["ev-0001"],
                "quote": "归母净利润 644,782,963.88",
            }
        ],
    )
    for role_id in ("research_manager", "trader", "risk_manager", "report_generator", "project_manager"):
        (outputs / f"{role_id}.json").write_text("{}", encoding="utf-8")

    result = apply_data_ref_adjustment(
        run_dir,
        "fundamentals_analyst",
        "fund-001",
        "value",
        "6.45",
        "selftest adjustment",
        evidence_ids=["ev-0001"],
    )
    removed = {
        role_id
        for role_id in ("research_manager", "trader", "risk_manager", "report_generator", "project_manager")
        if not (outputs / f"{role_id}.json").exists()
    }
    return [
        _expect(
            "adjustment_status",
            result.get("adjustment", {}).get("status"),
            "applied",
        ),
        _expect("removed_downstream", sorted(removed), sorted({
            "research_manager",
            "trader",
            "risk_manager",
            "report_generator",
            "project_manager",
        })),
    ], {"run_dir": str(run_dir)}


def _scenario_validation_only_finalize(
    workdir: Path,
) -> tuple[list[AssertionResult], dict[str, str]]:
    run_dir = workdir / "run"
    _base_run(run_dir, ["market_analyst"])
    _write_role(run_dir, "market_analyst")
    _write_role(
        run_dir,
        "report_generator",
        draft_report=(
            "# report\n\n## 1. core\n\nvalue 147.6 亿元\n\n"
            "## 2. news\n\nvalue 147.6 亿元\n"
        ),
        required_sections=[],
        preset="default",
        draft_path=str(run_dir / "report" / "draft.md"),
    )
    reporter = RoleOutput.model_validate_json(
        (run_dir / "outputs" / "report_generator.json").read_text(encoding="utf-8")
    )
    review = RoleOutput(
        role_id="project_manager",
        fields={
            "verdict": "approved",
            "review_schema_version": 2,
            "issues": [],
            "section_patches": [],
            "literal_replacements": [
                {
                    "id": "lr-0001",
                    "scope": {
                        "mode": "section",
                        "section": "1. core",
                        "occurrence": "all",
                    },
                    "old": "147.6 亿元",
                    "new": "14.76 亿元",
                    "expected_occurrences": 1,
                }
            ],
            "forbidden_terms": {},
            "disclosure_groups": [],
            "analytical_bias": "neutral",
            "confidence": "medium",
        },
    )
    previous = os.environ.get("TRADINGAGENTS_VALIDATION_BLOCKING")
    os.environ["TRADINGAGENTS_VALIDATION_BLOCKING"] = "0"
    try:
        manager = ProjectManager()
        manager._find_reporter_output = lambda ctx: reporter
        ctx = SimpleNamespace(
            run_id=run_dir.name,
            run_dir=run_dir,
            ticker="TSLA",
            lang="zh-CN",
            evidence=EvidenceView(
                EvidenceManifest.model_validate_json(
                    (run_dir / "evidence_manifest.json").read_text(encoding="utf-8")
                ).items,
                run_dir / "raw",
            ),
            prior_outputs={"report_generator": reporter},
            model_tier="selftest",
            shared_state={},
        )
        result = manager.finalize_report(ctx, reporter.fields["draft_report"], review)
    finally:
        if previous is None:
            os.environ.pop("TRADINGAGENTS_VALIDATION_BLOCKING", None)
        else:
            os.environ["TRADINGAGENTS_VALIDATION_BLOCKING"] = previous
    audit = result.fields["report_metadata"]
    return [
        _expect("status", audit["status"], "passed"),
        _expect("validation_status", audit["validation"]["status"], "passed"),
        _expect_true("suppressed_errors", bool(audit["validation"]["suppressed_errors"])),
        _expect_true("generated_files", bool(result.fields["generated_files"])),
    ], {"run_dir": str(run_dir), "final": result.fields["generated_files"][0]}


def _scenario_data_refs_direct(workdir: Path) -> tuple[list[AssertionResult], dict[str, str]]:
    from tradingagents.evidence.data_refs import validate_output_data_refs

    run_dir = workdir / "run"
    run_dir.mkdir()
    view = _manifest_payload(
        run_dir,
        {
            "articles": [
                {"summary": "示例公司（TEST.SZ）跌6.38%，较历史高点回撤超70%"},
                {"summary": "首批千万级订单成功交付"},
            ]
        },
    )
    output = RoleOutput(
        role_id="news_analyst",
        fields={
            "data_refs": [
                {
                    "ref_id": "r_negative",
                    "metric": "涨跌幅",
                    "value": -6.38,
                    "unit": "%",
                    "period": "2026-12-26",
                    "basis": "company",
                    "evidence_ids": ["ev-0001"],
                    "quote": "示例公司（TEST.SZ）跌6.38%",
                },
                {
                    "ref_id": "r_approx",
                    "metric": "order_scale",
                    "value": 1000,
                    "unit": "万元",
                    "period": "2026-12-26",
                    "basis": "company",
                    "evidence_ids": ["ev-0001"],
                    "quote": "首批千万级订单成功交付",
                },
            ]
        },
    )
    validation = validate_output_data_refs(output, view, "news_analyst", log=False)
    return [
        _expect("status", validation["status"], "partial"),
        _expect("rejected", validation["rejected"], []),
        _expect("partial", sorted(validation["partial"]), ["r_approx", "r_negative"]),
        _expect_true("downstream_allowed", validation["downstream_allowed"]),
        _expect("threshold_claim_count", len(validation["threshold_claims"]), 1),
    ], {"run_dir": str(run_dir)}


def _scenario_data_refs_derived_strict(
    workdir: Path,
) -> tuple[list[AssertionResult], dict[str, str]]:
    from tradingagents.evidence.data_refs import validate_output_data_refs

    run_dir = workdir / "run"
    run_dir.mkdir()
    view = _manifest_payload(
        run_dir,
        {"归母净利润": 100000000.0},
        evidence_type="fundamentals_raw",
    )
    base_ref = {
        "ref_id": "base",
        "metric": "归母净利润",
        "value": 100000000.0,
        "unit": "元",
        "period": "2026Q3",
        "basis": "attributable",
        "evidence_ids": ["ev-0001"],
        "quote": "归母净利润 100000000.0",
    }
    good = RoleOutput(
        role_id="fundamentals_analyst",
        fields={
            "data_refs": [
                base_ref,
                {
                    "ref_id": "double",
                    "metric": "two_x",
                    "value": 200000000.0,
                    "unit": "元",
                    "period": "2026Q3",
                    "basis": "attributable",
                    "evidence_ids": ["ev-0001"],
                    "formula": "base * 2",
                    "inputs": ["base"],
                },
            ]
        },
    )
    good_validation = validate_output_data_refs(
        good, view, "fundamentals_analyst", log=False
    )
    bad = RoleOutput(
        role_id="fundamentals_analyst",
        fields={
            "data_refs": [
                base_ref,
                {
                    "ref_id": "wrong",
                    "metric": "two_x",
                    "value": 200000000.0,
                    "unit": "元",
                    "period": "2026Q3",
                    "basis": "attributable",
                    "evidence_ids": ["ev-0001"],
                    "formula": "base / 100",
                    "inputs": ["base"],
                },
            ]
        },
    )
    bad_validation = validate_output_data_refs(
        bad, view, "fundamentals_analyst", log=False
    )
    bad_rejection = bad_validation["rejected"][0] if bad_validation["rejected"] else {}
    return [
        _expect("good_status", good_validation["status"], "verified"),
        _expect("good_verified", sorted(good_validation["verified"]), ["base", "double"]),
        _expect("bad_status", bad_validation["status"], "rejected"),
        _expect("bad_failure_kind", bad_rejection.get("failure_kind"), "derived_unverified"),
        _expect("bad_reason_code", bad_rejection.get("reason_code"), "value_mismatch"),
        _expect_true("bad_downstream_blocked", not bad_validation["downstream_allowed"]),
    ], {"run_dir": str(run_dir)}


SCENARIOS: list[tuple[str, str, Callable[[Path], tuple[list[AssertionResult], dict[str, str]]]]] = [
    ("status_created", "empty run", _scenario_status_created),
    ("status_analysts_partial", "partial analyst outputs", _scenario_status_partial),
    ("status_reporter_ready", "all analysts done", _scenario_status_reporter),
    ("status_review_ready", "reporter draft ready", _scenario_status_review),
    ("status_finalize_failed", "finalize failure", _scenario_status_finalize_failed),
    ("status_completed", "completed run", _scenario_status_completed),
    ("status_blocked", "blocked downstream", _scenario_status_blocked),
    ("adjust_invalidates_downstream", "adjust cache invalidation", _scenario_adjust_invalidates),
    ("validation_only_finalize", "validation-only finalize", _scenario_validation_only_finalize),
    ("data_refs_direct", "direct data_refs partial", _scenario_data_refs_direct),
    ("data_refs_derived_strict", "strict derived validation", _scenario_data_refs_derived_strict),
]


def run_flow_suite(workdir: str | Path | None = None) -> SuiteResult:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    base = Path(workdir) if workdir else Path("runs") / "_selftest"
    root = base / f"flow_{timestamp}"
    root.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    results: list[ScenarioResult] = []
    for scenario_id, title, runner in SCENARIOS:
        scenario_dir = root / scenario_id
        scenario_dir.mkdir(parents=True, exist_ok=True)
        scenario_started = time.perf_counter()
        try:
            assertions, artifacts = runner(scenario_dir)
            status = "passed" if all(item.passed for item in assertions) else "failed"
            error = None
        except Exception as exc:  # noqa: BLE001 - report scenario failures
            assertions = []
            artifacts = {"scenario_dir": str(scenario_dir)}
            status = "failed"
            error = f"{type(exc).__name__}: {exc}"
        results.append(
            ScenarioResult(
                scenario_id=scenario_id,
                title=title,
                status=status,
                duration_ms=int((time.perf_counter() - scenario_started) * 1000),
                assertions=assertions,
                error=error,
                artifacts=artifacts,
            )
        )
    return SuiteResult(
        suite="flow",
        generated_at=datetime.now(timezone.utc).isoformat(),
        duration_ms=int((time.perf_counter() - started) * 1000),
        scenarios=results,
        workdir=str(root),
    )


def render_markdown(result: SuiteResult) -> str:
    summary = result.summary
    lines = [
        "# Flow Selftest Report",
        "",
        f"- Suite: `{result.suite}`",
        f"- Generated: `{result.generated_at}`",
        f"- Duration: `{result.duration_ms} ms`",
        f"- Workdir: `{result.workdir}`",
        f"- Summary: **{summary['passed']} passed / {summary['failed']} failed / "
        f"{summary['total']} total**",
        "",
        "| Scenario | Title | Status | Duration | Failed assertions |",
        "|---|---|---|---|---|",
    ]
    for item in result.scenarios:
        failed = [assertion.name for assertion in item.assertions if not assertion.passed]
        lines.append(
            f"| `{item.scenario_id}` | {item.title} | {item.status} | "
            f"{item.duration_ms} ms | {', '.join(failed) or '-'} |"
        )
    lines.append("")
    lines.append("## Details")
    for item in result.scenarios:
        lines.append("")
        lines.append(f"### {item.scenario_id} ({item.status})")
        if item.error:
            lines.append(f"- error: `{item.error}`")
        for assertion in item.assertions:
            state = "passed" if assertion.passed else "FAILED"
            lines.append(
                f"- {assertion.name}: {state} (expected `{assertion.expected}`, "
                f"actual `{assertion.actual}`)"
            )
        if item.artifacts:
            lines.append(
                "- artifacts: "
                + ", ".join(f"`{key}={value}`" for key, value in item.artifacts.items())
            )
    return "\n".join(lines)
