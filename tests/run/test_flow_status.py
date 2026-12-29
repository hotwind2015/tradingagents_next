"""run 流程状态推导测试（只读）。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from tradingagents.models.evidence import EvidenceItem, EvidenceManifest
from tradingagents.roles.base import RoleOutput
from tradingagents.run.flow_status import inspect_run


def _manifest(run_dir: Path) -> None:
    item = EvidenceItem(
        evidence_id="ev-0001",
        evidence_type="market_raw_kline",
        provider="test",
        method="fetch",
        summary="test evidence",
        raw_ref="raw/ev-0001.json",
        fetched_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
    )
    manifest = EvidenceManifest(
        run_id=run_dir.name,
        recipe_id="test",
        recipe_version="1",
        ticker="TSLA",
        items=[item],
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(),
        encoding="utf-8",
    )


def _role(run_dir: Path, role_id: str, **fields) -> None:
    payload = {
        "data_ref_validation": {"status": "verified", "downstream_allowed": True},
        **fields,
    }
    (run_dir / "outputs" / f"{role_id}.json").write_text(
        RoleOutput(role_id=role_id, fields=payload).model_dump_json(indent=2),
        encoding="utf-8",
    )


def _run(
    tmp_path: Path,
    roles=("market_analyst",),
    expected_roles=None,
) -> Path:
    run_dir = tmp_path / "run-1"
    (run_dir / "outputs").mkdir(parents=True)
    (run_dir / "report").mkdir()
    _manifest(run_dir)
    expected = list(expected_roles or roles)
    (run_dir / "outputs" / "orchestration_plan.json").write_text(
        json.dumps({"analyst_order": expected}),
        encoding="utf-8",
    )
    for role_id in roles:
        _role(run_dir, role_id)
    return run_dir


def test_missing_manifest_is_created(tmp_path):
    run_dir = tmp_path / "empty-run"
    run_dir.mkdir()
    status = inspect_run(run_dir)
    assert status.phase == "created"
    assert status.status == "pending"
    assert status.next_action == "fetch_evidence"


def test_partial_roles_next_run_analysts(tmp_path):
    run_dir = _run(
        tmp_path,
        roles=("market_analyst", "news_analyst"),
        expected_roles=("market_analyst", "news_analyst", "fundamentals_analyst"),
    )
    status = inspect_run(run_dir)
    assert status.phase == "analysts"
    assert status.status == "in_progress"
    assert status.next_action == "run_analysts"
    assert status.roles["news_analyst"]["present"] is True


def test_all_roles_without_reporter(tmp_path):
    run_dir = _run(tmp_path)
    status = inspect_run(run_dir)
    assert status.phase == "reporter"
    assert status.next_action == "run_reporter"


def test_reporter_without_review(tmp_path):
    run_dir = _run(tmp_path)
    _role(run_dir, "report_generator", draft_report="# report")
    status = inspect_run(run_dir)
    assert status.phase == "review"
    assert status.next_action == "run_review"


def test_finalize_failure_is_reported(tmp_path):
    run_dir = _run(tmp_path)
    _role(run_dir, "report_generator", draft_report="# report")
    (run_dir / "outputs" / "project_manager.json").write_text(
        RoleOutput(
            role_id="project_manager",
            fields={
                "verdict": "approved",
                "review_schema_version": 2,
                "issues": [],
            },
        ).model_dump_json(indent=2),
        encoding="utf-8",
    )
    (run_dir / "report" / "review_history.json").write_text(
        json.dumps(
            {
                "attempts": [
                    {
                        "attempt": 1,
                        "review_id": "rr-0001",
                        "status": "failed",
                    }
                ]
            }
        ),
        encoding="utf-8",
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
    status = inspect_run(run_dir)
    assert status.phase == "finalize"
    assert status.status == "failed"
    assert status.next_action == "inspect_finalize_error"
    assert "literal replacement" in (status.last_error or "")


def test_final_report_marks_completed(tmp_path):
    run_dir = _run(tmp_path)
    _role(run_dir, "report_generator", draft_report="# report")
    (run_dir / "outputs" / "project_manager.json").write_text(
        RoleOutput(
            role_id="project_manager",
            fields={
                "verdict": "approved",
                "review_schema_version": 2,
                "issues": [],
            },
        ).model_dump_json(indent=2),
        encoding="utf-8",
    )
    final_path = run_dir / "report" / "final.md"
    final_path.write_text("# final", encoding="utf-8")
    (run_dir / "report" / "review_history.json").write_text(
        json.dumps(
            {
                "attempts": [
                    {
                        "attempt": 1,
                        "review_id": "rr-0001",
                        "status": "passed",
                    }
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
    assert status.phase == "completed"
    assert status.status == "completed"
    assert status.next_action == "complete"


def test_blocked_role_points_to_adjust(tmp_path):
    run_dir = _run(tmp_path)
    _role(
        run_dir,
        "market_analyst",
        data_ref_validation={"status": "rejected", "downstream_allowed": False},
    )
    status = inspect_run(run_dir)
    assert status.blocked_roles == ["market_analyst"]
    assert status.next_action == "adjust"


def test_cli_status_outputs_json(tmp_path, capsys):
    from tradingagents.cli.commands.status import run_status_command

    run_dir = _run(tmp_path)

    class Args:
        run_id = run_dir.name
        runs_dir = str(tmp_path)
        format = "json"
        output = None

    from tradingagents.utils import get_i18n

    assert run_status_command(Args(), get_i18n()) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["run_id"] == "run-1"
    assert payload["phase"] == "reporter"
