"""项目 skills 使用的 resume 闸门（assess_resume.py）测试。"""

from __future__ import annotations

import importlib.util
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import yaml

from tradingagents.models.evidence import EvidenceItem, EvidenceManifest
from tradingagents.roles.base import RoleOutput

SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "skills"
    / "run-audit"
    / "scripts"
    / "assess_resume.py"
)


def _load_module():
    spec = importlib.util.spec_from_file_location("assess_resume", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


assess = _load_module()


def _write_config(run_dir: Path, consumes: list[str]) -> None:
    payload = {
        "fields": {
            "roles.market_analyst.consumes": {"value": consumes},
            "roles.market_analyst.produces": {"value": ["market_outlook"]},
        }
    }
    (run_dir / "effective_config.yaml").write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def _write_manifest(
    run_dir: Path,
    ticker: str,
    items: list[EvidenceItem],
) -> None:
    manifest = EvidenceManifest(
        run_id=run_dir.name,
        recipe_id="test",
        recipe_version="1",
        ticker=ticker,
        items=items,
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )


def _item(
    evidence_type: str,
    payload: dict | None = None,
    completeness: float = 1.0,
) -> EvidenceItem:
    return EvidenceItem(
        evidence_id="ev-0001",
        evidence_type=evidence_type,
        provider="test",
        method="test",
        summary="sample",
        raw_ref="raw/ev-0001.json",
        fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        metadata={"quality_scores": {"completeness": completeness}},
    )


def _write_raw(run_dir: Path, payload: dict | None) -> None:
    (run_dir / "raw").mkdir(parents=True, exist_ok=True)
    (run_dir / "raw" / "ev-0001.json").write_text(
        json.dumps({"raw_payload": payload or {}}, ensure_ascii=False),
        encoding="utf-8",
    )


def _write_output(run_dir: Path, role_id: str, fields: dict) -> None:
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True, exist_ok=True)
    (outputs / f"{role_id}.json").write_text(
        RoleOutput(
            role_id=role_id,
            narrative="ok",
            fields=fields,
        ).model_dump_json(indent=2),
        encoding="utf-8",
    )


def _write_plan(run_dir: Path, roles: list[str]) -> None:
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True, exist_ok=True)
    (outputs / "orchestration_plan.json").write_text(
        json.dumps({"analyst_order": roles, "dependencies": {}}),
        encoding="utf-8",
    )


def _base_run(tmp_path: Path, ticker: str = "AAPL") -> Path:
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    _write_config(run_dir, ["market_raw_kline"])
    _write_raw(run_dir, {"values": {"close": 1.0}})
    (run_dir / "run.log").write_text("", encoding="utf-8")
    return run_dir


def test_market_hint():
    assert assess._market_hint("0700.HK") == "hk"
    assert assess._market_hint("0700") == "hk"
    assert assess._market_hint("600710") == "cn"
    assert assess._market_hint("AAPL") == "us"


def test_completed_run_is_not_resumable(tmp_path: Path):
    run_dir = _base_run(tmp_path)
    _write_manifest(
        run_dir,
        "AAPL",
        [_item("market_raw_kline", {"values": {"close": 1.0}})],
    )
    _write_plan(run_dir, ["market_analyst"])
    _write_output(run_dir, "market_analyst", {})
    _write_output(run_dir, "report_generator", {"draft_report": "draft"})
    _write_output(run_dir, "project_manager", {"verdict": "approved"})
    final = run_dir / "report" / "final.md"
    final.parent.mkdir(parents=True)
    final.write_text("final", encoding="utf-8")
    (run_dir / "outputs" / "report_review.json").write_text(
        json.dumps({"final": {"path": str(final)}}),
        encoding="utf-8",
    )

    result = assess.assess_run(run_dir)

    assert result["phase"] == "completed"
    assert result["resume_allowed"] is False
    assert result["recommended_action"] == "none"


def test_missing_required_with_provider_failure_stops(tmp_path: Path):
    run_dir = _base_run(tmp_path, ticker="0700.HK")
    _write_manifest(run_dir, "0700.HK", [])
    (run_dir / "run.log").write_text(
        "2026-01-01 [ERROR] tradingagents: 证据数据获取失败，分析已中止："
        "无法获取必需的数据类型：market_raw_kline\n",
        encoding="utf-8",
    )

    result = assess.assess_run(run_dir)

    assert result["market"] == "hk"
    assert result["resume_allowed"] is False
    assert result["recommended_action"] == "stop_data_unavailable"
    assert "market_raw_kline" in result["evidence"]["provider_failed_types"]
    assert any("HK tickers" in note for note in result["notes"])


def test_missing_required_without_failure_allows_one_resume(tmp_path: Path):
    run_dir = _base_run(tmp_path)
    _write_manifest(run_dir, "AAPL", [])

    result = assess.assess_run(run_dir)

    assert result["resume_allowed"] is True
    assert result["recommended_action"] == "resume_fetch_evidence"
    assert "market_raw_kline" in result["evidence"]["missing_required"]


