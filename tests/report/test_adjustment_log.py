"""报告修订记录附录的生成、隔离与 Reporter 开关测试。"""

from __future__ import annotations

import pytest

from tradingagents.report.adjustment_log import (
    ADJUSTMENT_LOG_END,
    ADJUSTMENT_LOG_START,
    append_adjustment_log,
    build_adjustment_log,
    strip_adjustment_log,
)
from tradingagents.report.validation import citation_review_notes, validate_report
from tradingagents.roles.report_generator import ReportConfig, ReportGenerator


def _build(lang: str = "zh-CN"):
    return build_adjustment_log(
        lang=lang,
        attempt=3,
        review_id="rr-0003",
        verdict="approved",
        validation_errors=[],
        citation_count=12,
        manual_review_count=0,
        section_patch_results=[
            {
                "section": "4.1 市场表现",
                "status": "applied",
                "old_excerpt": "旧章节内容",
                "new_excerpt": "新章节内容",
            }
        ],
        replacement_results=[
            {
                "status": "applied",
                "scope": "report",
                "old": "147.6 亿元",
                "new": "14.76 亿元",
                "reason": "修正金额量级",
                "fixes_issues": ["i-0001"],
            }
        ],
        manual_adjustments=[
            {
                "role_id": "fundamentals_analyst",
                "ref_id": "interest_bearing_debt_2026q3",
                "field": "value",
                "old": 25.36,
                "new": 43.28,
                "old_unit": "亿元",
                "new_unit": "亿元",
                "reason": "短借、长借与租赁负债之和",
                "source": "file",
                "confirmed": False,
            },
            {
                "role_id": "fundamentals_analyst",
                "field": "narrative",
                "old": "有息负债仅25.4亿元",
                "new": "有息负债合计43.28亿元",
                "reason": "同步修正正文",
                "source": "cli",
                "confirmed": True,
            },
        ],
        issues=[
            {
                "issue_id": "i-0001",
                "location": "4.1 市场表现",
                "problem": "成交量描述与数据不一致",
            }
        ],
        generated_at="2026-12-13T09:30:00",
    )


def test_build_adjustment_log_zh_table_and_classification():
    block, count = _build("zh-CN")

    assert count == 4
    assert ADJUSTMENT_LOG_START in block
    assert ADJUSTMENT_LOG_END in block
    assert "附：报告修订记录" in block
    assert "章节 4.1 市场表现" in block
    assert "成交量描述与数据不一致" in block
    assert "147.6 亿元" in block
    assert "14.76 亿元" in block
    assert "25.36 亿元" in block
    assert "43.28 亿元" in block
    assert "| 系统 |" in block
    assert "| 人工 |" in block
    assert "| 修订方式 | 角色 | 对象 | 原内容 | 修订后内容 | 修订原因 |" in block


def test_build_adjustment_log_en_labels():
    block, count = _build("en-US")

    assert count == 4
    assert "Appendix: Report Revision Log" in block
    assert "| Type | Role | Target | Original | Revised | Reason |" in block
    assert "System" in block
    assert "Manual" in block
    assert "Full report" in block


def test_manual_adjustment_chain_collapses_to_net_change():
    adjustments = [
        {
            "role_id": "news_analyst",
            "ref_id": "dr-006",
            "field": "value",
            "old": 48888.61,
            "new": -48.89,
            "old_unit": "万元",
            "new_unit": "亿元",
            "reason": "wrong conversion",
            "source": "cli",
        },
        {
            "role_id": "news_analyst",
            "ref_id": "dr-006",
            "field": "value",
            "old": -48.89,
            "new": -4.888861,
            "old_unit": "亿元",
            "new_unit": "亿元",
            "reason": "fix the ratio",
            "source": "cli",
        },
        {
            "role_id": "news_analyst",
            "ref_id": "dr-006",
            "field": "value",
            "old": -4.888861,
            "new": -48888.61,
            "old_unit": "亿元",
            "new_unit": "万元",
            "reason": "keep 万元 to match evidence",
            "source": "cli",
        },
    ]
    block, count = build_adjustment_log(
        lang="zh-CN",
        attempt=1,
        review_id="rr-0001",
        verdict="approved",
        validation_errors=[],
        manual_adjustments=adjustments,
        generated_at="2026-12-13T09:30:00",
    )

    assert count == 1
    assert "-48.89 亿元" not in block
    assert "-4.888861 亿元" not in block
    assert "48888.61 万元" in block
    assert "-48888.61 万元" in block
    assert "keep 万元 to match evidence" in block
    assert "3 次修订" in block


