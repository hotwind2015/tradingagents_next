"""流程回归矩阵与报告测试。"""

from __future__ import annotations

import json

from tradingagents.run.flow_selftest import render_markdown, run_flow_suite


def test_flow_suite_passes(tmp_path):
    result = run_flow_suite(workdir=tmp_path / "flow")
    summary = result.summary
    assert summary["failed"] == 0
    assert summary["passed"] == summary["total"]
    assert summary["total"] >= 8
    payload = result.to_dict()
    assert payload["suite"] == "flow"
    assert len(payload["scenarios"]) == summary["total"]
    assert all(item["status"] == "passed" for item in payload["scenarios"])


def test_flow_report_renders_markdown(tmp_path):
    result = run_flow_suite(workdir=tmp_path / "flow")
    report = render_markdown(result)
    assert "# Flow Selftest Report" in report
    assert "status_finalize_failed" in report
    assert "**" in report


def test_flow_report_json_serializable(tmp_path):
    result = run_flow_suite(workdir=tmp_path / "flow")
    text = json.dumps(result.to_dict(), ensure_ascii=False)
    payload = json.loads(text)
    assert payload["summary"]["failed"] == 0
