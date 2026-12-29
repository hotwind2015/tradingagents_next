"""validation 子命令测试。"""

from __future__ import annotations

import json
from argparse import Namespace
from pathlib import Path

from tradingagents.cli.commands.validation import run_validation_command
from tradingagents.roles.base import RoleOutput


class FakeI18n:
    def t(self, key, **kwargs):
        if kwargs:
            return key + " " + " ".join(str(value) for value in kwargs.values())
        return key


def _prepare_run(tmp_path: Path) -> Path:
    run_dir = tmp_path / "run-1"
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True)
    output = RoleOutput(
        role_id="news_analyst",
        stance="neutral",
        narrative="test",
        fields={
            "data_ref_validation": {
                "status": "rejected",
                "verified": [],
                "partial": [],
                "rejected": [
                    {
                        "ref_id": "dr-005",
                        "failure_kind": "value_scale_mismatch",
                        "reason": "value was not found in the cited evidence",
                        "report": {
                            "metric": "sector_net_outflow",
                            "value": 173.0,
                            "unit": "亿元",
                            "period": "2026-11-13",
                            "basis": "sector",
                        },
                        "quote": "17.30亿元主力资金今日撤离建筑材料板块",
                        "evidence_ids": ["ev-0028"],
                        "closest_matches": [
                            {
                                "value": 17.3,
                                "context": "17.30亿元主力资金今日撤离",
                                "source": "quote",
                                "scale": 0.1,
                            }
                        ],
                        "suggestion": "report 173 亿元 looks like a 10x scale error",
                        "suggestion_adjustment": {
                            "field": "value",
                            "new_value": 17.3,
                            "reason": "report 173 亿元 looks like a 10x scale error",
                            "evidence_ids": ["ev-0028"],
                        },
                    }
                ],
            },
            "rule_validation": {
                "status": "failed",
                "blocking": True,
                "downstream_allowed": False,
                "issues": [
                    {
                        "rule_id": "data_refs",
                        "severity": "error",
                        "blocking": True,
                        "message": "dr-005: value_scale_mismatch",
                    }
                ],
            },
        },
    )
    (outputs / "news_analyst.json").write_text(
        output.model_dump_json(indent=2), encoding="utf-8"
    )
    return run_dir


def test_validation_command_prints_details_and_writes_suggestions(tmp_path, capsys):
    run_dir = _prepare_run(tmp_path)
    suggestion_path = tmp_path / "suggestions.json"
    args = Namespace(
        run_id=run_dir.name,
        runs_dir=str(tmp_path),
        role=None,
        format="text",
        output=None,
        suggest_corrections=str(suggestion_path),
    )

    assert run_validation_command(args, FakeI18n()) == 0
    output = capsys.readouterr().out
    assert "value_scale_mismatch" in output
    assert "17.3" in output
    assert suggestion_path.exists()

    suggestions = json.loads(suggestion_path.read_text(encoding="utf-8"))
    assert suggestions["run_id"] == run_dir.name
    assert len(suggestions["adjustments"]) == 1
    assert suggestions["adjustments"][0]["ref_id"] == "dr-005"
    assert suggestions["adjustments"][0]["new_value"] == 17.3
    assert suggestions["manual_review"] == []


