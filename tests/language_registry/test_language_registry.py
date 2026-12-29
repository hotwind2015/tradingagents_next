"""followup5: 全局语言注册表、V-011 提示词语言、V-012 报告草稿漂移回归测试。"""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tradingagents.config.languages import (
    language_drift_class,
    language_prompt_word,
    normalize_language,
    resolve_language,
)
from tradingagents.report.langgraph_generator import LangGraphReportGenerator
from tradingagents.report.llm_generator import ReportSpec
from tradingagents.report.output import save_report_files
from tradingagents.roles.langchain_base import LangChainAnalystMixin
from tradingagents.run.language_check import (
    expected_language,
    warn_if_language_drift,
)
from tradingagents.utils import get_i18n, set_i18n

ROOT = Path(__file__).resolve().parents[2]


class FakeI18n:
    def t(self, key, **kwargs):
        return f"{key}:{kwargs}"


@pytest.mark.parametrize(
    "value,expected",
    [
        ("en_US", "en-US"),
        ("en-us", "en-US"),
        ("EN_us", "en-US"),
        ("en", "en-US"),
        ("zh_CN", "zh-CN"),
        ("zh-cn", "zh-CN"),
        ("ZH_CN", "zh-CN"),
        ("zh", "zh-CN"),
        ("cn", "zh-CN"),
        ("简体中文", "zh-CN"),
        ("English", "en-US"),
    ],
)
def test_normalize_language_aliases(value, expected):
    assert normalize_language(value) == expected
    assert resolve_language(value).canonical == expected


@pytest.mark.parametrize("value", ["fr-FR", "de-DE", "", "   ", "japanese"])
def test_unknown_language_raises(value):
    with pytest.raises(ValueError):
        normalize_language(value)


def test_language_spec_fields():
    zh = resolve_language("zh_CN")
    en = resolve_language("en-US")
    assert zh.i18n_key == "languages.zh_cn"
    assert zh.prompt_word == "简体中文"
    assert zh.drift_class == "zh"
    assert en.i18n_key == "languages.en_us"
    assert en.prompt_word == "English"
    assert en.drift_class == "en"
    assert language_prompt_word("zh_CN") == "简体中文"
    assert language_drift_class("en_US") == "en"


def test_set_i18n_normalizes_alias():
    previous = get_i18n().lang
    try:
        set_i18n("en_US")
        assert get_i18n().lang == "en-US"
        assert get_i18n().t("languages.en_us") == "English"
        set_i18n("zh_CN")
        assert get_i18n().lang == "zh-CN"
    finally:
        set_i18n(previous)


def test_cli_requested_language_normalizes():
    from tradingagents.cli.main import _requested_language

    assert _requested_language(["--lang", "en_US", "run"]) == "en-US"
    assert _requested_language(["--lang=zh_CN", "run"]) == "zh-CN"
    with pytest.raises(ValueError):
        _requested_language(["--lang", "fr-FR", "run"])


def test_cli_unknown_lang_exits_two():
    result = subprocess.run(
        [sys.executable, "-m", "tradingagents.cli.main", "--lang", "fr-FR", "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert result.returncode == 2
    assert "error:" in (result.stderr or "")


class _DummyAnalyst(LangChainAnalystMixin):
    role_id = "market_analyst"
    consumes = []


def test_langchain_base_prepare_context_uses_registry():
    ctx = SimpleNamespace(
        lang="en_US", ticker="AAPL", run_id="r", consumes=[], evidence=None
    )
    assert _DummyAnalyst().prepare_context(ctx)["output_language"] == "English"
    ctx.lang = "zh_CN"
    assert _DummyAnalyst().prepare_context(ctx)["output_language"] == "简体中文"


def _prompt_context_for(lang: str) -> dict:
    spec = ReportSpec(
        name="default",
        description="",
        sections=[],
        required_sections=["1"],
    )
    ctx = SimpleNamespace(prior_outputs={}, shared_state={"data_feedback": {}})
    return LangGraphReportGenerator._prompt_context(
        "AAPL", spec, None, ctx, lang
    )


def test_report_generator_prompt_context_uses_registry():
    assert _prompt_context_for("en_US")["output_language"] == "English"
    assert _prompt_context_for("en-US")["output_language"] == "English"
    assert _prompt_context_for("zh_CN")["output_language"] == "简体中文"
    assert _prompt_context_for("zh-CN")["output_language"] == "简体中文"


def test_report_filename_uses_canonical_lang(tmp_path):
    files = save_report_files(
        run_dir=tmp_path,
        report_md="# Report\n\nBody.",
        lang="en_US",
        ticker="AAPL",
        preset="default",
    )
    assert files
    assert all("_en-US_" in Path(path).name for path in files)


def test_expected_language_variants():
    assert expected_language("zh-CN") == "zh"
    assert expected_language("zh-TW") == "zh"
    assert expected_language("zh_CN") == "zh"
    assert expected_language("中文") == "zh"
    assert expected_language("简体中文") == "zh"
    assert expected_language("en-US") == "en"
    assert expected_language("en_US") == "en"
    assert expected_language("English") == "en"
    assert expected_language(None) == "en"


def test_report_draft_drift_warning(caplog):
    draft = "本报告总结了该公司的经营状况与估值风险，整体保持中性。" * 4
    output = SimpleNamespace(
        role_id="report_generator",
        narrative="报告草稿已生成，等待 PM 审核。",
        fields={"draft_report": draft},
    )
    with caplog.at_level(logging.WARNING):
        drifted = warn_if_language_drift(
            output,
            "en-US",
            logger=logging.getLogger("test.language"),
            i18n=FakeI18n(),
        )
    assert drifted is True
    assert "run.report_draft_language_drift" in caplog.text
    assert "draft_report" in caplog.text


def test_report_draft_no_warning_when_matching():
    draft = "This report summarises operating performance and valuation risk. " * 4
    output = SimpleNamespace(
        role_id="report_generator",
        narrative="报告草稿已生成，等待 PM 审核。",
        fields={"draft_report": draft},
    )
    assert (
        warn_if_language_drift(
            output,
            "en_US",
            logger=logging.getLogger("test.language"),
            i18n=FakeI18n(),
        )
        is False
    )


def test_other_role_still_checks_narrative(caplog):
    output = SimpleNamespace(
        role_id="risk_manager",
        narrative="The risk debate concludes that valuation risk dominates. " * 4,
        fields={},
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
