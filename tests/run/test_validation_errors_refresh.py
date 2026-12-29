"""发版前必修修复回归测试：V-022（adjust 改草稿后刷新派生校验字段，
PM 审核输入不信任 stale validation_errors）。

覆盖：
1) apply_text_adjustment 修改 report_generator.draft_report 后同步重算
   validation_errors（消除 stale 的 "report has no evidence citations"）；
2) _validation_errors_for_review 以当前草稿确定性重算，不信任缓存中的派生错误。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from tradingagents.models.evidence import EvidenceItem, EvidenceManifest
from tradingagents.roles.base import RoleOutput
from tradingagents.roles.project_manager import ProjectManager
from tradingagents.run.adjustments import apply_text_adjustment


def _prepare_report_run(tmp_path: Path) -> Path:
    """建立一个含 reporter 输出 + 证据的最小 run 目录。"""
    run_dir = tmp_path / "run-v022"
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True)
    raw = run_dir / "raw"
    raw.mkdir()
    (raw / "ev-0001.json").write_text(
        json.dumps({"raw_payload": {"summary": "sample"}}, ensure_ascii=False),
        encoding="utf-8",
    )
    manifest = EvidenceManifest(
        run_id="run-v022",
        recipe_id="test",
        recipe_version="1",
        items=[
            EvidenceItem(
                evidence_id="ev-0001",
                evidence_type="news_raw",
                provider="test",
                method="test",
                summary="sample",
                raw_ref="raw/ev-0001.json",
                fetched_at="2026-12-20T00:00:00Z",
            )
        ],
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )

    # 草稿正文含有效引用 ev-0001，但缓存的 validation_errors 残留旧错误。
    draft = "# 报告\n\n## 汇总\n关键事实见 [ev-0001]。\n"
    output = RoleOutput(
        role_id="report_generator",
        fields={
            "draft_report": draft,
            "required_sections": [],
            "validation_errors": ["report has no evidence citations"],
        },
    )
    (outputs / "report_generator.json").write_text(
        output.model_dump_json(indent=2), encoding="utf-8"
    )
    return run_dir


def test_adjust_draft_report_refreshes_validation_errors(tmp_path):
    """改草稿后 validation_errors 应基于新正文重算，去掉 stale 错误。"""
    run_dir = _prepare_report_run(tmp_path)
    result = apply_text_adjustment(
        run_dir,
        "report_generator",
        "draft_report",
        "[ev-0001]",
        "[ev-0001]（补充证据）",
        reason="补充引用标注",
    )
    assert result["adjustment"]["status"] == "applied"

    saved = json.loads(
        (run_dir / "outputs" / "report_generator.json").read_text(encoding="utf-8")
    )
    assert "report has no evidence citations" not in saved["fields"]["validation_errors"]
    assert "[ev-0001]" in saved["fields"]["draft_report"]


def test_adjust_draft_report_refreshes_validation_errors_to_add_error(tmp_path):
    """反向：把有引用的草稿改成无引用，应新增 stale 校验错误。"""
    run_dir = _prepare_report_run(tmp_path)
    apply_text_adjustment(
        run_dir,
        "report_generator",
        "draft_report",
        "[ev-0001]",
        "（证据略）",
        reason="移除引用",
    )
    saved = json.loads(
        (run_dir / "outputs" / "report_generator.json").read_text(encoding="utf-8")
    )
    assert "report has no evidence citations" in saved["fields"]["validation_errors"]


def _ctx(evidence_ids: set[str]) -> SimpleNamespace:
    return SimpleNamespace(
        shared_state={},  # 无 renderer → _load_review_rules 返回 None
        evidence=SimpleNamespace(evidence_ids=evidence_ids),
    )


def test_review_input_recomputes_from_current_draft():
    """PM 审核输入不信任缓存派生错误，以当前草稿重算。"""
    pm = ProjectManager()
    draft_output = RoleOutput(
        role_id="report_generator",
        fields={
            "required_sections": [],
            "validation_errors": ["report has no evidence citations"],
        },
    )
    ctx = _ctx({"ev-0001"})
    # 当前草稿含有效引用，缓存错误为 stale。
    errors = pm._validation_errors_for_review(
        ctx, draft_output, "# 报告\n\n## 汇总\n见 [ev-0001]。\n"
    )
    assert "report has no evidence citations" not in errors
    assert errors == []


def test_review_input_reports_real_error_from_current_draft():
    """当前草稿确实无引用时，即使缓存无错误，也应重算出错误。"""
    pm = ProjectManager()
    draft_output = RoleOutput(
        role_id="report_generator",
        fields={
            "required_sections": [],
            "validation_errors": [],  # 缓存为空（错误地乐观）
        },
    )
    ctx = _ctx({"ev-0001"})
    errors = pm._validation_errors_for_review(
        ctx, draft_output, "# 报告\n\n## 汇总\n本报告暂无引用。\n"
    )
    assert "report has no evidence citations" in errors
