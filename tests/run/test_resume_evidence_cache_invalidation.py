"""发版前必修修复回归测试：V-026 / V-018
（resume 补齐新证据类型时，按依赖图级联失效 consumes 相关角色及下游缓存）。

直接测试编排器注入的缓存失效 helper，避免跑真实 LLM run。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from tradingagents.models.recipe import RoleSpec
from tradingagents.run.orchestrator import _invalidate_roles_for_new_evidence


def _spec(role_id: str, consumes: list[str], produces: list[str]) -> RoleSpec:
    return RoleSpec(
        role_id=role_id,
        display_name_key=f"test.{role_id}",
        consumes=consumes,
        produces=produces,
        template=f"{role_id}.j2",
    )


def _recipe() -> SimpleNamespace:
    roles = [
        _spec("market_analyst", ["market_raw_kline"], ["market_outlook"]),
        _spec("news_analyst", ["news_raw"], ["news_impact"]),
        _spec("fundamentals_analyst", ["fundamentals_raw"], ["fundamental_score"]),
        _spec(
            "sentiment_analyst",
            ["news_raw", "sentiment_social_stocktwits", "sentiment_social_reddit"],
            ["sentiment_report"],
        ),
        _spec(
            "research_manager",
            ["market_outlook", "sentiment_report", "news_impact", "fundamental_score"],
            ["research_conclusion"],
        ),
        _spec("trader", ["research_conclusion"], ["trade_decision"]),
        _spec("risk_manager", ["research_conclusion", "trade_decision"], ["risk_assessment"]),
        _spec("report_generator", [], ["report_files"]),
        _spec("project_manager", [], ["final_report"]),
    ]
    return SimpleNamespace(roles={role.role_id: role for role in roles})


def _prepare_run(tmp_path: Path) -> Path:
    run_dir = tmp_path / "run-resume"
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True)
    plan = {
        "dependencies": {
            "market_analyst": [],
            "news_analyst": [],
            "fundamentals_analyst": [],
            "sentiment_analyst": [],
            "research_manager": [
                "market_analyst", "news_analyst", "fundamentals_analyst",
                "sentiment_analyst",
            ],
            "trader": ["research_manager"],
            "risk_manager": ["research_manager", "trader"],
            "report_generator": ["research_manager", "trader", "risk_manager"],
            "project_manager": ["report_generator"],
        }
    }
    (outputs / "orchestration_plan.json").write_text(
        json.dumps(plan), encoding="utf-8"
    )
    for role_id in _recipe().roles:
        (outputs / f"{role_id}.json").write_text("{}", encoding="utf-8")
    return run_dir


def test_new_evidence_type_invalidates_consumer_and_downstream(tmp_path):
    """V-026：新增 stocktwits 类型 → 情绪分析师及下游缓存全部失效。"""
    run_dir = _prepare_run(tmp_path)
    removed = _invalidate_roles_for_new_evidence(
        run_dir, _recipe(), {"sentiment_social_stocktwits"}
    )
    assert "sentiment_analyst" in removed
    assert {
        "research_manager", "trader", "risk_manager", "report_generator",
        "project_manager",
    } <= set(removed)

    outputs = run_dir / "outputs"
    assert not (outputs / "sentiment_analyst.json").exists()
    assert not (outputs / "research_manager.json").exists()
    assert not (outputs / "report_generator.json").exists()
    assert not (outputs / "project_manager.json").exists()


def test_unrelated_analyst_caches_preserved(tmp_path):
    """无差别清空禁止：未消费新证据类型的上游角色缓存必须保留。"""
    run_dir = _prepare_run(tmp_path)
    _invalidate_roles_for_new_evidence(
        run_dir, _recipe(), {"sentiment_social_stocktwits"}
    )
    outputs = run_dir / "outputs"
    for role_id in ("market_analyst", "news_analyst", "fundamentals_analyst"):
        assert (outputs / f"{role_id}.json").exists(), role_id


def test_no_new_evidence_types_keeps_all_caches(tmp_path):
    """无新证据类型时不得删除任何缓存（向后兼容）。"""
    run_dir = _prepare_run(tmp_path)
    removed = _invalidate_roles_for_new_evidence(run_dir, _recipe(), set())
    assert removed == []
    outputs = run_dir / "outputs"
    for role_id in _recipe().roles:
        assert (outputs / f"{role_id}.json").exists(), role_id


def test_reddit_evidence_type_v018(tmp_path):
    """V-018：新增 reddit 类型同样触发情绪分析师及下游失效。"""
    run_dir = _prepare_run(tmp_path)
    removed = _invalidate_roles_for_new_evidence(
        run_dir, _recipe(), {"sentiment_social_reddit"}
    )
    assert "sentiment_analyst" in removed
    assert "report_generator" in removed
    assert not (run_dir / "outputs" / "sentiment_analyst.json").exists()


def test_legacy_run_without_plan_still_invalidates_reporter(tmp_path):
    """兼容旧 run：无 orchestration_plan 时仍失效 report_generator / PM。"""
    run_dir = tmp_path / "legacy-run"
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True)
    for role_id in ("sentiment_analyst", "report_generator", "project_manager"):
        (outputs / f"{role_id}.json").write_text("{}", encoding="utf-8")
    removed = _invalidate_roles_for_new_evidence(
        run_dir, _recipe(), {"sentiment_social_stocktwits"}
    )
    assert "sentiment_analyst" in removed
    assert "report_generator" in removed
    assert "project_manager" in removed
