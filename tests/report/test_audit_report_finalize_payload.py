"""report-finalize-triage 审计脚本顶层字段合并回归测试（V-043 附带修复）。"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "skills"
    / "report-finalize-triage"
    / "scripts"
    / "audit_report_finalize.py"
)
_spec = importlib.util.spec_from_file_location("audit_report_finalize", SCRIPT)
assert _spec is not None and _spec.loader is not None
audit_report_finalize = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(audit_report_finalize)


def _write_attempt(run_dir: Path, payload: dict) -> None:
    attempt = run_dir / "report" / "attempts" / "001"
    attempt.mkdir(parents=True, exist_ok=True)
    (attempt / "review.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    (attempt / "draft.md").write_text("正文", encoding="utf-8")
    (run_dir / "outputs").mkdir(exist_ok=True)
    (run_dir / "outputs" / "report_generator.json").write_text(
        json.dumps({"fields": {"draft_report": "正文"}}, ensure_ascii=False),
        encoding="utf-8",
    )


def test_review_payload_merges_top_level_finalize_fields(tmp_path):
    errors = ["report rule report_numeric_scale: report amount 032.86元 looks 10x too small"]
    payload = {
        "review_id": "rr-0001",
        "status": "failed",
        "validation": {"status": "failed", "after": errors},
        "validation_errors": errors,
        "literal_replacements": [{"scope": "section", "old": "正文", "new": "正文修订"}],
        "review": {
            "verdict": "approved",
            "issues": [],
            "literal_replacements": [],
        },
    }
    _write_attempt(tmp_path, payload)
    merged = audit_report_finalize._review_payload(
        tmp_path / "report" / "attempts" / "001" / "review.json"
    )
    assert merged["verdict"] == "approved"
    assert merged["review_id"] == "rr-0001"
    assert merged["status"] == "failed"
    assert merged["validation"]["after"] == errors
    assert merged["validation_errors"] == errors
    assert len(merged["literal_replacements"]) == 1

    audit, fix_file = audit_report_finalize.audit_run(tmp_path)
    assert audit["status"] == "manual_review"
    assert audit["validation"]["status"] == "failed"
    assert audit["validation"]["errors"] == errors
    assert len(audit["manual_review"]) == 1
    assert len(fix_file["adjustments"]) == 1
