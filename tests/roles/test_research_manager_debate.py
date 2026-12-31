"""Research Manager 多轮多空辩论测试。"""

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
from tradingagents.roles.research_manager import ResearchManager


class FakeLLM:
    """按 system prompt 识别阶段，并记录每次请求。"""

    def __init__(self):
        self.calls = 0
        self.requests: list[list[str]] = []

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        self.calls += 1
        contents = [str(getattr(message, "content", "")) for message in messages]
        self.requests.append(contents)
        system = contents[0]
        if "debate judge" in system.lower():
            return self._response(
                {
                    "research_conclusion": "Bull case is stronger [ev-0001]",
                    "bull_case": "Growth case",
                    "bear_case": "Valuation risk",
                    "key_drivers": ["growth"],
                    "key_risks": ["valuation"],
                    "catalysts": [],
                    "risk_factors": [],
                    "scenario_analysis": [],
                    "bull_bear_table": [],
                    "key_evidence_summary": [
                        {"claim": "growth", "evidence_ids": ["ev-0001"]}
                    ],
                    "narrative": "Bull and bear debated; bull wins on evidence.",
                    "data_suggestions": [],
                }
            )
        side = "bull" if "Bull Researcher" in system else "bear"
        phase = "rebuttal" if "rebuttal" in system.lower() else "opening"
        marker = "BULL-OPENING-" if side == "bull" and phase == "opening" else ""
        argument = (
            f"{side} {phase} call {self.calls} {marker}"
            + "debate-text " * 20
            + "[ev-0001]"
        )
        return self._response(
            {
                "argument": argument,
                "key_points": [
                    {"claim": f"{side} {phase}", "evidence_ids": ["ev-0001"]}
                ],
            }
        )

    @staticmethod
    def _response(payload):
        return SimpleNamespace(
            content=json.dumps(payload, ensure_ascii=False),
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
        },
    )


def _context(tmp_path: Path, llm: FakeLLM, debate: dict | None = None):
    run_dir = _write_run(tmp_path)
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
        )
    }
    role_args = {
        "evidence_access": {
            "mode": "upstream_transitive",
            "max_reads": 5,
            "lineage_depth": 0,
        }
    }
    if debate is not None:
        role_args["debate"] = debate
    return SimpleNamespace(
        run_id=run_dir.name,
        run_dir=run_dir,
        ticker="TSLA",
        lang="zh-CN",
        recipe=_recipe(),
        evidence=EvidenceView([item], run_dir / "raw"),
        prior_outputs=prior,
        role_args=role_args,
        shared_state={
            "prompt_renderer": PromptRenderer(Path("templates")),
            "langchain_llm": llm,
        },
        consumes=ResearchManager.consumes,
    )


def _analyze(tmp_path: Path, debate: dict | None = None):
    llm = FakeLLM()
    result = ResearchManager().analyze(_context(tmp_path, llm, debate))
    transcript = json.loads(
        Path(result.fields["debate_transcript_path"]).read_text(encoding="utf-8")
    )
    return llm, result, transcript


def test_default_two_rounds_with_rebuttals(tmp_path):
    llm, result, transcript = _analyze(tmp_path)

    assert llm.calls == 5
    assert result.fields["debate_rounds"] == 2
    assert [turn["side"] for turn in transcript["turns"]] == [
        "bull",
        "bear",
        "bull",
        "bear",
    ]
    assert [turn["phase"] for turn in transcript["turns"]] == [
        "opening",
        "opening",
        "bull_rebuttal",
        "bear_rebuttal",
    ]
    assert [turn["round"] for turn in transcript["turns"]] == [1, 1, 2, 2]
    assert transcript["max_rounds"] == 2
    assert transcript["history_mode"] == "last_round"


def test_single_round_remains_supported(tmp_path):
    llm, result, transcript = _analyze(tmp_path, {"max_rounds": 1})

    assert llm.calls == 3
    assert result.fields["debate_rounds"] == 1
    assert [turn["round"] for turn in transcript["turns"]] == [1, 1]
    assert [turn["phase"] for turn in transcript["turns"]] == [
        "opening",
        "opening",
    ]


def test_three_rounds_supported(tmp_path):
    llm, result, transcript = _analyze(tmp_path, {"max_rounds": 3})

    assert llm.calls == 7
    assert result.fields["debate_rounds"] == 3
    assert [turn["round"] for turn in transcript["turns"]] == [
        1,
        1,
        2,
        2,
        3,
        3,
    ]


def test_round_limit_is_enforced(tmp_path):
    with pytest.raises(ValueError, match="max_rounds"):
        _analyze(tmp_path, {"max_rounds": 4})


def test_last_round_history_truncates_earlier_rounds(tmp_path):
    llm, _, _ = _analyze(
        tmp_path,
        {"max_rounds": 2, "history_earlier_turn_chars": 100},
    )

    # 第 4 次调用是 bear rebuttal：第 1 轮已不是最近一轮，应被截断。
    bear_rebuttal_system = llm.requests[3][0]
    assert "...[truncated]" in bear_rebuttal_system
    assert "BULL-OPENING-" in bear_rebuttal_system


def test_full_history_mode_keeps_earlier_rounds(tmp_path):
    llm, _, _ = _analyze(
        tmp_path,
        {
            "max_rounds": 2,
            "history_mode": "full",
            "history_earlier_turn_chars": 100,
        },
    )

    bear_rebuttal_system = llm.requests[3][0]
    assert "...[truncated]" not in bear_rebuttal_system


def test_invalid_history_mode_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="history_mode"):
        _analyze(tmp_path, {"history_mode": "recent"})
