"""提示词数值单位规则加固回归测试（金额量级/单位词校验）。"""
from __future__ import annotations


from pathlib import Path

import pytest
import yaml

from tradingagents.prompt.renderer import PromptRenderer

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "templates"

ANALYST_SPECS = [
    "analysts/fundamentals_spec.yaml",
    "analysts/news_spec.yaml",
    "analysts/sentiment_spec.yaml",
    "analysts/market_spec.yaml",
    "analysts/research_manager_spec.yaml",
]
REPORT_SPECS = [
    "report/default/report_spec.yaml",
    "report/us/professional/report_spec.yaml",
    "report/us/simple/report_spec.yaml",
]
REVIEW_SPEC = "review/pm_review_spec.yaml"

CTX = dict(
    ticker="ORCL",
    run_id="run-test",
    output_language="English",
    allowed_evidence_types=["market_raw_kline", "news_raw"],
    current_date="2026-12-18",
    analyst_roles="market_analyst, fundamentals_analyst",
    upstream_analyses="(upstream)",
    debate_history="(history)",
    debate_round=2,
    max_key_points=8,
    max_evidence_per_claim=3,
    opponent_argument="(opponent)",
    opponent_arguments="(others)",
    analyst_outputs={},
    evidence_index=[],
    allowed_evidence_ids=["ev-0001"],
    data_feedback=[],
    draft_report="(draft)",
    review_notes="(notes)",
    validation_errors=[],
)


def _collect_system_prompts(obj):
    found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "system" and isinstance(v, str):
                found.append(v)
            else:
                found.extend(_collect_system_prompts(v))
    elif isinstance(obj, list):
        for v in obj:
            found.extend(_collect_system_prompts(v))
    return found


@pytest.mark.parametrize("rel", ANALYST_SPECS)
def test_analyst_specs_render_with_scale_rules(rel):
    renderer = PromptRenderer(TEMPLATES)
    for lang in ("zh-CN", "en-US"):
        loaded = yaml.safe_load(renderer.render(rel, dict(CTX, output_language=lang)))
        systems = _collect_system_prompts(loaded)
        assert systems and all(s.strip() for s in systems)
        text = "\n".join(systems)
        for token in ("1亿", "0.1 billion", "10亿", "6380 亿美元", "638 亿美元"):
            assert token in text, (rel, lang, token)
        assert "do NOT convert it to 1 billion" in text, (rel, lang)
        assert "1亿 ≠ 1 billion" in text, (rel, lang)


@pytest.mark.parametrize("rel", REPORT_SPECS)
def test_report_specs_render_with_scale_reminder(rel):
    renderer = PromptRenderer(TEMPLATES)
    for lang in ("zh-CN", "en-US"):
        loaded = yaml.safe_load(renderer.render(rel, dict(CTX, output_language=lang)))
        systems = _collect_system_prompts(loaded)
        assert systems
        text = "\n".join(systems)
        for token in ("1亿", "0.1 billion", "10亿", "6380 亿美元", "638 亿美元"):
            assert token in text, (rel, lang, token)


def test_pm_review_spec_has_scale_audit_criterion():
    renderer = PromptRenderer(TEMPLATES)
    for lang in ("zh-CN", "en-US"):
        loaded = yaml.safe_load(
            renderer.render(REVIEW_SPEC, dict(CTX, output_language=lang))
        )
        text = "\n".join(_collect_system_prompts(loaded))
        assert "Numeric scale" in text
        assert "impact=analysis" in text
        assert "1亿 = 0.1 billion" in text