def test_validation_command_includes_report_attempt_fixes(tmp_path, capsys):
    run_dir = _prepare_run(tmp_path)
    attempt_dir = run_dir / "report" / "attempts" / "001"
    attempt_dir.mkdir(parents=True)
    review = {
        "schema_version": "2",
        "review_id": "rr-0001",
        "attempt": 1,
        "verdict": "needs_revision",
        "validation": {
            "status": "failed",
            "before": [],
            "after": ["report rule report_numeric_scale: report amount 173.2亿元 ..."],
            "suppressed": [],
            "manual_review": [
                "manual review: template citation placeholder(s) ev-XXXX "
                "appear in the report"
            ],
            "rules": {
                "status": "failed",
                "issues": [
                    {
                        "rule_id": "report_numeric_scale",
                        "severity": "error",
                        "blocking": True,
                        "message": "report amount 173.2亿元 looks 10x too large",
                        "details": {
                            "old": "173.2亿元",
                            "new": "17.32亿元",
                            "occurrences": 2,
                            "evidence_ids": ["ev-0028"],
                            "context_before": "单日峰值流入",
                            "context_after": "（ev-0028）",
                        },
                    }
                ],
            },
            "fixes": [
                {
                    "id": "fix-report-001",
                    "source_rule": "report_numeric_scale",
                    "scope": {
                        "mode": "context",
                        "context_before": "单日峰值流入",
                        "context_after": "（ev-0028）",
                        "occurrence": "all",
                    },
                    "old": "173.2亿元",
                    "new": "17.32亿元",
                    "expected_occurrences": 2,
                    "evidence_ids": ["ev-0028"],
                    "reason": "report amount 173.2亿元 looks 10x too large",
                    "fixes_issues": [],
                }
            ],
        },
    }
    (attempt_dir / "review.json").write_text(
        json.dumps(review, ensure_ascii=False), encoding="utf-8"
    )
    suggestion_path = tmp_path / "suggestions.json"
    args = Namespace(
        run_id=run_dir.name,
        runs_dir=str(tmp_path),
        role=None,
        format="text",
        output=None,
        attempt=None,
        suggest_corrections=str(suggestion_path),
    )

    assert run_validation_command(args, FakeI18n()) == 0
    output = capsys.readouterr().out
    assert "cli.subcommands.validation.report_title" in output
    assert "cli.subcommands.validation.report_fix" in output
    assert "cli.subcommands.validation.report_manual_review" in output
    assert "ev-XXXX" in output

    suggestions = json.loads(suggestion_path.read_text(encoding="utf-8"))
    assert len(suggestions["report_fixes"]) == 1
    fix = suggestions["report_fixes"][0]
    assert fix["old"] == "173.2亿元"
    assert fix["new"] == "17.32亿元"
    assert fix["scope"]["mode"] == "context"
    assert fix["expected_occurrences"] == 2


def test_validation_command_derives_report_fixes_without_stored_fixes(
    tmp_path, capsys
):
    run_dir = _prepare_run(tmp_path)
    attempt_dir = run_dir / "report" / "attempts" / "001"
    attempt_dir.mkdir(parents=True)
    review = {
        "schema_version": "2",
        "review_id": "rr-0002",
        "attempt": 1,
        "verdict": "needs_revision",
        "validation": {
            "status": "failed",
            "before": [],
            "after": ["report rule report_numeric_scale: ..."],
            "suppressed": [],
            "rules": {
                "status": "failed",
                "issues": [
                    {
                        "rule_id": "report_numeric_scale",
                        "severity": "error",
                        "blocking": True,
                        "message": "report amount 173.2亿元 looks 10x too large",
                        "details": {
                            "old": "173.2亿元",
                            "new": "17.32亿元",
                            "occurrences": 2,
                            "evidence_ids": ["ev-0028"],
                            "context_before": "单日峰值流入",
                            "context_after": "（ev-0028）",
                        },
                    }
                ],
            },
        },
    }
    (attempt_dir / "review.json").write_text(
        json.dumps(review, ensure_ascii=False), encoding="utf-8"
    )
    (attempt_dir / "draft.md").write_text(
        "单日峰值流入173.2亿元（ev-0028）。另一次峰值也是173.2亿元。",
        encoding="utf-8",
    )
    suggestion_path = tmp_path / "suggestions-2.json"
    args = Namespace(
        run_id=run_dir.name,
        runs_dir=str(tmp_path),
        role=None,
        format="text",
        output=None,
        attempt=None,
        suggest_corrections=str(suggestion_path),
    )

    assert run_validation_command(args, FakeI18n()) == 0
    capsys.readouterr()
    suggestions = json.loads(suggestion_path.read_text(encoding="utf-8"))
    fix = suggestions["report_fixes"][0]
    # Only one occurrence matches the stored context, so the fix widens to the
    # whole report and counts the actual matches instead of the stored count.
    assert fix["scope"]["mode"] == "report"
    assert fix["expected_occurrences"] == 2