def test_chained_text_adjustments_collapse_to_net_change():
    adjustments = [
        {
            "role_id": "trader",
            "field": "narrative",
            "old": "旧文A",
            "new": "旧文B",
            "reason": "第一步",
            "source": "cli",
        },
        {
            "role_id": "trader",
            "field": "narrative",
            "old": "旧文B",
            "new": "旧文C",
            "reason": "第二步",
            "source": "cli",
        },
        {
            "role_id": "trader",
            "field": "narrative",
            "old": "独立旧文",
            "new": "独立新文",
            "reason": "另一处修订",
            "source": "cli",
        },
    ]
    block, count = build_adjustment_log(
        lang="zh-CN",
        attempt=1,
        review_id="rr-0001",
        verdict="approved",
        validation_errors=[],
        manual_adjustments=adjustments,
        generated_at="2026-12-13T09:30:00",
    )

    assert count == 2
    assert "旧文A" in block
    assert "旧文C" in block
    assert "旧文B" not in block
    assert "独立旧文" in block
    assert "2 次修订" in block


def test_noop_manual_adjustment_is_skipped():
    block, count = build_adjustment_log(
        lang="zh-CN",
        attempt=1,
        review_id="rr-0001",
        verdict="approved",
        validation_errors=[],
        manual_adjustments=[
            {
                "role_id": "trader",
                "field": "narrative",
                "old": "1.52亿股",
                "new": "1.52亿股",
                "reason": "no-op edit",
                "source": "cli",
            }
        ],
        generated_at="2026-12-13T09:30:00",
    )

    assert count == 0
    assert "1.52亿股" not in block


def test_manual_override_with_unchanged_value_is_disclosed_as_exemption():
    adjustments = [
        {
            "role_id": "sentiment_analyst",
            "ref_id": "r10",
            "field": "value",
            "old": 24.4,
            "new": 24.4,
            "old_unit": "billion USD",
            "new_unit": "billion USD",
            "reason": "原文为 $24. 4 billion，人工确认原值正确",
            "status": "manual_override",
            "allow_unverified": True,
            "confirmed": True,
            "original_rejection": {
                "ref_id": "r10",
                "failure_kind": "value_not_found",
                "reason": "value was not found in the cited evidence",
            },
            "source": "file",
        }
    ]

    block, count = build_adjustment_log(
        lang="zh-CN",
        attempt=1,
        review_id="rr-0001",
        verdict="approved",
        validation_errors=[],
        manual_adjustments=adjustments,
        generated_at="2026-12-13T09:30:00",
    )

    assert count == 1
    assert "人工确认豁免" in block
    assert "value_not_found" in block
    assert "24.4 billion USD" in block
    # 豁免行的“修订后内容”显示未修改文案，不再重复原值：原值只出现一次
    assert block.count("24.4 billion USD") == 1
    assert "未修改（保留原值）" in block
    assert "人工确认原值正确" in block

    block_en, count_en = build_adjustment_log(
        lang="en-US",
        attempt=1,
        review_id="rr-0001",
        verdict="approved",
        validation_errors=[],
        manual_adjustments=adjustments,
        generated_at="2026-12-13T09:30:00",
    )
    assert count_en == 1
    assert "Manual exemption" in block_en
    assert "value_not_found" in block_en
    assert block_en.count("24.4 billion USD") == 1
    assert "Unchanged (original kept)" in block_en