def test_hk_partial_evidence_stops_without_provider_failure(tmp_path: Path):
    run_dir = _base_run(tmp_path, ticker="0700.HK")
    _write_manifest(
        run_dir,
        "0700.HK",
        [_item("market_indicators", {"values": {"rsi": 1.0}})],
    )

    result = assess.assess_run(run_dir)

    assert result["market"] == "hk"
    assert result["resume_allowed"] is False
    assert result["recommended_action"] == "stop_data_unavailable"
    assert "market_raw_kline" in result["evidence"]["missing_required"]


def test_empty_required_evidence_stops(tmp_path: Path):
    run_dir = _base_run(tmp_path)
    _write_manifest(
        run_dir,
        "AAPL",
        [_item("market_raw_kline", {}, completeness=0.0)],
    )

    result = assess.assess_run(run_dir)

    assert result["resume_allowed"] is False
    assert result["recommended_action"] == "stop_empty_evidence"
    assert "market_raw_kline" in result["evidence"]["empty_critical"]


def test_noncritical_empty_evidence_does_not_stop(tmp_path: Path):
    run_dir = _base_run(tmp_path)
    _write_config(run_dir, ["insider_raw"])
    _write_manifest(
        run_dir,
        "AAPL",
        [_item("insider_raw", {}, completeness=0.0)],
    )

    result = assess.assess_run(run_dir)

    assert result["resume_allowed"] is True
    assert result["recommended_action"] == "resume"
    assert result["evidence"]["empty_critical"] == []
    assert "insider_raw" in result["evidence"]["optional_gaps"]


def test_blocked_roles_recommend_adjust(tmp_path: Path):
    run_dir = _base_run(tmp_path)
    _write_manifest(
        run_dir,
        "AAPL",
        [_item("market_raw_kline", {"values": {"close": 1.0}})],
    )
    _write_plan(run_dir, ["market_analyst"])
    _write_output(
        run_dir,
        "market_analyst",
        {"data_ref_validation": {"status": "rejected", "downstream_allowed": False}},
    )

    result = assess.assess_run(run_dir)

    assert result["resume_allowed"] is True
    assert result["recommended_action"] == "adjust_then_resume"
    assert result["blocked_roles"] == ["market_analyst"]


def test_analysis_impact_stops(tmp_path: Path):
    run_dir = _base_run(tmp_path)
    _write_manifest(
        run_dir,
        "AAPL",
        [_item("market_raw_kline", {"values": {"close": 1.0}})],
    )
    _write_plan(run_dir, ["market_analyst"])
    _write_output(run_dir, "market_analyst", {})
    _write_output(run_dir, "report_generator", {"draft_report": "draft"})
    (run_dir / "outputs" / "report_review.json").write_text(
        json.dumps(
            {
                "issues": [
                    {
                        "issue_id": "i-1",
                        "severity": "high",
                        "impact": "analysis",
                        "problem": "wrong conclusion",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    result = assess.assess_run(run_dir)

    assert result["resume_allowed"] is False
    assert result["recommended_action"] == "ask_user_reanalysis"
    assert result["analysis_impact_issues"][0]["issue_id"] == "i-1"


def test_unsafe_validation_blocking_is_reported(tmp_path: Path, monkeypatch):
    run_dir = _base_run(tmp_path)
    _write_manifest(
        run_dir,
        "AAPL",
        [_item("market_raw_kline", {"values": {"close": 1.0}})],
    )
    monkeypatch.setenv("TRADINGAGENTS_VALIDATION_BLOCKING", "0")

    result = assess.assess_run(run_dir)

    assert result["validation_blocking"]["unsafe"] is True
    assert result["resume_allowed"] is False
    assert result["recommended_action"] == "stop_validation_override"
    assert any(
        "TRADINGAGENTS_VALIDATION_BLOCKING" in note for note in result["notes"]
    )


def test_stale_review_analysis_issue_does_not_block_after_draft_adjust(tmp_path: Path):
    run_dir = _base_run(tmp_path)
    _write_manifest(
        run_dir,
        "AAPL",
        [_item("market_raw_kline", {"values": {"close": 1.0}})],
    )
    _write_plan(run_dir, ["market_analyst"])
    _write_output(run_dir, "market_analyst", {})
    corrected_draft = "corrected draft"
    _write_output(run_dir, "report_generator", {"draft_report": corrected_draft})
    old_sha = hashlib.sha256(b"old draft").hexdigest()
    (run_dir / "outputs" / "report_review.json").write_text(
        json.dumps(
            {
                "draft": {"sha256": old_sha},
                "issues": [
                    {
                        "issue_id": "i-1",
                        "severity": "medium",
                        "impact": "analysis",
                        "problem": "old draft arithmetic error",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    result = assess.assess_run(run_dir)

    assert result["next_action"] == "run_review"
    assert result["resume_allowed"] is True
    assert result["analysis_impact_issues"] == []
    assert any("Ignored report_review.json issues" in note for note in result["notes"])