def test_validation_command_suggests_manual_review_for_heuristic_rule(tmp_path, capsys):
    run_dir = _prepare_run(tmp_path)
    path = run_dir / "outputs" / "research_manager.json"
    output = RoleOutput(
        role_id="research_manager",
        stance="neutral",
        narrative="test",
        fields={
            "research_conclusion": "10月社融当月-5846亿元",
            "rule_validation": {
                "status": "failed",
                "blocking": True,
                "downstream_allowed": False,
                "issues": [
                    {
                        "rule_id": "narrative_amount_scale",
                        "severity": "warning",
                        "blocking": False,
                        "message": (
                            "research_conclusion: -5846亿元 may be 10x too large "
                            "(candidate -584.6亿元); verify against evidence before editing"
                        ),
                        "location": "research_conclusion",
                        "evidence_ids": ["ev-0014"],
                        "details": {
                            "old": "-5846亿元",
                            "new": "-584.6亿元",
                            "occurrences": 1,
                            "context_before": "10月社融当月",
                            "context_after": "",
                            "requires_confirmation": True,
                        },
                    }
                ],
            },
        },
    )
    path.write_text(output.model_dump_json(indent=2), encoding="utf-8")
    suggestion_path = tmp_path / "suggestions-rule.json"
    args = Namespace(
        run_id=run_dir.name,
        runs_dir=str(tmp_path),
        role=None,
        format="text",
        output=None,
        attempt=None,
        suggest_corrections=str(suggestion_path),
    )

    assert run_validation_command(args, FakeI18n()) == 0
    capsys.readouterr()
    suggestions = json.loads(suggestion_path.read_text(encoding="utf-8"))
    assert not [
        item
        for item in suggestions["adjustments"]
        if item.get("rule_id") == "narrative_amount_scale"
    ]
    candidates = [
        item
        for item in suggestions["manual_review"]
        if item.get("rule_id") == "narrative_amount_scale"
    ]
    assert len(candidates) == 1
    item = candidates[0]
    assert item["role"] == "research_manager"
    assert item["field"] == "research_conclusion"
    assert item["old_text"] == "-5846亿元"
    assert item["new_value"] == "-584.6亿元"
    assert item["confirmed"] is False
    assert item["failure_kind"] == "rule_text_candidate"


def test_validation_command_recommends_value_for_threshold_claim(tmp_path, capsys):
    run_dir = _prepare_run(tmp_path)
    path = run_dir / "outputs" / "news_analyst.json"
    output = RoleOutput.model_validate_json(path.read_text(encoding="utf-8"))
    output.fields["data_ref_validation"]["rejected"] = [
        {
            "ref_id": "ref-009",
            "failure_kind": "value_not_found",
            "reason": "value was not found in the cited evidence",
            "report": {
                "metric": "individual_stock_outflow",
                "value": 1000.0,
                "unit": "万元",
                "period": "2026-11-18",
                "basis": "company",
            },
            "quote": "中国中免等18股净流出资金超千万元",
            "evidence_ids": ["ev-0028"],
            "closest_matches": [],
            "suggestion": "the quote only states a threshold",
            "threshold_claim": True,
            "threshold_bound": 1000.0,
        }
    ]
    path.write_text(output.model_dump_json(indent=2), encoding="utf-8")
    suggestion_path = tmp_path / "suggestions-threshold.json"
    args = Namespace(
        run_id=run_dir.name,
        runs_dir=str(tmp_path),
        role=None,
        format="text",
        output=None,
        attempt=None,
        suggest_corrections=str(suggestion_path),
    )

    assert run_validation_command(args, FakeI18n()) == 0
    capsys.readouterr()
    suggestions = json.loads(suggestion_path.read_text(encoding="utf-8"))
    assert suggestions["adjustments"] == []
    item = suggestions["manual_review"][0]
    assert item["recommended_field"] == "value"
    assert item["required_fields"] == ["field", "new_value", "reason"]
    assert item["field"] == "value"
    assert item["new_value"] == 1000.0
    assert "action" not in item