def test_manual_adjustment_chain_returning_to_origin_is_hidden():
    adjustments = [
        {
            "role_id": "news_analyst",
            "ref_id": "dr-007",
            "field": "value",
            "old": 46774.5,
            "new": -46774.5,
            "old_unit": "万元",
            "new_unit": "万元",
            "reason": "add sign",
            "source": "cli",
        },
        {
            "role_id": "news_analyst",
            "ref_id": "dr-007",
            "field": "value",
            "old": -46774.5,
            "new": 46774.5,
            "old_unit": "万元",
            "new_unit": "万元",
            "reason": "revert sign",
            "source": "cli",
        },
    ]
    block, count = build_adjustment_log(
        lang="en-US",
        attempt=1,
        review_id="rr-0001",
        verdict="approved",
        validation_errors=[],
        manual_adjustments=adjustments,
        generated_at="2026-12-13T09:30:00",
    )

    assert count == 0
    assert "dr-007" not in block
    assert "No system or manual revisions were applied" in block


def test_build_adjustment_log_without_rows():
    block, count = build_adjustment_log(
        lang="zh-CN",
        attempt=1,
        review_id="rr-0001",
        verdict="approved",
        validation_errors=[],
        generated_at="2026-12-13T09:30:00",
    )

    assert count == 0
    assert "本次报告未应用系统或人工修订。" in block
    assert "| 修订方式 |" not in block


def test_append_is_idempotent_and_strip_removes_block():
    body = "# Report\n\n## 1. Core\n\n[ev-0001]"
    block, _ = _build()

    once = append_adjustment_log(body, block)
    twice = append_adjustment_log(once, block)

    assert once == twice
    assert once.count(ADJUSTMENT_LOG_START) == 1
    assert strip_adjustment_log(once).strip() == body


def test_validate_report_ignores_adjustment_log_content():
    body = "# Report\n\n## 1. Core\n\n[ev-0001]"
    block = (
        f"{ADJUSTMENT_LOG_START}\n"
        "---\n## 附：报告修订记录\n\n"
        "买入信号，旧值 [ev-9999]，写作说明 ev-XXXX。\n"
        f"{ADJUSTMENT_LOG_END}"
    )
    report = append_adjustment_log(body, block)

    errors = validate_report(
        report,
        required_sections=[],
        evidence_ids={"ev-0001"},
        forbidden_terms=["买入"],
        disclosure_groups=[],
    )

    assert errors == []
    assert citation_review_notes(report) == []


def test_reporter_include_adjustment_log_switch():
    role = ReportGenerator(ReportConfig())
    assert role.config.include_adjustment_log is True

    role.configure({"include_adjustment_log": False})
    assert role.config.include_adjustment_log is False

    role.configure({"include_adjustment_log": "true"})
    assert role.config.include_adjustment_log is True

    with pytest.raises(ValueError):
        role.configure({"include_adjustment_log": 123})


def test_pm_reads_switch_from_recipe_before_cached_output():
    from types import SimpleNamespace

    from tradingagents.roles.base import RoleOutput
    from tradingagents.roles.project_manager import ProjectManager

    draft = RoleOutput(role_id="report_generator")
    off = SimpleNamespace(
        recipe=SimpleNamespace(
            roles={
                "report_generator": SimpleNamespace(
                    args={"include_adjustment_log": False}
                )
            }
        )
    )
    on = SimpleNamespace(
        recipe=SimpleNamespace(
            roles={"report_generator": SimpleNamespace(args={})}
        )
    )

    assert ProjectManager._include_adjustment_log(off, draft) is False
    assert ProjectManager._include_adjustment_log(on, draft) is True
    assert (
        ProjectManager._include_adjustment_log(SimpleNamespace(recipe=None), draft)
        is True
    )
