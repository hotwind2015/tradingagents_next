"""langchain_base 用户可见日志框架 i18n 回归测试。"""
from __future__ import annotations


import pytest

from tradingagents.utils import get_i18n, set_i18n


CASES = [
    (
        "output_format_repair",
        dict(role_id="MARKET_ANALYST", error="expected object"),
        "[OUTPUT]",
        "expected object",
    ),
    ("output_repair_validated", dict(role_id="MARKET_ANALYST"), "[OUTPUT]", None),
    (
        "context_window_pruned",
        dict(role_id="market_analyst", request=3, before=30000, after=15000, attempt=1, total=3),
        "30000",
        "15000",
    ),
    (
        "context_window_pruned_no_tools",
        dict(role_id="market_analyst", before=30000, after=15000, attempt=2, total=3),
        "30000",
        "15000",
    ),
    (
        "llm_request_failed",
        dict(role_id="MARKET_ANALYST", request=3, elapsed=12.345),
        "[LLM]",
        "12.3s",
    ),
    (
        "llm_request_failed_no_tools",
        dict(role_id="MARKET_ANALYST", elapsed=4.5),
        "[LLM]",
        "4.5s",
    ),
    (
        "output_repair_still_invalid",
        dict(role_id="MARKET_ANALYST"),
        "[OUTPUT]",
        None,
    ),
    (
        "tool_execution_failed",
        dict(role_id="MARKET_ANALYST", tool="get_evidence_fields", elapsed=2.345),
        "[TOOL]",
        "get_evidence_fields",
    ),
    (
        "output_repair_request_failed",
        dict(role_id="MARKET_ANALYST", elapsed=9.876),
        "[LLM]",
        "9.9s",
    ),
]


@pytest.mark.parametrize("key,kwargs,token_a,token_b", CASES)
def test_langchain_base_log_keys_render_in_both_locales(key, kwargs, token_a, token_b):
    original = get_i18n().lang
    try:
        for lang in ("zh-CN", "en-US"):
            set_i18n(lang)
            rendered = get_i18n().t(f"roles.langchain_base.{key}", **kwargs)
            assert rendered
            assert rendered != f"roles.langchain_base.{key}", "raw key leaked"
            assert token_a in rendered
            if token_b:
                assert token_b in rendered
            assert "{" not in rendered, "unresolved placeholder"
    finally:
        set_i18n(original)


def test_output_format_repair_en_us_matches_legacy_wording():
    """en-US 必须与旧硬编码英文逐字一致（仅换文案来源）。"""
    original = get_i18n().lang
    try:
        set_i18n("en-US")
        rendered = get_i18n().t(
            "roles.langchain_base.output_format_repair",
            role_id="MARKET_ANALYST",
            error="bad json",
        )
        assert rendered == (
            "MARKET_ANALYST[OUTPUT] final response failed validation; "
            "attempting one bounded format repair: bad json"
        )
    finally:
        set_i18n(original)


def test_output_format_repair_zh_cn_has_output_token():
    original = get_i18n().lang
    try:
        set_i18n("zh-CN")
        rendered = get_i18n().t(
            "roles.langchain_base.output_format_repair",
            role_id="MARKET_ANALYST",
            error="bad json",
        )
        assert rendered.startswith("MARKET_ANALYST[OUTPUT]")
        assert "格式修复" in rendered
        assert "bad json" in rendered
    finally:
        set_i18n(original)


@pytest.mark.parametrize(
    "key,kwargs,legacy_en",
    [
        (
            "output_repair_still_invalid",
            dict(role_id="MARKET_ANALYST"),
            "MARKET_ANALYST[OUTPUT] response remained invalid after the bounded format repair",
        ),
        (
            "tool_execution_failed",
            dict(role_id="MARKET_ANALYST", tool="get_evidence_fields", elapsed=2.0),
            "MARKET_ANALYST[TOOL] failed get_evidence_fields after 2.0s",
        ),
        (
            "output_repair_request_failed",
            dict(role_id="MARKET_ANALYST", elapsed=3.0),
            "MARKET_ANALYST[LLM] output repair request failed after 3.0s",
        ),
    ],
)
def test_part_a_en_us_matches_legacy_wording(key, kwargs, legacy_en):
    """followup4 Part A: en-US 文案与旧硬编码英文逐字一致。"""
    original = get_i18n().lang
    try:
        set_i18n("en-US")
        rendered = get_i18n().t(f"roles.langchain_base.{key}", **kwargs)
        assert rendered == legacy_en
    finally:
        set_i18n(original)
