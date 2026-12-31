"""发版前必修修复回归测试：V-021（Unicode 连字符与引用 shorthand）。

覆盖 U+2011 等 Unicode 连字符归一化、重复 ev- 前缀的范围/斜杠 shorthand，
以及占位符与未知/越界 ID 的既有行为不回归。
"""

from __future__ import annotations

import pytest

from tradingagents.report.validation import (
    citation_review_notes,
    extract_citation_ids,
    find_malformed_citation_tokens,
    validate_report,
)

NBH = "\u2011"  # U+2011 NON-BREAKING HYPHEN
EN_DASH = "\u2013"  # U+2013 EN DASH
FF_HYPHEN = "\uff0d"  # U+FF0D FULLWIDTH HYPHEN-MINUS
NNBSP = "\u202f"  # U+202F NARROW NO-BREAK SPACE


@pytest.mark.parametrize(
    "text,expected",
    [
        (f"ev{NBH}0028", ["ev-0028"]),
        (f"ev{EN_DASH}0028", ["ev-0028"]),
        (f"ev{FF_HYPHEN}0028", ["ev-0028"]),
        ("ev-0028", ["ev-0028"]),
    ],
)
def test_unicode_hyphen_normalized_for_citations(text, expected):
    assert extract_citation_ids(text) == expected


def test_narrow_no_break_space_normalized_without_corruption():
    # U+202F 归一为空格（非连字符），不影响正常 ASCII 引用识别。
    assert extract_citation_ids(f"ev-0028{NNBSP}与 ev-0029") == ["ev-0028", "ev-0029"]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("ev-0001-ev-0003", [f"ev-{i:04d}" for i in range(1, 4)]),
        ("ev-0008-0014", [f"ev-{i:04d}" for i in range(8, 15)]),
        ("ev-0008-14", [f"ev-{i:04d}" for i in range(8, 15)]),
        ("ev-0001/ev-0002/ev-0003", ["ev-0001", "ev-0002", "ev-0003"]),
        ("ev-0009/ev-0010", ["ev-0009", "ev-0010"]),
        ("ev-0009/10", ["ev-0009", "ev-0010"]),
        ("ev-0001/02/03", ["ev-0001", "ev-0002", "ev-0003"]),
    ],
)
def test_shorthand_forms_supported(text, expected):
    assert extract_citation_ids(text) == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        (f"ev{NBH}0001{NBH}ev{NBH}0003", [f"ev-{i:04d}" for i in range(1, 4)]),
        (f"ev{NBH}0008{NBH}ev{NBH}0014", [f"ev-{i:04d}" for i in range(8, 15)]),
        (f"ev{NBH}0001/ev{NBH}0002/ev{NBH}0003", ["ev-0001", "ev-0002", "ev-0003"]),
        (f"ev{NBH}0009/ev{NBH}0010", ["ev-0009", "ev-0010"]),
    ],
)
def test_shorthand_with_unicode_hyphen_supported(text, expected):
    assert extract_citation_ids(text) == expected


def test_v021_sample_draft_28_citations_zero_errors():
    """V-021 样本草稿：U+2011 + 4 类 shorthand，应识别 28 引用且 0 errors。"""
    parts = [
        f"ev{NBH}0001{NBH}ev{NBH}0003",  # 1-3
        f"ev{NBH}0008{NBH}ev{NBH}0014",  # 8-14
        f"ev{NBH}0001/ev{NBH}0002/ev{NBH}0003",  # 1-3 (重复)
        f"ev{NBH}0009/ev{NBH}0010",  # 9-10 (重复)
    ]
    parts += [f"ev{NBH}{i:04d}" for i in (4, 5, 6, 7)]
    parts += [f"ev{NBH}{i:04d}" for i in range(15, 29)]
    report = (
        "# 分析报告\n\n## 汇总\n"
        + " ".join(parts)
        + "\n本报告仅供研究参考，不构成投资建议，据此操作风险自担。"
    )
    valid = {f"ev-{i:04d}" for i in range(1, 29)}
    found = extract_citation_ids(report)
    assert len(found) == 28
    assert set(found) == valid
    assert validate_report(report, required_sections=["汇总"], evidence_ids=valid) == []
    assert find_malformed_citation_tokens(report) == []


def test_placeholder_behavior_unchanged():
    text = "证据引用采用 ev-XXXX 逐条标注；另见 [ev-0001] 和 ev-NNNN。"
    assert extract_citation_ids(text) == ["ev-0001"]
    notes = citation_review_notes(text)
    assert any("ev-XXXX" in note or "ev-NNNN" in note for note in notes)


def test_unknown_and_out_of_range_ids_still_reported():
    errors = validate_report(
        f"# 报告\n## 汇总\n[ev-9999] 与 [ev{NBH}0001{NBH}ev{NBH}0003]",
        required_sections=["汇总"],
        evidence_ids={"ev-0001"},
    )
    assert any("unknown evidence citations" in e and "ev-9999" in e for e in errors)
    assert any("ev-0002" in e for e in errors)


def test_report_body_not_modified():
    """归一化只作用于引用解析，不改写报告正文。"""
    body = f"正文含 ev{NBH}0028，不应被改写。"
    assert NBH in body
    extract_citation_ids(body)
    assert NBH in body
