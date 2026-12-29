"""人工 data_refs 修正与下游缓存失效测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tradingagents.models.evidence import EvidenceItem, EvidenceManifest
from tradingagents.roles.base import RoleOutput
from tradingagents.run.adjustments import (
    apply_adjustment_file,
    apply_data_ref_adjustment,
    apply_text_adjustment,
)
from tradingagents.run.role_runner import _blocked_upstream_roles
from tradingagents.utils import get_i18n, set_i18n


def _prepare_run(tmp_path: Path) -> Path:
    run_dir = tmp_path / "run-1"
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True)
    raw = run_dir / "raw"
    raw.mkdir()
    (raw / "ev-0001.json").write_text(
        json.dumps(
            {
                "raw_payload": {
                    "归母净利润": 644782963.88,
                    "净利润": 759578483.47,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest = EvidenceManifest(
        run_id="run-1",
        recipe_id="test",
        recipe_version="1",
        items=[
            EvidenceItem(
                evidence_id="ev-0001",
                evidence_type="fundamentals_raw",
                provider="test",
                method="test",
                summary="financial sample",
                raw_ref="raw/ev-0001.json",
                fetched_at="2026-12-08T00:00:00Z",
            )
        ],
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )

    output = RoleOutput(
        role_id="fundamentals_analyst",
        stance="neutral",
        narrative="test",
        cited_evidence=["ev-0001"],
        fields={
            "data_refs": [
                {
                    "ref_id": "fund-001",
                    "metric": "归属于母公司股东的净利润",
                    "value": 7.60,
                    "unit": "亿元",
                    "period": "2026Q3",
                    "basis": "attributable",
                    "evidence_ids": ["ev-0001"],
                    "quote": "归母净利润 644,782,963.88",
                }
            ]
        },
    )
    (outputs / "fundamentals_analyst.json").write_text(
        output.model_dump_json(indent=2), encoding="utf-8"
    )
    for role_id in ("research_manager", "report_generator", "project_manager"):
        (outputs / f"{role_id}.json").write_text("{}", encoding="utf-8")

    (outputs / "orchestration_plan.json").write_text(
        json.dumps(
            {
                "dependencies": {
                    "fundamentals_analyst": [],
                    "research_manager": ["fundamentals_analyst"],
                    "trader": ["research_manager"],
                    "risk_manager": ["research_manager", "trader"],
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return run_dir


def test_apply_adjustment_updates_ref_and_invalidates_downstream(tmp_path):
    run_dir = _prepare_run(tmp_path)

    result = apply_data_ref_adjustment(
        run_dir,
        "fundamentals_analyst",
        "fund-001",
        "value",
        "6.45",
        "归母净利润应为 6.45 亿",
        evidence_ids=["ev-0001"],
    )

    assert result["adjustment"]["old"] == pytest.approx(7.60)
    assert result["adjustment"]["new"] == pytest.approx(6.45)
    assert result["adjustment"]["status"] == "applied"
    assert set(result["removed_outputs"]) == {
        "research_manager",
        "report_generator",
        "project_manager",
    }

    saved = RoleOutput.model_validate_json(
        (run_dir / "outputs" / "fundamentals_analyst.json").read_text(
            encoding="utf-8"
        )
    )
    assert saved.fields["data_refs"][0]["value"] == pytest.approx(6.45)
    assert saved.fields["data_ref_validation"]["status"] == "verified"
    assert saved.fields["manual_adjustments"][0]["adjustment_id"] == "adj-0001"


def test_apply_adjustment_rejects_value_not_in_evidence(tmp_path):
    run_dir = _prepare_run(tmp_path)

    previous_lang = get_i18n().lang
    set_i18n("en-US")
    try:
        with pytest.raises(ValueError, match="value was not found"):
            apply_data_ref_adjustment(
                run_dir,
                "fundamentals_analyst",
                "fund-001",
                "value",
                "147.6",
                "wrong adjustment",
                evidence_ids=["ev-0001"],
            )
    finally:
        set_i18n(previous_lang)

    saved = RoleOutput.model_validate_json(
        (run_dir / "outputs" / "fundamentals_analyst.json").read_text(
            encoding="utf-8"
        )
    )
    assert saved.fields["data_refs"][0]["value"] == pytest.approx(7.60)
    assert "manual_adjustments" not in saved.fields


def test_apply_adjustment_dry_run_does_not_write(tmp_path):
    run_dir = _prepare_run(tmp_path)
    before = (run_dir / "outputs" / "fundamentals_analyst.json").read_text(
        encoding="utf-8"
    )

    result = apply_data_ref_adjustment(
        run_dir,
        "fundamentals_analyst",
        "fund-001",
        "value",
        "6.45",
        "preview",
        evidence_ids=["ev-0001"],
        dry_run=True,
    )

    assert result["dry_run"] is True
    assert result["removed_outputs"] == []
    after = (run_dir / "outputs" / "fundamentals_analyst.json").read_text(
        encoding="utf-8"
    )
    assert after == before


def test_apply_text_adjustment_updates_narrative_and_records_audit(tmp_path):
    run_dir = _prepare_run(tmp_path)

    result = apply_text_adjustment(
        run_dir,
        "fundamentals_analyst",
        "narrative",
        "test",
        "updated narrative",
        "fix wording",
    )

    assert result["adjustment"]["field"] == "narrative"
    assert result["adjustment"]["occurrences"] == 1
    assert set(result["removed_outputs"]) == {
        "research_manager",
        "report_generator",
        "project_manager",
    }
    saved = RoleOutput.model_validate_json(
        (run_dir / "outputs" / "fundamentals_analyst.json").read_text(
            encoding="utf-8"
        )
    )
    assert saved.narrative == "updated narrative"
    assert saved.fields["manual_adjustments"][0]["field"] == "narrative"


def test_blocked_upstream_roles_detects_rejected_downstream_gate():
    from types import SimpleNamespace

    outputs = {
        "news_analyst": SimpleNamespace(
            fields={
                "data_ref_validation": {
                    "status": "rejected",
                    "downstream_allowed": False,
                }
            }
        ),
        "market_analyst": SimpleNamespace(
            fields={
                "data_ref_validation": {
                    "status": "verified",
                    "downstream_allowed": True,
                }
            }
        ),
    }

    assert _blocked_upstream_roles(outputs, "research_manager") == [
        "news_analyst"
    ]


def _prepare_unit_run(tmp_path: Path) -> Path:
    run_dir = tmp_path / "run-unit"
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True)
    raw = run_dir / "raw"
    raw.mkdir()
    (raw / "ev-0028.json").write_text(
        json.dumps(
            {
                "raw_payload": {
                    "articles": [
                        {
                            "title": "17.30亿元主力资金净流出建筑材料板块",
                            "summary": "test",
                        }
                    ]
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest = EvidenceManifest(
        run_id=run_dir.name,
        recipe_id="test",
        recipe_version="1",
        items=[
            EvidenceItem(
                evidence_id="ev-0028",
                evidence_type="news_raw",
                provider="test",
                method="test",
                summary="news sample",
                raw_ref="raw/ev-0028.json",
                fetched_at="2026-12-09T00:00:00Z",
            )
        ],
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    output = RoleOutput(
        role_id="news_analyst",
        stance="neutral",
        narrative="test",
        cited_evidence=["ev-0028"],
        fields={
            "data_refs": [
                {
                    "ref_id": "DR003",
                    "metric": "sector_net_outflow",
                    "value": 17_300_000_000,
                    "unit": "RMB",
                    "period": "2026-11-13",
                    "basis": "sector",
                    "evidence_ids": ["ev-0028"],
                    "quote": "17.30亿元主力资金净流出建筑材料板块",
                }
            ]
        },
    )
    (outputs / "news_analyst.json").write_text(
        output.model_dump_json(indent=2), encoding="utf-8"
    )
    return run_dir


def _prepare_threshold_run(tmp_path: Path) -> Path:
    """Run with a threshold quote and a guessed value that needs correcting."""
    run_dir = tmp_path / "run-threshold"
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True)
    raw = run_dir / "raw"
    raw.mkdir()
    (raw / "ev-0028.json").write_text(
        json.dumps(
            {
                "raw_payload": {
                    "articles": [
                        {
                            "title": "中国中免等18股净流出资金超千万元",
                            "summary": "2.12 1.37 -312.96",
                        }
                    ]
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest = EvidenceManifest(
        run_id=run_dir.name,
        recipe_id="test",
        recipe_version="1",
        items=[
            EvidenceItem(
                evidence_id="ev-0028",
                evidence_type="news_raw",
                provider="test",
                method="test",
                summary="threshold news sample",
                raw_ref="raw/ev-0028.json",
                fetched_at="2026-12-09T00:00:00Z",
            )
        ],
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    output = RoleOutput(
        role_id="news_analyst",
        stance="neutral",
        narrative="test",
        cited_evidence=["ev-0028"],
        fields={
            "data_refs": [
                {
                    "ref_id": "ref-009",
                    "metric": "individual_stock_outflow",
                    "value": 1.0,
                    "unit": "万元",
                    "period": "2026-11-18",
                    "basis": "company",
                    "evidence_ids": ["ev-0028"],
                    "quote": "中国中免等18股净流出资金超千万元",
                }
            ]
        },
    )
    (outputs / "news_analyst.json").write_text(
        output.model_dump_json(indent=2), encoding="utf-8"
    )
    return run_dir


def test_adjust_threshold_value_to_parsed_bound_becomes_partial(tmp_path):
    run_dir = _prepare_threshold_run(tmp_path)

    result = apply_data_ref_adjustment(
        run_dir,
        "news_analyst",
        "ref-009",
        "value",
        "1000",
        "quote 只写超千万元，使用解析出的边界值",
    )

    assert result["validation"]["status"] == "partial"
    assert result["validation"]["rejected"] == []
    assert result["validation"]["threshold_claims"][0]["bound"] == pytest.approx(
        1000.0
    )
    saved = RoleOutput.model_validate_json(
        (run_dir / "outputs" / "news_analyst.json").read_text(encoding="utf-8")
    )
    assert saved.fields["data_refs"][0]["value"] == pytest.approx(1000.0)


def test_apply_adjustment_file_supports_value_and_unit_together(tmp_path):
    run_dir = _prepare_unit_run(tmp_path)
    correction_file = tmp_path / "corrections.json"
    correction_file.write_text(
        json.dumps(
            {
                "adjustments": [],
                "manual_review": [
                    {
                        "role": "news_analyst",
                        "ref_id": "DR003",
                        "confirmed": True,
                        "field": "value",
                        "new_value": 17.3,
                        "new_unit": "亿元",
                        "reason": "保留亿元表达",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = apply_adjustment_file(run_dir, correction_file)

    assert len(result["results"]) == 1
    adjustment = result["results"][0]["adjustment"]
    assert adjustment["new"] == pytest.approx(17.3)
    assert adjustment["new_unit"] == "亿元"
    assert result["results"][0]["validation"]["status"] == "verified"
    saved = RoleOutput.model_validate_json(
        (run_dir / "outputs" / "news_analyst.json").read_text(encoding="utf-8")
    )
    assert saved.fields["data_refs"][0]["value"] == pytest.approx(17.3)
    assert saved.fields["data_refs"][0]["unit"] == "亿元"


def test_apply_adjustment_file_applies_multiple_items_with_source(tmp_path):
    run_dir = _prepare_run(tmp_path)
    correction_file = tmp_path / "corrections.json"
    correction_file.write_text(
        json.dumps(
            {
                "adjustments": [
                    {
                        "role": "fundamentals_analyst",
                        "ref_id": "fund-001",
                        "field": "value",
                        "new_value": 6.45,
                        "reason": "归母净利润应为 6.45 亿",
                        "evidence_ids": ["ev-0001"],
                    },
                    {
                        "role": "fundamentals_analyst",
                        "field": "narrative",
                        "old_text": "test",
                        "new_value": "updated narrative",
                        "reason": "fix wording",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = apply_adjustment_file(run_dir, correction_file)

    assert result["dry_run"] is False
    assert len(result["results"]) == 2
    assert all(
        item["adjustment"]["source"] == "file" for item in result["results"]
    )
    assert all(
        item["adjustment"]["source_file"] == str(correction_file)
        for item in result["results"]
    )

    saved = RoleOutput.model_validate_json(
        (run_dir / "outputs" / "fundamentals_analyst.json").read_text(
            encoding="utf-8"
        )
    )
    assert saved.fields["data_refs"][0]["value"] == pytest.approx(6.45)
    assert saved.narrative == "updated narrative"
    assert len(saved.fields["manual_adjustments"]) == 2


def test_apply_adjustment_file_applies_only_confirmed_manual_review(tmp_path):
    run_dir = _prepare_run(tmp_path)
    correction_file = tmp_path / "corrections.json"
    correction_file.write_text(
        json.dumps(
            {
                "adjustments": [],
                "manual_review": [
                    {
                        "role": "fundamentals_analyst",
                        "ref_id": "fund-001",
                        "confirmed": True,
                        "field": "value",
                        "new_value": 6.45,
                        "reason": "confirmed manual correction",
                        "evidence_ids": ["ev-0001"],
                    },
                    {
                        "role": "fundamentals_analyst",
                        "ref_id": "fund-001",
                        "confirmed": False,
                        "field": "value",
                        "new_value": 1.0,
                        "reason": "not confirmed",
                        "evidence_ids": ["ev-0001"],
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = apply_adjustment_file(run_dir, correction_file)

    assert len(result["results"]) == 1
    assert result["results"][0]["adjustment"]["confirmed"] is True
    saved = RoleOutput.model_validate_json(
        (run_dir / "outputs" / "fundamentals_analyst.json").read_text(
            encoding="utf-8"
        )
    )
    assert saved.fields["data_refs"][0]["value"] == pytest.approx(6.45)
    assert saved.fields["manual_adjustments"][0]["confirmed"] is True


def _prepare_exemption_run(tmp_path: Path, refs: list[dict] | None = None) -> Path:
    run_dir = _prepare_run(tmp_path)
    path = run_dir / "outputs" / "fundamentals_analyst.json"
    output = RoleOutput.model_validate_json(path.read_text(encoding="utf-8"))
    if refs is None:
        refs = output.fields["data_refs"]
        refs[0]["value"] = 147.6
    output.fields["data_refs"] = refs
    path.write_text(output.model_dump_json(indent=2), encoding="utf-8")
    return run_dir


def _write_corrections(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "corrections.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_file_exemption_requires_confirmed_and_records_snapshot(tmp_path):
    run_dir = _prepare_exemption_run(tmp_path)
    correction_file = _write_corrections(
        tmp_path,
        {
            "adjustments": [],
            "manual_review": [
                {
                    "role": "fundamentals_analyst",
                    "ref_id": "fund-001",
                    "confirmed": True,
                    "allow_unverified": True,
                    "field": "value",
                    "new_value": 147.6,
                    "reason": "quote parser limitation; human confirmed original value",
                    "evidence_ids": ["ev-0001"],
                }
            ],
        },
    )

    result = apply_adjustment_file(run_dir, correction_file)

    item = result["results"][0]
    adjustment = item["adjustment"]
    assert adjustment["status"] == "manual_override"
    assert adjustment["confirmed"] is True
    assert adjustment["allow_unverified"] is True
    assert adjustment["ref_after"]["value"] == pytest.approx(147.6)
    assert adjustment["original_rejection"]["failure_kind"] == "value_not_found"
    assert item["validation"]["status"] == "partial"
    assert item["validation"]["rejected"] == []
    assert item["validation"]["downstream_allowed"] is True
    assert len(item["validation"]["exempted"]) == 1
    assert item["validation"]["exempted"][0]["adjustment_id"] == "adj-0001"

    saved = RoleOutput.model_validate_json(
        (run_dir / "outputs" / "fundamentals_analyst.json").read_text(
            encoding="utf-8"
        )
    )
    validation = saved.fields["data_ref_validation"]
    assert validation["status"] == "partial"
    assert validation["downstream_allowed"] is True
    assert validation["rejected"] == []
    assert validation["exempted"][0]["ref_id"] == "fund-001"
    assert validation["exempted"][0]["failure_kind"] == "value_not_found"
    assert validation["exempted"][0]["exemption_reason"].startswith("quote parser")
    rule_issues = saved.fields["rule_validation"]["issues"]
    assert not [
        issue
        for issue in rule_issues
        if issue.get("rule_id") == "data_refs" and issue.get("blocking")
    ]


def test_file_exemption_without_confirmed_is_rejected(tmp_path):
    run_dir = _prepare_exemption_run(tmp_path)
    before = (run_dir / "outputs" / "fundamentals_analyst.json").read_text(
        encoding="utf-8"
    )
    manual_review_file = _write_corrections(
        tmp_path,
        {
            "adjustments": [],
            "manual_review": [
                {
                    "role": "fundamentals_analyst",
                    "ref_id": "fund-001",
                    "confirmed": False,
                    "allow_unverified": True,
                    "field": "value",
                    "new_value": 147.6,
                    "reason": "missing confirmation",
                    "evidence_ids": ["ev-0001"],
                }
            ],
        },
    )
    with pytest.raises(ValueError, match="confirmed=true"):
        apply_adjustment_file(run_dir, manual_review_file)

    adjustments_file = _write_corrections(
        tmp_path,
        {
            "adjustments": [
                {
                    "role": "fundamentals_analyst",
                    "ref_id": "fund-001",
                    "allow_unverified": True,
                    "field": "value",
                    "new_value": 147.6,
                    "reason": "missing confirmation",
                    "evidence_ids": ["ev-0001"],
                }
            ]
        },
    )
    with pytest.raises(ValueError, match="confirmed=true"):
        apply_adjustment_file(run_dir, adjustments_file)

    after = (run_dir / "outputs" / "fundamentals_analyst.json").read_text(
        encoding="utf-8"
    )
    assert after == before


def test_cli_allow_unverified_is_confirmed_exemption(tmp_path):
    run_dir = _prepare_exemption_run(tmp_path)

    result = apply_data_ref_adjustment(
        run_dir,
        "fundamentals_analyst",
        "fund-001",
        "value",
        "147.6",
        "CLI explicit per-item exemption",
        evidence_ids=["ev-0001"],
        allow_unverified=True,
    )

    adjustment = result["adjustment"]
    assert adjustment["confirmed"] is True
    assert adjustment["status"] == "manual_override"
    assert result["validation"]["status"] == "partial"
    assert result["validation"]["downstream_allowed"] is True
    assert result["validation"]["exempted"][0]["source"] == "cli"


def test_exemption_is_invalidated_when_ref_changes(tmp_path):
    from tradingagents.evidence.data_refs import validate_output_data_refs
    from tradingagents.run.adjustments import _load_evidence_view

    run_dir = _prepare_exemption_run(tmp_path)
    apply_data_ref_adjustment(
        run_dir,
        "fundamentals_analyst",
        "fund-001",
        "value",
        "147.6",
        "exempt original value",
        evidence_ids=["ev-0001"],
        allow_unverified=True,
    )
    output_path = run_dir / "outputs" / "fundamentals_analyst.json"
    output = RoleOutput.model_validate_json(output_path.read_text(encoding="utf-8"))
    output.fields["data_refs"][0]["quote"] = "a different quote after exemption"
    validation = validate_output_data_refs(
        output, _load_evidence_view(run_dir), "fundamentals_analyst", log=False
    )

    assert validation["status"] == "rejected"
    assert validation["exempted"] == []
    assert len(validation["rejected"]) == 1
    assert validation["downstream_allowed"] is False


def test_legacy_manual_override_without_snapshot_is_not_exempted(tmp_path):
    from tradingagents.evidence.data_refs import validate_output_data_refs
    from tradingagents.run.adjustments import _load_evidence_view

    run_dir = _prepare_exemption_run(tmp_path)
    output_path = run_dir / "outputs" / "fundamentals_analyst.json"
    output = RoleOutput.model_validate_json(output_path.read_text(encoding="utf-8"))
    output.fields["manual_adjustments"] = [
        {
            "adjustment_id": "adj-0001",
            "role_id": "fundamentals_analyst",
            "ref_id": "fund-001",
            "field": "value",
            "old": 7.6,
            "new": 147.6,
            "old_unit": "亿元",
            "new_unit": "亿元",
            "reason": "legacy override",
            "source": "cli",
            "confirmed": False,
            "status": "manual_override",
        }
    ]
    validation = validate_output_data_refs(
        output, _load_evidence_view(run_dir), "fundamentals_analyst", log=False
    )

    assert validation["status"] == "rejected"
    assert validation["exempted"] == []
    assert len(validation["rejected"]) == 1
    assert validation["downstream_allowed"] is False


def test_unknown_evidence_cannot_be_exempted(tmp_path):
    run_dir = _prepare_run(tmp_path)
    before = (run_dir / "outputs" / "fundamentals_analyst.json").read_text(
        encoding="utf-8"
    )

    with pytest.raises(ValueError, match="unknown_evidence"):
        apply_data_ref_adjustment(
            run_dir,
            "fundamentals_analyst",
            "fund-001",
            "evidence_ids",
            "ev-9999",
            "try to exempt a missing citation",
            allow_unverified=True,
        )

    after = (run_dir / "outputs" / "fundamentals_analyst.json").read_text(
        encoding="utf-8"
    )
    assert after == before


def test_exemption_only_affects_target_ref(tmp_path):
    base_run = _prepare_exemption_run(tmp_path)
    path = base_run / "outputs" / "fundamentals_analyst.json"
    output = RoleOutput.model_validate_json(path.read_text(encoding="utf-8"))
    first = dict(output.fields["data_refs"][0])
    second = dict(first)
    second["ref_id"] = "fund-002"
    second["value"] = 148.6
    output.fields["data_refs"] = [first, second]
    path.write_text(output.model_dump_json(indent=2), encoding="utf-8")

    correction_file = _write_corrections(
        tmp_path,
        {
            "adjustments": [],
            "manual_review": [
                {
                    "role": "fundamentals_analyst",
                    "ref_id": "fund-001",
                    "confirmed": True,
                    "allow_unverified": True,
                    "field": "value",
                    "new_value": 147.6,
                    "reason": "only this ref is confirmed",
                    "evidence_ids": ["ev-0001"],
                }
            ],
        },
    )
    result = apply_adjustment_file(base_run, correction_file)
    validation = result["results"][0]["validation"]

    assert validation["status"] == "rejected"
    assert validation["downstream_allowed"] is False
    assert [item["ref_id"] for item in validation["exempted"]] == ["fund-001"]
    assert [item["ref_id"] for item in validation["rejected"]] == ["fund-002"]


def test_dry_run_previews_exemption(tmp_path):
    run_dir = _prepare_exemption_run(tmp_path)
    before = (run_dir / "outputs" / "fundamentals_analyst.json").read_text(
        encoding="utf-8"
    )

    result = apply_data_ref_adjustment(
        run_dir,
        "fundamentals_analyst",
        "fund-001",
        "value",
        "147.6",
        "preview exemption",
        evidence_ids=["ev-0001"],
        allow_unverified=True,
        dry_run=True,
    )

    assert result["dry_run"] is True
    assert result["validation"]["status"] == "partial"
    assert result["validation"]["downstream_allowed"] is True
    assert len(result["validation"]["exempted"]) == 1
    assert result["adjustment"]["validation"]["exempted"]
    after = (run_dir / "outputs" / "fundamentals_analyst.json").read_text(
        encoding="utf-8"
    )
    assert after == before


