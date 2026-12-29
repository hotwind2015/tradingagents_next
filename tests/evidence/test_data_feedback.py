"""data_suggestions 规范化、聚合与分类测试。"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import yaml

from tradingagents.evidence.context.tools import load_evidence_type_definitions
from tradingagents.evidence.data_feedback import (
    aggregate_data_feedback,
    normalize_data_suggestions,
    report_data_feedback,
)
from tradingagents.roles.base import RoleOutput


def _types(tmp_path: Path):
    config = tmp_path / "evidence_types"
    config.mkdir()
    (config / "types.yaml").write_text(
        """
evidence_types:
  fundamentals_raw_income:
    description: Income statement
    aliases:
      - evidence_type: financials_raw
        provider_id: prov
        method: income
  market_raw_indicators:
    description: Technical indicators
    aliases:
      - evidence_type: market_indicators
""",
        encoding="utf-8",
    )
    return load_evidence_type_definitions(config)


def _item(evidence_type: str, provider: str, method: str):
    return SimpleNamespace(
        evidence_type=evidence_type,
        provider=provider,
        method=method,
    )


def test_normalize_data_suggestions_accepts_strings_and_objects():
    normalized = normalize_data_suggestions(
        [
            "Need weekly price history",
            {
                "category": "income_statement",
                "suggested_evidence_type": "financials_raw",
                "fields": ["Total Revenue"],
                "coverage": "quarterly",
                "suggestion": "Read quarterly income statement",
                "reason": "TTM hides inflection points",
                "priority": "high",
            },
        ],
        "fundamentals_analyst",
    )

    assert normalized[0]["suggestion"] == "Need weekly price history"
    assert normalized[0]["priority"] == "medium"
    assert normalized[1]["suggested_evidence_type"] == "financials_raw"
    assert normalized[1]["fields"] == ["Total Revenue"]
    assert normalized[1]["source_roles"] == ["fundamentals_analyst"]


def test_aggregate_classifies_unread_existing_insufficient_and_missing(tmp_path):
    definitions = _types(tmp_path)
    outputs = {
        "fundamentals_analyst": RoleOutput(
            role_id="fundamentals_analyst",
            fields={
                "data_suggestions": [
                    {
                        "category": "income_statement",
                        "suggestion": "Read the quarterly income statement",
                        "reason": "Need quarterly detail",
                        "priority": "high",
                    }
                ],
                "evidence_coverage": {
                    "missing_by_type": {
                        "fundamentals_raw_income": ["ev-0001"]
                    }
                },
            },
        ),
        "market_analyst": RoleOutput(
            role_id="market_analyst",
            fields={
                "data_suggestions": [
                    {
                        "category": "technical_indicators",
                        "suggestion": "Add OBV and CMF volume oscillators",
                        "reason": "Validate accumulation",
                        "priority": "medium",
                    },
                    {
                        "category": "peer_comparison",
                        "suggestion": "Peer comparison multiples",
                        "reason": "Relative valuation",
                        "priority": "high",
                    },
                ],
            },
        ),
        "risk_manager": RoleOutput(
            role_id="risk_manager",
            fields={
                "data_suggestions": [
                    {
                        "category": "peer_comparison",
                        "suggestion": "Peer comparison multiples",
                        "reason": "Relative valuation",
                        "priority": "high",
                    }
                ],
            },
        ),
    }
    evidence_items = [
        _item("financials_raw", "prov", "income"),
        _item("market_indicators", "calc", "stockstats"),
    ]

    feedback = aggregate_data_feedback(
        outputs,
        evidence_items,
        "run-1",
        type_definitions=definitions,
    )
    by_suggestion = {item["suggestion"]: item for item in feedback["items"]}

    income = by_suggestion["Read the quarterly income statement"]
    assert income["status"] == "unread_existing"
    assert income["resolved_evidence_type"] == "fundamentals_raw_income"

    obv = by_suggestion["Add OBV and CMF volume oscillators"]
    assert obv["status"] == "insufficient_fields"
    assert obv["resolved_evidence_type"] == "market_raw_indicators"

    peers = by_suggestion["Peer comparison multiples"]
    assert peers["status"] == "missing_capability"
    assert peers["source_roles"] == ["market_analyst", "risk_manager"]


def test_report_data_feedback_filters_unread_and_low_priority(tmp_path):
    definitions = _types(tmp_path)
    outputs = {
        "fundamentals_analyst": RoleOutput(
            role_id="fundamentals_analyst",
            fields={
                "data_suggestions": [
                    {
                        "category": "income_statement",
                        "suggestion": "Read the quarterly income statement",
                        "reason": "Need detail",
                        "priority": "high",
                    },
                    {
                        "category": "peer_comparison",
                        "suggestion": "Peer comparison multiples",
                        "reason": "Relative valuation",
                        "priority": "high",
                    },
                    {
                        "category": "peer_comparison",
                        "suggestion": "Low priority extra",
                        "reason": "Nice to have",
                        "priority": "low",
                    },
                ],
                "evidence_coverage": {
                    "missing_by_type": {
                        "fundamentals_raw_income": ["ev-0001"]
                    }
                },
            },
        )
    }
    feedback = aggregate_data_feedback(
        outputs,
        [_item("financials_raw", "prov", "income")],
        "run-1",
        type_definitions=definitions,
    )

    reportable = report_data_feedback(feedback)

    suggestions = [item["suggestion"] for item in reportable["items"]]
    assert "Read the quarterly income statement" not in suggestions
    assert "Peer comparison multiples" in suggestions
    assert "Low priority extra" not in suggestions


def test_chinese_category_and_evidence_reference_are_not_missing_capability(tmp_path):
    definitions = _types(tmp_path)
    outputs = {
        "news_analyst": RoleOutput(
            role_id="news_analyst",
            fields={
                "data_suggestions": [
                    {
                        "category": "宏观指标数值缺失",
                        "suggestion": "补充读取 ev-0009 的 PPI 数值",
                        "reason": "读取被截断",
                        "priority": "high",
                    },
                    {
                        "category": "全球宏观新闻覆盖不足",
                        "suggestion": "扩大全球宏观新闻的时间窗口",
                        "reason": "窗口太短",
                        "priority": "medium",
                    },
                ]
            },
        )
    }
    evidence_items = [
        SimpleNamespace(
            evidence_type="macro_raw",
            provider="akshare_macro",
            method="akshare_macro_china_ppi",
            evidence_id="ev-0009",
        ),
        SimpleNamespace(
            evidence_type="global_news_raw",
            provider="akshare_news",
            method="akshare_global_news",
            evidence_id="ev-0005",
        ),
    ]
    definitions = load_evidence_type_definitions(
        Path(__file__).resolve().parents[2] / "config" / "evidence_types"
    )
    feedback = aggregate_data_feedback(
        outputs, evidence_items, "run-1", type_definitions=definitions
    )
    by_suggestion = {item["suggestion"]: item for item in feedback["items"]}
    ppi = by_suggestion["补充读取 ev-0009 的 PPI 数值"]
    assert ppi["resolved_evidence_type"] == "macro_raw"
    assert ppi["status"] == "insufficient_fields"
    global_news = by_suggestion["扩大全球宏观新闻的时间窗口"]
    assert global_news["resolved_evidence_type"] == "news_raw_global"
    assert global_news["status"] == "insufficient_fields"
