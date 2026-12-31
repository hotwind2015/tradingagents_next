"""PM 报告字面替换、章节匹配与审核审计的定向测试。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tradingagents.report.adjustment_log import strip_adjustment_log
from tradingagents.report.validation import (
    apply_literal_replacements,
    apply_section_patches,
    normalize_literal_replacements,
)
from tradingagents.roles.project_manager import ProjectManager


def test_normalize_section_literal_replacement_and_apply():
    report = (
        "# 报告\n\n"
        "## 1. 核心观点\n\n"
        "电力设备板块资金流出 147.6 亿元。\n\n"
        "## 4. 新闻与情绪\n\n"
        "### 4.1 公司新闻与舆情\n\n"
        "电力设备板块资金流出 147.6 亿元，前值为 252.8 亿元。\n"
    )
    replacements = normalize_literal_replacements(
        [
            {
                "scope": {
                    "mode": "section",
                    "section": "4.1 公司新闻与舆情（10 篇）",
                    "occurrence": "all",
                },
                "old": "147.6 亿元",
                "new": "14.76 亿元",
                "expected_occurrences": 1,
                "fixes_issues": ["i-0001"],
            }
        ]
    )

    updated, results = apply_literal_replacements(report, replacements)

    assert results[0]["status"] == "applied"
    assert results[0]["matched_occurrences"] == 1
    assert results[0]["remaining_outside_scope"] == 1
    assert "14.76 亿元" in updated
    # 1.1 章节内的旧值保留，提醒 PM 补充另一处替换或使用 report scope
    assert updated.count("147.6 亿元") == 1


def test_report_scope_requires_expected_occurrences_and_replaces_all():
    report = "A 147.6 亿元 B 147.6 亿元 C 252.8 亿元"
    replacements = normalize_literal_replacements(
        [
            {
                "scope": {"mode": "report", "occurrence": "all"},
                "old": "147.6 亿元",
                "new": "14.76 亿元",
                "expected_occurrences": 2,
            }
        ]
    )

    updated, results = apply_literal_replacements(report, replacements)

    assert results[0]["status"] == "applied"
    assert updated.count("14.76 亿元") == 2
    assert "147.6 亿元" not in updated
    assert results[0]["remaining_outside_scope"] == 0


def test_report_scope_count_mismatch_fails():
    report = "only one 147.6 亿元 occurrence"
    replacements = normalize_literal_replacements(
        [
            {
                "scope": {"mode": "report"},
                "old": "147.6 亿元",
                "new": "14.76 亿元",
                "expected_occurrences": 2,
            }
        ]
    )

    _, results = apply_literal_replacements(report, replacements)

    assert results[0]["status"] == "failed"
    assert "expected 2" in results[0]["error"]


def test_report_scope_requires_expected_occurrences():
    with pytest.raises(ValueError, match="expected_occurrences"):
        normalize_literal_replacements(
            [
                {
                    "scope": {"mode": "report"},
                    "old": "147.6 亿元",
                    "new": "14.76 亿元",
                }
            ]
        )


def test_context_scope_only_replaces_matching_context():
    report = "流入 10 亿元；流出 10 亿元；其他 10 亿元"
    replacements = normalize_literal_replacements(
        [
            {
                "scope": {
                    "mode": "context",
                    "context_before": "流出 ",
                    "occurrence": "all",
                },
                "old": "10 亿元",
                "new": "8 亿元",
                "expected_occurrences": 1,
            }
        ]
    )

    updated, results = apply_literal_replacements(report, replacements)

    assert results[0]["status"] == "applied"
    assert updated == "流入 10 亿元；流出 8 亿元；其他 10 亿元"


def test_section_patch_matches_heading_by_number():
    report = "# 报告\n\n### 4.1 公司新闻与舆情（10 篇，2026-10-27 至 12-02）\n\n旧内容 [ev-0001]\n"
    patched = apply_section_patches(
        report,
        [
            {
                "section": "4.1 公司新闻与舆情（10 篇）",
                "replacement_markdown": "新内容 [ev-0001]",
            }
        ],
    )

    assert "新内容" in patched
    assert "旧内容" not in patched


def test_section_patch_rejects_destructive_shrink():
    old_body = "\n\n".join(
        f"### Part {index}\n\n" + ("content " * 40) for index in range(1, 4)
    )
    report = f"# Report\n\n## Technicals\n\n{old_body}\n\n## Next\n\nkeep\n"

    with pytest.raises(ValueError, match="too destructive"):
        apply_section_patches(
            report,
            [
                {
                    "section": "Technicals",
                    "replacement_markdown": "### Part 1\n\nshort body",
                }
            ],
        )


def test_section_patch_allows_normal_full_replacement():
    old_body = "\n\n".join(
        f"### Part {index}\n\n" + ("content " * 40) for index in range(1, 4)
    )
    report = f"# Report\n\n## Technicals\n\n{old_body}\n\n## Next\n\nkeep\n"
    replacement = old_body.replace("Part 2", "Part 2 updated")

    patched = apply_section_patches(
        report,
        [{"section": "Technicals", "replacement_markdown": replacement}],
    )

    assert "Part 2 updated" in patched
    assert "Part 3" in patched
    assert "keep" in patched


def test_section_patch_non_strict_records_rejection_and_keeps_body():
    from tradingagents.report.validation import apply_section_patches_detailed

    old_body = "\n\n".join(
        f"### Part {index}\n\n" + ("content " * 40) for index in range(1, 4)
    )
    report = f"# Report\n\n## Technicals\n\n{old_body}\n\n## Next\n\nkeep\n"

    updated, results = apply_section_patches_detailed(
        report,
        [
            {
                "section": "Technicals",
                "replacement_markdown": "### Part 1\n\nshort body",
            }
        ],
        strict=False,
    )

    assert updated == report
    assert results[0]["status"] == "rejected"
    assert "too destructive" in results[0]["error"]


def test_parse_and_check_review_rejects_destructive_section_patch():
    old_body = "\n\n".join(
        f"### Part {index}\n\n" + ("content " * 40) for index in range(1, 4)
    )
    draft = f"# Report\n\n## Technicals\n\n{old_body}\n\n## Next\n\nkeep\n"
    manager = ProjectManager()
    payload = {
        "verdict": "needs_revision",
        "analytical_bias": "cautious",
        "confidence": "medium",
        "issues": [
            {
                "severity": "low",
                "category": "structure",
                "impact": "text_only",
                "location": "Technicals",
                "problem": "fix wording",
                "required_fix": "rewrite",
            }
        ],
        "section_patches": [
            {
                "section": "Technicals",
                "replacement_markdown": "### Part 1\n\nshort body",
            }
        ],
        "literal_replacements": [],
        "cited_evidence": [],
        "data_gaps": [],
        "review_summary": "needs wording fix",
    }

    with pytest.raises(ValueError, match="too destructive"):
        manager._parse_and_check_review(json.dumps(payload), draft)


def test_review_matches_draft_requires_matching_digest():
    review = SimpleNamespace(fields={"draft_sha256": "abc"})

    assert ProjectManager._review_matches_draft(review, "abc")
    assert not ProjectManager._review_matches_draft(review, "def")
    assert not ProjectManager._review_matches_draft(
        SimpleNamespace(fields={}), "abc"
    )


def test_issue_addressed_matches_section_numbers_and_replacements():
    issue = {
        "issue_id": "i-0001",
        "severity": "high",
        "location": "Section 4.1 (新闻、宏观与情绪 -> 公司新闻与舆情)",
        "problem": "报告写 147.6 亿元，但证据为 14.76 亿元",
        "required_fix": "改为 14.76 亿元",
    }
    assert ProjectManager._issue_addressed(
        issue,
        [{"section": "4.1 公司新闻与舆情（10 篇）"}],
        [],
    )

    replacement_results = [
        {
            "id": "lr-0001",
            "status": "applied",
            "old": "147.6 亿元",
            "fixes_issues": [],
        }
    ]
    assert ProjectManager._issue_addressed(issue, [], replacement_results)


def test_literal_replacement_errors_report_leftovers_and_failures():
    results = [
        {
            "id": "lr-0001",
            "status": "applied",
            "occurrence": "all",
            "old": "147.6 亿元",
            "remaining_outside_scope": 1,
        },
        {
            "id": "lr-0002",
            "status": "failed",
            "old": "252.8 亿元",
            "error": "old text not found in the target scope",
        },
    ]

    errors = ProjectManager._literal_replacement_errors(
        results,
        "报告仍包含 252.8 亿元",
        "报告仍包含 252.8 亿元",
    )

    assert any("left 1 occurrence" in error for error in errors)
    assert any("lr-0002 failed" in error for error in errors)


def test_literal_replacement_error_is_satisfied_when_old_already_absent():
    results = [
        {
            "id": "lr-0001",
            "status": "failed",
            "old": "[df-0001, df-0005]",
            "error": "old text not found in the target scope",
        }
    ]

    errors = ProjectManager._literal_replacement_errors(
        results,
        "报告已由章节补丁移除 df 引用",
        "报告包含 [df-0001, df-0005] 引用",
    )

    assert errors == []
    assert results[0]["status"] == "already_satisfied"


def test_literal_replacement_error_flags_target_absent_from_draft():
    results = [
        {
            "id": "lr-0001",
            "status": "failed",
            "old": "- Dec 20 (46.2M) [ev-0025]",
            "error": "old text not found in the target scope",
        }
    ]

    errors = ProjectManager._literal_replacement_errors(
        results,
        "draft without the phantom line",
        "draft without the phantom line",
    )

    assert results[0]["status"] == "stale_target"
    assert len(errors) == 1
    assert "stale or hallucinated" in errors[0]


class _DraftRunner:
    def __init__(self, draft: str):
        self.draft = draft

    def run(self, spec, ctx, state=None):
        from tradingagents.roles.base import RoleOutput

        output = RoleOutput(
            role_id=spec.role_id,
            narrative="draft",
            fields={
                "draft_report": self.draft,
                "required_sections": [],
                "validation_errors": [],
                "preset": "us-simple",
                "draft_path": "report/draft.md",
            },
        )
        ctx.prior_outputs[spec.role_id] = output
        return output


def _finalize_ctx(tmp_path, draft: str, include_adjustment_log: bool | None = None):
    from tradingagents.models.recipe import RoleSpec

    args = {}
    if include_adjustment_log is not None:
        args["include_adjustment_log"] = include_adjustment_log
    reporter = RoleSpec(
        role_id="report_generator",
        display_name_key="report.sections.report_generator",
        template="report/us/simple/report_spec.yaml",
        args=args,
    )
    ctx = SimpleNamespace(
        run_id=tmp_path.name,
        run_dir=tmp_path,
        ticker="300432",
        lang="zh-CN",
        model_tier="deep",
        recipe=SimpleNamespace(
            team=SimpleNamespace(report_generator=["report_generator"]),
            roles={"report_generator": reporter},
        ),
        evidence=SimpleNamespace(evidence_ids={"ev-0001"}),
        prior_outputs={},
        shared_state={"role_runner": _DraftRunner(draft)},
    )
    ctx.shared_state["role_runner"].run(reporter, ctx)
    return ctx


def _pm_review(issue_location: str, literal_replacements):
    from tradingagents.roles.base import RoleOutput

    return RoleOutput(
        role_id="project_manager",
        stance="cautious",
        narrative="发现数值错误",
        cited_evidence=["ev-0001"],
        fields={
            "verdict": "needs_revision",
            "analytical_bias": "cautious",
            "confidence": "medium",
            "issues": [
                {
                    "issue_id": "i-0001",
                    "severity": "high",
                    "category": "evidence",
                    "impact": "text_only",
                    "location": issue_location,
                    "problem": "报告写 147.6 亿元，但证据为 14.76 亿元",
                    "required_fix": "改为 14.76 亿元",
                }
            ],
            "section_patches": [],
            "literal_replacements": literal_replacements,
            "data_gaps": [],
            "forbidden_terms": {},
            "disclosure_groups": [],
        },
    )


def test_finalize_applies_report_scoped_replacement_and_writes_audit(tmp_path):
    import json

    draft = (
        "# 300432\n\n"
        "## 1. 核心观点\n\n"
        "资金流出 147.6 亿元。[ev-0001]\n\n"
        "## 4. 新闻与情绪\n\n"
        "### 4.1 公司新闻与舆情\n\n"
        "资金流出 147.6 亿元。[ev-0001]\n"
    )
    ctx = _finalize_ctx(tmp_path, draft)
    manager = ProjectManager()
    review = _pm_review(
        "Section 4.1 (新闻、宏观与情绪 -> 公司新闻与舆情)",
        [
            {
                "id": "lr-0001",
                "scope": {"mode": "report", "occurrence": "all"},
                "old": "147.6 亿元",
                "new": "14.76 亿元",
                "expected_occurrences": 2,
                "fixes_issues": ["i-0001"],
                "evidence_ids": ["ev-0001"],
            }
        ],
    )

    final = manager.finalize_report(ctx, draft, review)

    assert final.fields["generated_files"]
    report_text = Path(final.fields["generated_files"][0]).read_text(encoding="utf-8")
    body = strip_adjustment_log(report_text)
    assert "147.6 亿元" not in body
    assert body.count("14.76 亿元") == 2
    assert "adjustment-log:start" in report_text
    assert "147.6 亿元" in report_text

    audit = json.loads(
        (tmp_path / "outputs" / "report_review.json").read_text(encoding="utf-8")
    )
    assert audit["schema_version"] == "2"
    assert audit["status"] == "passed"
    assert audit["application"]["literal_replacements"][0]["status"] == "applied"
    assert audit["application"]["literal_replacements"][0]["replaced_occurrences"] == 2
    assert audit["validation"]["before"] == []
    assert audit["validation"]["after"] == []
    assert audit["final"]["sha256"]
    assert audit["adjustment_log"]["included"] is True
    assert audit["adjustment_log"]["count"] >= 1
    assert Path(audit["adjustment_log"]["path"]).exists()
    assert (tmp_path / "report" / "attempts" / "001" / "review.json").exists()
    assert (tmp_path / "report" / "attempts" / "001" / "final.md").exists()
    history = json.loads(
        (tmp_path / "report" / "review_history.json").read_text(encoding="utf-8")
    )
    assert history["latest_review_id"] == "rr-0001"
    assert history["final"]["review_id"] == "rr-0001"


def test_finalize_can_disable_adjustment_log(tmp_path):
    draft = "# 300432\n\n## 1. 核心观点\n\n资金流出 14.76 亿元。[ev-0001]\n"
    ctx = _finalize_ctx(tmp_path, draft, include_adjustment_log=False)
    manager = ProjectManager()

    final = manager.finalize_report(ctx, draft, _approved_review())

    report_text = Path(final.fields["generated_files"][0]).read_text(encoding="utf-8")
    assert "adjustment-log:start" not in report_text
    assert not (tmp_path / "report" / "adjustment_log.md").exists()

    audit = json.loads(
        (tmp_path / "outputs" / "report_review.json").read_text(encoding="utf-8")
    )
    assert audit["adjustment_log"]["included"] is False
    assert audit["adjustment_log"]["count"] == 0
    assert audit["adjustment_log"]["path"] == ""


def test_finalize_rejects_section_scoped_replacement_with_leftovers(
    tmp_path, monkeypatch
):
    from tradingagents.report.validation import ReportValidationError

    monkeypatch.setenv("TRADINGAGENTS_VALIDATION_BLOCKING", "1")

    draft = (
        "# 300432\n\n"
        "## 1. 核心观点\n\n"
        "资金流出 147.6 亿元。\n\n"
        "## 4. 新闻与情绪\n\n"
        "### 4.1 公司新闻与舆情\n\n"
        "资金流出 147.6 亿元。\n"
    )
    ctx = _finalize_ctx(tmp_path, draft)
    manager = ProjectManager()
    review = _pm_review(
        "Section 4.1 (新闻、宏观与情绪 -> 公司新闻与舆情)",
        [
            {
                "id": "lr-0001",
                "scope": {
                    "mode": "section",
                    "section": "4.1 公司新闻与舆情",
                    "occurrence": "all",
                },
                "old": "147.6 亿元",
                "new": "14.76 亿元",
                "expected_occurrences": 1,
            }
        ],
    )

    with pytest.raises(ReportValidationError) as exc_info:
        manager.finalize_report(ctx, draft, review)

    assert "outside its scope" in str(exc_info.value)
    import json

    audit = json.loads(
        (tmp_path / "outputs" / "report_review.json").read_text(encoding="utf-8")
    )
    assert audit["status"] == "failed"
    assert audit["validation"]["status"] == "failed"
    assert any("outside its scope" in error for error in audit["validation"]["after"])


def test_finalize_rejects_destructive_section_patch_and_preserves_attempt(
    tmp_path, monkeypatch
):
    from tradingagents.report.validation import ReportValidationError

    monkeypatch.setenv("TRADINGAGENTS_VALIDATION_BLOCKING", "1")
    old_body = "\n\n".join(
        f"### Part {index}\n\n" + "body [ev-0001] " * 20
        for index in range(1, 4)
    )
    draft = f"# 300432\n\n## Technicals\n\n{old_body}\n"
    ctx = _finalize_ctx(tmp_path, draft)
    manager = ProjectManager()
    review = _approved_review()
    review.fields["section_patches"] = [
        {
            "section": "Technicals",
            "replacement_markdown": "### Part 1\n\nshort body",
        }
    ]

    with pytest.raises(ReportValidationError) as exc_info:
        manager.finalize_report(ctx, draft, review)

    assert "too destructive" in str(exc_info.value)
    attempt_review = tmp_path / "report" / "attempts" / "001" / "review.json"
    assert attempt_review.exists()
    audit = json.loads(attempt_review.read_text(encoding="utf-8"))
    assert audit["status"] == "failed"
    assert audit["application"]["section_patches"][0]["status"] == "rejected"
    assert any(
        "too destructive" in error for error in audit["validation"]["after"]
    )


def test_finalize_suppresses_literal_replacement_errors_in_validation_only_mode(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRADINGAGENTS_VALIDATION_BLOCKING", "0")

    draft = (
        "# 300432\n\n"
        "## 1. 核心观点\n\n"
        "资金流出 147.6 亿元。\n\n"
        "## 4. 新闻与情绪\n\n"
        "### 4.1 公司新闻与舆情\n\n"
        "资金流出 147.6 亿元。\n"
    )
    ctx = _finalize_ctx(tmp_path, draft)
    manager = ProjectManager()
    review = _pm_review(
        "Section 4.1 (新闻、宏观与情绪 -> 公司新闻与舆情)",
        [
            {
                "id": "lr-0001",
                "scope": {
                    "mode": "section",
                    "section": "4.1 公司新闻与舆情",
                    "occurrence": "all",
                },
                "old": "147.6 亿元",
                "new": "14.76 亿元",
                "expected_occurrences": 1,
            }
        ],
    )

    result = manager.finalize_report(ctx, draft, review)

    assert result.fields["generated_files"]
    audit = result.fields["report_metadata"]
    assert audit["status"] == "passed"
    assert audit["validation"]["status"] == "passed"
    assert audit["validation"]["validation_only"] is True
    assert audit["validation"]["suppressed_errors"]
    assert any(
        "outside its scope" in error
        for error in audit["validation"]["suppressed_errors"]
    )
    assert any("outside its scope" in warning for warning in audit["warnings"])


def test_finalize_fails_on_analysis_impact_and_keeps_attempt_history(tmp_path, monkeypatch):
    from tradingagents.report.validation import ReportValidationError

    monkeypatch.setenv("TRADINGAGENTS_VALIDATION_BLOCKING", "1")

    draft = (
        "# 300432\n\n"
        "## 1. 核心观点\n\n"
        "资金流出 147.6 亿元。[ev-0001]\n"
    )
    ctx = _finalize_ctx(tmp_path, draft)
    manager = ProjectManager()
    review = _pm_review(
        "Section 1 核心观点",
        [
            {
                "id": "lr-0001",
                "scope": {"mode": "report"},
                "old": "147.6 亿元",
                "new": "14.76 亿元",
                "expected_occurrences": 1,
                "evidence_ids": ["ev-0001"],
            }
        ],
    )
    review.fields["issues"][0]["impact"] = "analysis"
    review.fields["issues"][0]["problem"] = "conclusion contradicts evidence"
    review.fields["issues"][0]["required_fix"] = "rewrite the conclusion"

    with pytest.raises(ReportValidationError) as exc_info:
        manager.finalize_report(ctx, draft, review)

    assert "user-initiated re-analysis" in str(exc_info.value)

    attempt_review = tmp_path / "report" / "attempts" / "001" / "review.json"
    attempt_draft = tmp_path / "report" / "attempts" / "001" / "draft.md"
    assert attempt_review.exists()
    assert attempt_draft.exists()
    assert not (tmp_path / "report" / "attempts" / "001" / "final.md").exists()

    audit = json.loads(attempt_review.read_text(encoding="utf-8"))
    assert audit["schema_version"] == "2"
    assert audit["status"] == "failed"
    assert audit["issues"][0]["impact"] == "analysis"

    history = json.loads(
        (tmp_path / "report" / "review_history.json").read_text(encoding="utf-8")
    )
    assert history["latest_review_id"] == "rr-0001"
    assert len(history["attempts"]) == 1
    assert history["attempts"][0]["status"] == "failed"
    assert history["attempts"][0]["analysis_impact_count"] == 1
    assert "final" not in history

    pointer = json.loads(
        (tmp_path / "outputs" / "report_review.json").read_text(encoding="utf-8")
    )
    assert pointer["attempt"] == 1
    assert pointer["history_path"].endswith("review_history.json")
    assert pointer["attempt_path"].replace("\\", "/").endswith("001/review.json")


def test_finalize_suppresses_analysis_impact_in_validation_only_mode(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRADINGAGENTS_VALIDATION_BLOCKING", "0")
    draft = (
        "# 300432\n\n"
        "## 1. 核心观点\n\n"
        "资金流出 147.6 亿元。[ev-0001]\n"
    )
    ctx = _finalize_ctx(tmp_path, draft)
    manager = ProjectManager()
    review = _pm_review(
        "Section 1 核心观点",
        [
            {
                "id": "lr-0001",
                "scope": {"mode": "report"},
                "old": "147.6 亿元",
                "new": "14.76 亿元",
                "expected_occurrences": 1,
                "evidence_ids": ["ev-0001"],
            }
        ],
    )
    review.fields["issues"][0]["impact"] = "analysis"
    review.fields["issues"][0]["problem"] = "conclusion contradicts evidence"
    review.fields["issues"][0]["required_fix"] = "rewrite the conclusion"

    result = manager.finalize_report(ctx, draft, review)

    assert result.fields["generated_files"]
    audit = result.fields["report_metadata"]
    assert audit["status"] == "passed"
    assert audit["validation"]["validation_only"] is True
    assert audit["validation"]["suppressed"]
    assert any(
        "user-initiated re-analysis" in message
        for message in audit["validation"]["suppressed"]
    )


def test_repeated_finalize_preserves_previous_attempt(tmp_path):
    draft = (
        "# 300432\n\n"
        "## 1. 核心观点\n\n"
        "资金流出 14.76 亿元。[ev-0001]\n"
    )
    ctx = _finalize_ctx(tmp_path, draft)
    manager = ProjectManager()

    first = manager.finalize_report(ctx, draft, _approved_review())
    assert first.fields["generated_files"]

    second = manager.finalize_report(ctx, draft, _approved_review())
    assert second.fields["generated_files"]

    attempts_dir = tmp_path / "report" / "attempts"
    assert (attempts_dir / "001" / "review.json").exists()
    assert (attempts_dir / "001" / "final.md").exists()
    assert (attempts_dir / "002" / "review.json").exists()
    assert (attempts_dir / "002" / "final.md").exists()

    history = json.loads(
        (tmp_path / "report" / "review_history.json").read_text(encoding="utf-8")
    )
    assert [item["attempt"] for item in history["attempts"]] == [1, 2]
    assert history["latest_review_id"] == "rr-0002"
    assert history["final"]["review_id"] == "rr-0002"


def _approved_review():
    from tradingagents.roles.base import RoleOutput

    return RoleOutput(
        role_id="project_manager",
        stance="neutral",
        narrative="审核通过",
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
            "review_summary": "审核通过",
            "forbidden_terms": {},
            "disclosure_groups": [],
        },
    )


def test_finalize_preserves_legacy_review_before_first_attempt(tmp_path):
    old_review = {
        "verdict": "needs_revision",
        "status": "failed",
        "validation_errors": ["old validation error"],
        "issues": [],
    }
    (tmp_path / "outputs").mkdir()
    (tmp_path / "outputs" / "report_review.json").write_text(
        json.dumps(old_review, ensure_ascii=False),
        encoding="utf-8",
    )
    (tmp_path / "outputs" / "project_manager.json").write_text(
        json.dumps({"role_id": "project_manager", "fields": old_review}),
        encoding="utf-8",
    )

    draft = "# 300432\n\n## 1. 核心观点\n\n资金流出 14.76 亿元。[ev-0001]\n"
    ctx = _finalize_ctx(tmp_path, draft)
    manager = ProjectManager()
    manager.finalize_report(ctx, draft, _approved_review())

    legacy_review_path = (
        tmp_path / "report" / "attempts" / "000_legacy" / "review.json"
    )
    assert legacy_review_path.exists()
    legacy = json.loads(legacy_review_path.read_text(encoding="utf-8"))
    assert legacy["legacy"] is True
    assert legacy["verdict"] == "needs_revision"
    assert (
        tmp_path / "report" / "attempts" / "000_legacy" / "project_manager.json"
    ).exists()
    assert (tmp_path / "report" / "attempts" / "001" / "review.json").exists()

    history = json.loads(
        (tmp_path / "report" / "review_history.json").read_text(encoding="utf-8")
    )
    assert history["legacy"]["verdict"] == "needs_revision"
    assert history["latest_review_id"] == "rr-0001"


def test_parse_review_output_defaults_material_issue_to_analysis():
    manager = ProjectManager()
    review = manager.parse_review_output(
        json.dumps(
            {
                "verdict": "needs_revision",
                "analytical_bias": "cautious",
                "confidence": "medium",
                "issues": [
                    {
                        "severity": "high",
                        "category": "evidence",
                        "location": "Section 1",
                        "problem": "数据错误",
                        "required_fix": "修正为证据值",
                    }
                ],
                "section_patches": [],
                "literal_replacements": [],
                "cited_evidence": [],
                "data_gaps": [],
                "review_summary": "需要修订",
            },
            ensure_ascii=False,
        )
    )

    assert review.fields["review_schema_version"] == 2
    assert review.fields["issues"][0]["impact"] == "analysis"


def test_parse_review_output_keeps_text_only_impact():
    manager = ProjectManager()
    review = manager.parse_review_output(
        json.dumps(
            {
                "verdict": "needs_revision",
                "analytical_bias": "neutral",
                "confidence": "medium",
                "issues": [
                    {
                        "severity": "high",
                        "category": "citation",
                        "impact": "text_only",
                        "location": "Section 4.1",
                        "problem": "引用 ID 错误",
                        "required_fix": "修正 ID",
                    }
                ],
                "section_patches": [],
                "literal_replacements": [],
                "cited_evidence": [],
                "data_gaps": [],
                "review_summary": "需要修订",
            },
            ensure_ascii=False,
        )
    )

    assert review.fields["issues"][0]["impact"] == "text_only"


def test_literal_replacement_evidence_filter_drops_feedback_ids():
    from tradingagents.roles.base import RoleOutput

    review = RoleOutput(
        role_id="project_manager",
        fields={
            "literal_replacements": [
                {
                    "id": "lr-0001",
                    "evidence_ids": ["df-0013", "ev-0001"],
                }
            ]
        },
    )
    manager = ProjectManager()

    invalid = manager._filter_literal_replacement_evidence(review, {"ev-0001"})

    assert invalid == ["df-0013"]
    assert review.fields["literal_replacements"][0]["evidence_ids"] == ["ev-0001"]
    assert "df-0013" in review.fields["literal_replacement_warnings"][0]


def test_cited_evidence_filter_drops_feedback_ids_but_rejects_unknown_evidence():
    from tradingagents.roles.base import RoleOutput

    manager = ProjectManager()
    review = RoleOutput(
        role_id="project_manager",
        fields={},
        cited_evidence=["ev-0001", "df-0013"],
    )

    dropped = manager._filter_cited_evidence(review, {"ev-0001"})

    assert dropped == ["df-0013"]
    assert review.cited_evidence == ["ev-0001"]
    assert "df-0013" in review.fields["review_warnings"][0]

    unknown = RoleOutput(
        role_id="project_manager",
        fields={},
        cited_evidence=["ev-9999"],
    )
    with pytest.raises(ValueError, match="unknown evidence IDs"):
        manager._filter_cited_evidence(unknown, {"ev-0001"})


def test_record_review_failure_writes_attempt_and_compatibility_pointer(tmp_path):
    draft = "# 300432\n\n## 1. 核心观点\n\n资金流出 14.76 亿元。[ev-0001]\n"
    ctx = _finalize_ctx(tmp_path, draft)
    manager = ProjectManager()

    manager.record_review_failure(
        ctx,
        ctx.prior_outputs["report_generator"],
        draft,
        ValueError(
            "PM review literal replacements cited unknown evidence IDs: df-0013"
        ),
    )

    attempt_review = tmp_path / "report" / "attempts" / "001" / "review.json"
    assert attempt_review.exists()
    assert (tmp_path / "report" / "attempts" / "001" / "draft.md").exists()
    audit = json.loads(attempt_review.read_text(encoding="utf-8"))
    assert audit["status"] == "failed"
    assert audit["failure_stage"] == "pm_review"
    assert "df-0013" in audit["validation_errors"][0]

    history = json.loads(
        (tmp_path / "report" / "review_history.json").read_text(encoding="utf-8")
    )
    assert history["attempts"][0]["status"] == "failed"
    assert history["attempts"][0]["validation_status"] == "failed"

    pointer = json.loads(
        (tmp_path / "outputs" / "report_review.json").read_text(encoding="utf-8")
    )
    assert pointer["status"] == "failed"
    assert pointer["failure_stage"] == "pm_review"
    assert "df-0013" in pointer["validation_errors"][0]

def test_normalize_literal_replacements_rejects_new_containing_old():
    with pytest.raises(ValueError, match="new text contains the old text"):
        normalize_literal_replacements(
            [
                {
                    "id": "lr-0001",
                    "old": "**Analysis Tendency:** Cautious",
                    "new": "**Analytical Bias:** Cautious\n"
                    "**Analysis Tendency:** Cautious",
                }
            ]
        )

def test_literal_replacement_tolerates_unicode_spaces_and_markdown_emphasis():
    report = (
        "## 1. Core View\n\n"
        "Capital actions: 230\u202fbillion CNY perpetual bond and 2.88\u202fbillion CNY NPL ABS.\n\n"
        "**Main-force outflows** were ~16.6\u202fbillion CNY over Dec 11\u201315.\n"
    )
    replacements = normalize_literal_replacements(
        [
            {
                "id": "lr-0001",
                "scope": {"mode": "section", "section": "1. Core View", "occurrence": "all"},
                "old": "230 billion CNY perpetual bond and 2.88 billion CNY NPL ABS",
                "new": "23 billion CNY perpetual bond and 0.288 billion CNY NPL ABS",
                "expected_occurrences": 1,
                "fixes_issues": ["i-0001"],
            },
            {
                "id": "lr-0002",
                "scope": {"mode": "report", "occurrence": "all"},
                "old": "Main-force outflows were ~16.6 billion CNY",
                "new": "Main-force outflows were ~1.66 billion CNY",
                "expected_occurrences": 1,
                "fixes_issues": ["i-0002"],
            },
        ]
    )

    updated, results = apply_literal_replacements(report, replacements)

    assert [r["status"] for r in results] == ["applied", "applied"]
    assert "23 billion CNY perpetual bond and 0.288 billion CNY NPL ABS" in updated
    assert "230\u202fbillion" not in updated
    assert "Main-force outflows were ~1.66 billion CNY" in updated
    assert "**" not in updated


def test_literal_replacement_still_flags_genuinely_absent_text():
    from tradingagents.report.validation import literal_text_contains

    report = "Net profit was 122.6\u202fbillion CNY [ev-0002]."
    assert literal_text_contains(report, "Net profit was 122.6 billion CNY [ev-0002].")
    assert not literal_text_contains(report, "Net profit was 999 billion CNY [ev-0002].")

def test_finalize_allows_analysis_impact_issue_addressed_by_applied_fix(tmp_path, monkeypatch):
    monkeypatch.setenv("TRADINGAGENTS_VALIDATION_BLOCKING", "1")
    draft = (
        "# 300432\n\n"
        "## 1. Core View\n\n"
        "Net outflow was 147.6 billion CNY. [ev-0001]\n"
    )
    ctx = _finalize_ctx(tmp_path, draft)
    manager = ProjectManager()
    review = _pm_review(
        "Section 1 Core View",
        [
            {
                "id": "lr-0001",
                "scope": {"mode": "report", "occurrence": "all"},
                "old": "147.6 billion CNY",
                "new": "14.76 billion CNY",
                "expected_occurrences": 1,
                "fixes_issues": ["i-0001"],
                "evidence_ids": ["ev-0001"],
            }
        ],
    )
    review.fields["issues"][0]["impact"] = "analysis"
    review.fields["issues"][0]["problem"] = "conclusion contradicts evidence"
    review.fields["issues"][0]["required_fix"] = "rewrite the conclusion"

    result = manager.finalize_report(ctx, draft, review)

    assert result.fields["generated_files"]
    audit = result.fields["report_metadata"]
    assert audit["status"] == "passed"
    assert audit["validation"]["after"] == []
    assert "user-initiated re-analysis" not in " ".join(audit["validation_errors"])
    assert audit["literal_replacements_applied"] == 1


def _multi_section_draft() -> str:
    return (
        "# 300432\n\n"
        "## 1. 核心观点\n\n"
        "资金流出 147.6 亿元。[ev-0001]\n\n"
        "## 4. 新闻与情绪\n\n"
        "资金流出 147.6 亿元。[ev-0001]\n\n"
        "## 6. 数据限制\n\n"
        "资金流出 147.6 亿元。[ev-0001]\n"
    )


def _per_section_replacements():
    return normalize_literal_replacements(
        [
            {
                "id": f"lr-{index:04d}",
                "scope": {
                    "mode": "section",
                    "section": section,
                    "occurrence": "all",
                },
                "old": "147.6 亿元",
                "new": "14.76 亿元",
                "expected_occurrences": 1,
                "fixes_issues": ["i-0001"],
                "evidence_ids": ["ev-0001"],
            }
            for index, section in enumerate(
                ["1. 核心观点", "4. 新闻与情绪", "6. 数据限制"], start=1
            )
        ]
    )


def test_section_replacements_cover_all_occurrences_without_leftovers():
    """每个章节一条 section 替换覆盖同一 old 的全部出现 -> 最终 0 残留。"""
    draft = _multi_section_draft()
    updated, results = apply_literal_replacements(
        draft, _per_section_replacements()
    )

    assert [result["status"] for result in results] == [
        "applied",
        "applied",
        "applied",
    ]
    assert [result["remaining_outside_scope"] for result in results] == [0, 0, 0]
    assert "147.6 亿元" not in updated
    assert updated.count("14.76 亿元") == 3
    assert ProjectManager._literal_replacement_errors(results, updated, draft) == []


def test_section_replacement_single_section_still_reports_final_leftovers():
    """反例：只替换一个章节，最终报告仍有 old -> 仍报 leftover。"""
    draft = _multi_section_draft()
    updated, results = apply_literal_replacements(
        draft, _per_section_replacements()[:1]
    )

    assert results[0]["status"] == "applied"
    assert results[0]["remaining_outside_scope"] == 2
    assert updated.count("147.6 亿元") == 2
    errors = ProjectManager._literal_replacement_errors(results, updated, draft)
    assert any("left 2 occurrence" in error for error in errors)


def test_finalize_accepts_per_section_replacements_covering_all_occurrences(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRADINGAGENTS_VALIDATION_BLOCKING", "1")
    draft = _multi_section_draft()
    ctx = _finalize_ctx(tmp_path, draft)
    manager = ProjectManager()
    review = _pm_review(
        "Section 1 核心观点",
        _per_section_replacements(),
    )

    final = manager.finalize_report(ctx, draft, review)

    assert final.fields["generated_files"]
    audit = final.fields["report_metadata"]
    assert audit["status"] == "passed"
    assert audit["validation"]["after"] == []
    assert audit["literal_replacements_applied"] == 3
    assert [
        result["remaining_outside_scope"]
        for result in audit["application"]["literal_replacements"]
    ] == [0, 0, 0]
    assert not any("outside its scope" in warning for warning in audit["warnings"])
