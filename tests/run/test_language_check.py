"""输出语言漂移诊断测试。"""

from __future__ import annotations

import logging
from types import SimpleNamespace

from tradingagents.run.language_check import (
    detect_language,
    expected_language,
    warn_if_language_drift,
)


class FakeI18n:
    def t(self, key, **kwargs):
        return f"{key}:{kwargs}"


def test_detect_language_identifies_zh_and_en():
    assert detect_language("这是一段足够长的中文分析内容，用于判断输出语言是否与目标一致。" * 3) == "zh"
    assert detect_language("This is a sufficiently long English analysis narrative used to detect output language drift. " * 2) == "en"
    assert detect_language("short") is None


def test_detect_language_marks_mixed_content():
    text = "营收 revenue 增长 growth 明显 improve " * 6
    assert detect_language(text) == "mixed"


def test_expected_language_recognises_chinese_variants():
    assert expected_language("zh-CN") == "zh"
    assert expected_language("zh-TW") == "zh"
    assert expected_language("中文") == "zh"
    assert expected_language("简体中文") == "zh"
    assert expected_language("en-US") == "en"
    assert expected_language("English") == "en"
    assert expected_language(None) == "en"


def test_warn_if_language_drift_logs_for_zh_target(caplog):
    output = SimpleNamespace(
        role_id="risk_manager",
        narrative="The risk debate concludes that valuation risk dominates. " * 4,
    )
    with caplog.at_level(logging.WARNING):
        drifted = warn_if_language_drift(
            output,
            "zh-CN",
            logger=logging.getLogger("test.language"),
            i18n=FakeI18n(),
        )

    assert drifted is True
    assert "run.output_language_drift" in caplog.text


def test_warn_if_language_drift_ignores_matching_language():
    output = SimpleNamespace(
        role_id="news_analyst",
        narrative="新闻面显示公司订单改善，但估值仍然偏高，需要持续跟踪。" * 3,
    )

    assert (
        warn_if_language_drift(
            output,
            "zh-CN",
            logger=logging.getLogger("test.language"),
            i18n=FakeI18n(),
        )
        is False
    )
