"""Risk Manager 三方风险辩论的最小闭环测试。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from tradingagents.evidence.view import EvidenceView
from tradingagents.models.evidence import EvidenceItem, EvidenceManifest
from tradingagents.prompt.renderer import PromptRenderer
from tradingagents.roles.base import RoleOutput
from tradingagents.roles.risk_manager import RiskManager


class FakeLLM:
    def __init__(self):
        self.calls = 0
        self.role_ids: list[str] = []

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        self.calls += 1
        if self.calls == 4:
            content = json.dumps(
                {
                    "risk_assessment": "风险可控但估值压缩是主要变量 [ev-0001]",
                    "aggressive_view": "上行来自订单与毛利修复",
                    "conservative_view": "下行来自估值与需求波动",
                    "neutral_view": "多空均有证据，关键看订单兑现",
                    "risk_factors": ["估值", "需求波动"],
                    "mitigation_strategies": ["跟踪订单与毛利率"],
                    "correlation_analysis": {"note": "缺少组合数据，无法计算"},
                    "stress_test_results": [],
                    "aggressive_conservative_table": [],
                    "scenario_analysis": [],
                    "key_evidence_summary": [
                        {"claim": "订单改善", "evidence_ids": ["ev-0001", "dr-2"]}
                    ],
                    "narrative": "三方就估值与订单展开辩论，最终认为订单兑现是关键。",
                    "data_suggestions": [],
                },
                ensure_ascii=False,
            )
        elif self.calls == 3:
            content = json.dumps(
                {
                    "argument": "中立观点：订单是关键变量 [ev-0001]",
                    "key_points": [
                        {"claim": "订单关键", "evidence_ids": ["ev-0001"]}
                    ],
                },
                ensure_ascii=False,
            )
        elif self.calls == 2:
            content = json.dumps(
                {
                    "argument": "保守观点：估值压缩风险 [ev-0001]",
                    "key_points": [
                        {"claim": "估值压缩", "evidence_ids": ["ev-0001"]}
                    ],
                },
                ensure_ascii=False,
            )
        else:
            content = json.dumps(
                {
                    "argument": "激进观点：订单与毛利修复 [ev-0001]",
                    "key_points": [
                        {"claim": "毛利修复", "evidence_ids": ["ev-0001", "DR1"]}
                    ],
                },
                ensure_ascii=False,
            )
        return SimpleNamespace(
            content=content,
            tool_calls=[],
            response_metadata={"finish_reason": "stop"},
        )


def _write_run(tmp_path: Path) -> Path:
    run_dir = tmp_path / "run-1"
    raw_dir = run_dir / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / "ev-0001.json").write_text(
        json.dumps({"evidence_id": "ev-0001", "raw_payload": {"value": 1}}),
        encoding="utf-8",
    )
    item = EvidenceItem(
        evidence_id="ev-0001",
        evidence_type="market_raw_kline",
        provider="test",
        method="fetch",
        summary="test evidence",
        raw_ref="raw/ev-0001.json",
        fetched_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
    )
    manifest = EvidenceManifest(
        run_id=run_dir.name,
        recipe_id="test",
        recipe_version="1",
        items=[item],
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(),
        encoding="utf-8",
    )
    return run_dir


def _recipe():
    return SimpleNamespace(
        team=SimpleNamespace(
            analysts=[
                "market_analyst",
                "sentiment_analyst",
                "news_analyst",
                "fundamentals_analyst",
                "research_manager",
                "trader",
                "risk_manager",
            ],
        ),
        roles={
            "market_analyst": SimpleNamespace(
                consumes=["market_raw_kline"],
                produces=["market_outlook"],
            ),
            "sentiment_analyst": SimpleNamespace(
                consumes=["news_raw"],
                produces=["sentiment_report"],
            ),
            "news_analyst": SimpleNamespace(
                consumes=["news_raw"],
                produces=["news_impact"],
            ),
            "fundamentals_analyst": SimpleNamespace(
                consumes=["fundamentals_raw"],
                produces=["fundamental_score"],
            ),
            "research_manager": SimpleNamespace(
                consumes=[
                    "market_outlook",
                    "sentiment_report",
                    "news_impact",
                    "fundamental_score",
                ],
                produces=["research_conclusion"],
            ),
            "trader": SimpleNamespace(
                consumes=["research_conclusion", "market_outlook"],
                produces=["price_structure_analysis"],
            ),
            "risk_manager": SimpleNamespace(
                consumes=list(RiskManager.consumes),
                produces=["risk_assessment"],
            ),
        },
    )


def _ctx(run_dir: Path, llm, role_args=None):
    item = EvidenceItem(
        evidence_id="ev-0001",
        evidence_type="market_raw_kline",
        provider="test",
        method="fetch",
        summary="test evidence",
        raw_ref="raw/ev-0001.json",
        fetched_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
    )
    prior = {
        "market_analyst": RoleOutput(
            role_id="market_analyst",
            narrative="market view",
            cited_evidence=["ev-0001"],
        ),
        "research_manager": RoleOutput(
            role_id="research_manager",
            narrative="research view",
            cited_evidence=["ev-0001"],
        ),
        "trader": RoleOutput(
            role_id="trader",
            narrative="price structure",
            cited_evidence=["ev-0001"],
        ),
    }
    return SimpleNamespace(
        run_id=run_dir.name,
        run_dir=run_dir,
        ticker="TSLA",
        lang="zh-CN",
        recipe=_recipe(),
        evidence=EvidenceView([item], run_dir / "raw"),
        prior_outputs=prior,
        role_args=role_args
        or {
            "evidence_access": {
                "mode": "upstream_transitive",
                "max_reads": 5,
                "lineage_depth": 0,
            }
        },
        shared_state={
            "prompt_renderer": PromptRenderer(Path("templates")),
            "langchain_llm": llm,
        },
        consumes=RiskManager.consumes,
    )


def test_risk_manager_runs_three_sides_and_judge(tmp_path):
    run_dir = _write_run(tmp_path)
    llm = FakeLLM()

    result = RiskManager().analyze(_ctx(run_dir, llm))

    assert llm.calls == 4
    assert result.fields["risk_assessment"].startswith("风险可控")
    assert result.fields["debate_rounds"] == 1
    assert result.cited_evidence == ["ev-0001"]

    transcript_path = Path(result.fields["debate_transcript_path"])
    assert transcript_path.name == "risk_debate.json"
    transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
    assert [turn["side"] for turn in transcript["turns"]] == [
        "aggressive",
        "conservative",
        "neutral",
    ]
    assert transcript["judge_cited_evidence"] == ["ev-0001"]
    assert transcript["turns"][0]["key_points"][0]["evidence_ids"] == ["ev-0001"]
    assert result.fields["key_evidence_summary"][0]["evidence_ids"] == ["ev-0001"]


def test_risk_manager_rejects_multi_round_config(tmp_path):
    run_dir = _write_run(tmp_path)
    llm = FakeLLM()
    ctx = _ctx(
        run_dir,
        llm,
        role_args={
            "evidence_access": {
                "mode": "upstream_transitive",
                "max_reads": 5,
                "lineage_depth": 0,
            },
            "debate": {"max_rounds": 2},
        },
    )

    with pytest.raises(ValueError, match="max_rounds"):
        RiskManager().analyze(ctx)
    assert llm.calls == 0


def test_risk_manager_rejects_invalid_model_tier(tmp_path):
    run_dir = _write_run(tmp_path)
    ctx = _ctx(
        run_dir,
        FakeLLM(),
        role_args={
            "evidence_access": {
                "mode": "upstream_transitive",
                "max_reads": 5,
                "lineage_depth": 0,
            },
            "debate": {"judge_model_tier": "medium"},
        },
    )

    with pytest.raises(ValueError, match="judge_model_tier"):
        RiskManager().analyze(ctx)