def test_validation_command_prefills_manual_review_fields(tmp_path, capsys):
    run_dir = tmp_path / "run-2"
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True)
    output = RoleOutput(
        role_id="fundamentals_analyst",
        stance="neutral",
        narrative="test",
        fields={
            "data_ref_validation": {
                "status": "rejected",
                "verified": [],
                "partial": [],
                "rejected": [
                    {
                        "ref_id": "DR28",
                        "failure_kind": "derived_unverified",
                        "reason": "value was not found in the cited evidence",
                        "report": {
                            "metric": "ESOP Accumulation 2022",
                            "value": 42650000.0,
                            "unit": "shares",
                            "period": "2022",
                            "basis": "consolidated",
                        },
                        "quote": "剩余股份总数: 4265.53万",
                        "evidence_ids": ["ev-0007"],
                        "closest_matches": [],
                        "suggestion": "check the evidence or provide a source_path",
                    }
                ],
            }
        },
    )
    (outputs / "fundamentals_analyst.json").write_text(
        output.model_dump_json(indent=2), encoding="utf-8"
    )
    suggestion_path = tmp_path / "suggestions.json"
    args = Namespace(
        run_id=run_dir.name,
        runs_dir=str(tmp_path),
        role=None,
        format="text",
        output=None,
        suggest_corrections=str(suggestion_path),
    )

    assert run_validation_command(args, FakeI18n()) == 0
    suggestions = json.loads(suggestion_path.read_text(encoding="utf-8"))
    item = suggestions["manual_review"][0]
    assert item["required_fields"] == ["field", "new_value", "reason"]
    assert item["recommended_field"] == "formula"
    assert item["alternative_fields"] == ["inputs", "source_path"]
    assert item["field"] == ""
    assert item["new_value"] == ""
    assert item["reason"] == ""
    assert item["confirmed"] is False
    assert item["allow_unverified"] is False


def test_validation_command_displays_exempted_refs(tmp_path, capsys):
    run_dir = tmp_path / "run-exempted"
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True)
    output = RoleOutput(
        role_id="sentiment_analyst",
        stance="neutral",
        narrative="test",
        fields={
            "data_ref_validation": {
                "status": "partial",
                "verified": [],
                "partial": [],
                "rejected": [],
                "exempted": [
                    {
                        "ref_id": "r10",
                        "failure_kind": "value_not_found",
                        "reason": "value was not found in the cited evidence",
                        "report": {
                            "metric": "ORCL 上季度自由现金流消耗",
                            "value": 24.4,
                            "unit": "billion USD",
                        },
                        "adjustment_id": "adj-0001",
                        "confirmed": True,
                        "source": "file",
                        "author": "user",
                        "exemption_reason": "原文为 $24. 4 billion，人工确认原值正确",
                    }
                ],
                "downstream_allowed": True,
            }
        },
    )
    (outputs / "sentiment_analyst.json").write_text(
        output.model_dump_json(indent=2), encoding="utf-8"
    )
    args = Namespace(
        run_id=run_dir.name,
        runs_dir=str(tmp_path),
        role=None,
        format="text",
        output=None,
        attempt=None,
        suggest_corrections=None,
    )

    assert run_validation_command(args, FakeI18n()) == 0
    printed = capsys.readouterr().out
    assert "cli.subcommands.validation.exempted_item" in printed

    class RecordingI18n:
        def __init__(self):
            self.calls = []

        def t(self, key, **kwargs):
            self.calls.append((key, kwargs))
            return key

    recorder = RecordingI18n()
    assert run_validation_command(args, recorder) == 0
    capsys.readouterr()
    exempted_call = next(
        kwargs
        for key, kwargs in recorder.calls
        if key == "cli.subcommands.validation.exempted_item"
    )
    assert exempted_call["ref_id"] == "r10"
    assert exempted_call["adjustment_id"] == "adj-0001"
    assert exempted_call["failure_kind"] == "value_not_found"
    data_refs_call = next(
        kwargs
        for key, kwargs in recorder.calls
        if key == "cli.subcommands.validation.data_refs"
    )
    assert data_refs_call["exempted"] == 1
    assert data_refs_call["rejected"] == 0
