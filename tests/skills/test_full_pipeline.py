"""full-run skill 编排脚本测试：标的/市场判定、预检、确认门禁、自动修正与停止条件。"""

from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

from tradingagents.models.evidence import EvidenceItem, EvidenceManifest
from tradingagents.roles.base import RoleOutput

SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "skills"
    / "full-run"
    / "scripts"
    / "full_pipeline.py"
)


def _load_module():
    spec = importlib.util.spec_from_file_location("full_pipeline", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


pipeline = _load_module()


def _write_run_fixture(
    runs_dir: Path,
    ticker: str,
    *,
    role_status: str = "rejected",
    downstream_allowed: bool = False,
) -> Path:
    run_dir = runs_dir / "20260101_000000_test01"
    (run_dir / "outputs").mkdir(parents=True)
    (run_dir / "report").mkdir(parents=True)
    (run_dir / "raw").mkdir(parents=True)
    (run_dir / "raw" / "ev-0001.json").write_text(
        json.dumps({"raw_payload": {"summary": "sample evidence"}}, ensure_ascii=False),
        encoding="utf-8",
    )
    item = EvidenceItem(
        evidence_id="ev-0001",
        evidence_type="market_raw_kline",
        provider="test",
        method="test",
        summary="sample",
        raw_ref="raw/ev-0001.json",
        fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    manifest = EvidenceManifest(
        run_id=run_dir.name,
        recipe_id="test",
        recipe_version="1",
        ticker=ticker,
        items=[item],
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(), encoding="utf-8"
    )
    (run_dir / "outputs" / "orchestration_plan.json").write_text(
        json.dumps({"analyst_order": ["market_analyst"]}), encoding="utf-8"
    )
    (run_dir / "outputs" / "market_analyst.json").write_text(
        RoleOutput(
            role_id="market_analyst",
            narrative="ok",
            fields={
                "data_ref_validation": {
                    "status": role_status,
                    "downstream_allowed": downstream_allowed,
                    "verified": [],
                    "partial": [],
                    "rejected": [{"ref_id": "r1"}],
                    "exempted": [],
                    "warnings": [],
                }
            },
        ).model_dump_json(indent=2),
        encoding="utf-8",
    )
    (run_dir / "run.log").write_text("", encoding="utf-8")
    return run_dir


def _arg_value(cmd: list[str], flag: str) -> str:
    index = cmd.index(flag)
    return cmd[index + 1]


def _fake_runner_factory(
    runs_dir: Path,
    ticker: str,
    *,
    auto_mode: str = "complete",
    manual_items: list[dict] | None = None,
):
    calls: list[list[str]] = []
    run_dir = runs_dir / "20260101_000000_test01"

    def runner(cmd: list[str], env: dict[str, str]) -> int:
        calls.append(list(cmd))
        joined = " ".join(cmd)
        if " run " in f" {joined} " and "--resume" not in cmd:
            _write_run_fixture(runs_dir, ticker)
            return 1
        if "validation" in cmd and "--suggest-corrections" in cmd:
            suggestions_path = Path(_arg_value(cmd, "--suggest-corrections"))
            suggestions = {
                "schema_version": "1",
                "run_id": run_dir.name,
                "adjustments": [
                    {
                        "role": "market_analyst",
                        "ref_id": "r1",
                        "field": "value",
                        "new_value": 10.0,
                        "reason": "evidence value 10.0",
                        "evidence_ids": ["ev-0001"],
                    }
                ],
                "manual_review": list(manual_items or []),
                "report_fixes": [],
            }
            suggestions_path.write_text(
                json.dumps(suggestions, ensure_ascii=False), encoding="utf-8"
            )
            if "--output" in cmd:
                Path(_arg_value(cmd, "--output")).write_text(
                    json.dumps({"run_id": run_dir.name, "roles": {}}),
                    encoding="utf-8",
                )
            return 0
        if "adjust" in cmd and "--file" in cmd:
            if "--dry-run" in cmd:
                return 0
            if auto_mode == "adjust_fail":
                return 1
            # Simulate the applied correction clearing the rejected ref.
            (run_dir / "outputs" / "market_analyst.json").write_text(
                RoleOutput(
                    role_id="market_analyst",
                    narrative="ok",
                    fields={
                        "data_ref_validation": {
                            "status": "verified",
                            "downstream_allowed": True,
                            "verified": ["r1"],
                            "partial": [],
                            "rejected": [],
                            "exempted": [],
                            "warnings": [],
                        }
                    },
                ).model_dump_json(indent=2),
                encoding="utf-8",
            )
            return 0
        if "--resume" in cmd:
            if auto_mode == "resume_fail":
                return 1
            final = run_dir / "report" / "final.md"
            final.write_text("# final report\n", encoding="utf-8")
            (run_dir / "outputs" / "report_generator.json").write_text(
                RoleOutput(
                    role_id="report_generator",
                    narrative="ok",
                    fields={"draft_report": "# final report\n"},
                ).model_dump_json(indent=2),
                encoding="utf-8",
            )
            (run_dir / "outputs" / "project_manager.json").write_text(
                RoleOutput(
                    role_id="project_manager",
                    narrative="ok",
                    fields={"verdict": "approved"},
                ).model_dump_json(indent=2),
                encoding="utf-8",
            )
            (run_dir / "outputs" / "report_review.json").write_text(
                json.dumps({"final": {"path": str(final)}}, ensure_ascii=False),
                encoding="utf-8",
            )
            return 0
        return 0

    return runner, calls, run_dir


def test_resolve_target_suggests_same_language_combination():
    cn = pipeline.resolve_target("600519")
    assert cn["market"] == "cn"
    assert cn["config"] == "config/default_cn.yaml"
    assert cn["lang"] == "zh-CN"
    assert cn["supported"] is True
    assert "--ticker" in cn["run_command"]

    us = pipeline.resolve_target("aapl")
    assert us["ticker"] == "AAPL"
    assert us["market"] == "us"
    assert us["config"] == "config/default.yaml"
    assert us["lang"] == "en-US"
    assert us["supported"] is True

    brk = pipeline.resolve_target("BRK.B")
    assert brk["market"] == "us"

    hk = pipeline.resolve_target("0700.HK")
    assert hk["market"] == "hk"
    assert hk["supported"] is False
    assert "HK" in hk["reason"]

    unknown = pipeline.resolve_target("???")
    assert unknown["market"] == "unknown"
    assert unknown["supported"] is False


def test_resolve_target_warns_on_cross_language_and_honours_explicit_config():
    target = pipeline.resolve_target("600519", lang="en-US")
    assert target["lang"] == "en-US"
    assert target["supported"] is True
    assert any("cross-language" in warning for warning in target["warnings"])

    custom = pipeline.resolve_target("AAPL", config="config/custom.yaml")
    assert custom["config"] == "config/custom.yaml"
    assert custom["supported"] is False
    assert "config file not found" in custom["reason"]


def test_preflight_detects_disabled_validation_blocking(monkeypatch):
    monkeypatch.setenv("TRADINGAGENTS_VALIDATION_BLOCKING", "0")
    result = pipeline.preflight()
    assert result["ok"] is False
    assert result["unsafe"] is True

    monkeypatch.setenv("TRADINGAGENTS_VALIDATION_BLOCKING", "1")
    assert pipeline.preflight()["ok"] is True


def test_split_suggestions_never_auto_applies_exemptions_or_blank_reasons():
    suggestions = {
        "adjustments": [
            {
                "role": "news_analyst",
                "ref_id": "r1",
                "field": "value",
                "new_value": 1.0,
                "reason": "evidence",
            },
            {
                "role": "news_analyst",
                "ref_id": "r2",
                "field": "value",
                "new_value": 1.0,
                "reason": "exempt",
                "allow_unverified": True,
                "confirmed": False,
            },
            {
                "role": "news_analyst",
                "ref_id": "r3",
                "field": "value",
                "new_value": 1.0,
                "reason": "",
            },
        ],
        "manual_review": [{"role": "news_analyst", "ref_id": "r9"}],
    }
    split = pipeline.split_suggestions(suggestions)
    assert [item["ref_id"] for item in split["auto"]] == ["r1"]
    assert sorted(item["ref_id"] for item in split["manual"]) == ["r2", "r3", "r9"]


def test_run_pipeline_stops_unsupported_without_spawning_run(tmp_path):
    calls: list[list[str]] = []

    def runner(cmd, env):
        calls.append(cmd)
        return 0

    result = pipeline.run_pipeline(
        "0700.HK", runs_dir=tmp_path / "runs", auto_apply=True, runner=runner
    )
    assert result["status"] == "stopped"
    assert result["reason"] == "unsupported_or_ambiguous_target"
    assert calls == []


def test_run_pipeline_dry_run_only_plans(tmp_path):
    calls: list[list[str]] = []

    def runner(cmd, env):
        calls.append(cmd)
        return 0

    result = pipeline.run_pipeline(
        "600519", runs_dir=tmp_path / "runs", dry_run=True, runner=runner
    )
    assert result["status"] == "planned"
    assert result["reason"] == "dry_run"
    assert calls == []


def test_run_pipeline_stops_at_confirmation_gate_by_default(tmp_path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    runner, calls, run_dir = _fake_runner_factory(runs_dir, "AAPL")
    result = pipeline.run_pipeline(
        "AAPL", runs_dir=runs_dir, auto_apply=False, runner=runner
    )
    assert result["status"] == "stopped"
    assert result["reason"] == "confirmation_required"
    assert result["run_id"] == run_dir.name
    assert Path(result["artifacts"]["suggestions"]).is_file()
    assert Path(result["artifacts"]["summary_json"]).is_file()
    assert Path(result["artifacts"]["summary_md"]).is_file()
    assert not any("adjust" in cmd for cmd in calls)


def test_run_pipeline_auto_apply_adjusts_resumes_and_completes(tmp_path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    runner, calls, run_dir = _fake_runner_factory(runs_dir, "AAPL")
    result = pipeline.run_pipeline(
        "AAPL", runs_dir=runs_dir, auto_apply=True, runner=runner
    )
    assert result["status"] == "completed", result
    assert result["reason"] == "completed"
    assert result["report_path"] == str(run_dir / "report" / "final.md")
    assert len(result["adjustments_applied"]) == 1
    assert result["stats"]["data_refs"]["verified"] == 1
    assert any("adjust" in cmd for cmd in calls)
    assert any("--resume" in cmd for cmd in calls)
    summary = json.loads(
        Path(result["artifacts"]["summary_json"]).read_text(encoding="utf-8")
    )
    assert summary["status"] == "completed"


def test_run_pipeline_stops_when_manual_review_items_remain(tmp_path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    manual = [
        {
            "role": "market_analyst",
            "ref_id": "r2",
            "failure_kind": "value_scale_ambiguous",
            "reason": "",
        }
    ]
    runner, calls, run_dir = _fake_runner_factory(
        runs_dir, "AAPL", manual_items=manual
    )
    result = pipeline.run_pipeline(
        "AAPL", runs_dir=runs_dir, auto_apply=True, runner=runner
    )
    assert result["status"] == "stopped"
    assert result["reason"] == "manual_review_required"
    assert result["manual_review"] == manual
    assert len(result["adjustments_applied"]) == 1
    # It applies the unambiguous item and then stops for the manual one.
    assert any("adjust" in cmd for cmd in calls)
    assert not any("--resume" in cmd for cmd in calls)


def test_run_pipeline_stops_when_adjust_fails(tmp_path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    runner, calls, _ = _fake_runner_factory(runs_dir, "AAPL", auto_mode="adjust_fail")
    result = pipeline.run_pipeline(
        "AAPL", runs_dir=runs_dir, auto_apply=True, runner=runner
    )
    assert result["status"] == "stopped"
    assert result["reason"] == "adjust_failed"
    # Preview succeeded but apply failed -> no resume attempted.
    assert not any("--resume" in cmd for cmd in calls)


def test_run_pipeline_stops_when_no_run_directory_created(tmp_path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()

    def runner(cmd, env):
        return 1

    result = pipeline.run_pipeline("AAPL", runs_dir=runs_dir, runner=runner)
    assert result["status"] == "stopped"
    assert result["reason"] == "run_failed"
    assert result["initial_exit_code"] == 1
