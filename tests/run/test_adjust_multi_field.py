"""adjust 原子多字段修正测试（BUG-R13-002）。

场景：一条派生 data_ref 同时存在两个错误——formula 用了未绑定到 inputs 的裸名
（input_missing）且 value 与证据复算不符（value_mismatch）。单字段修正无论先后
都会在中间态被校验拒绝，必须支持同一条 ref 的多字段原子修正。

覆盖：
- 正例：派生 ref 同时改 formula + value 一次通过，ref_after 快照正确，status=applied。
- 反例：多字段合并后仍错误 / 错量纲 / 10x 仍被拒。
- 单字段路径不回归（原有 apply_data_ref_adjustment 单字段行为不变）。
- dry-run 与 apply 一致。
- 审计记录 / fields_applied 与 V-005 豁免逻辑不冲突（不产生 manual_override/exempted）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tradingagents.models.evidence import EvidenceItem, EvidenceManifest
from tradingagents.roles.base import RoleOutput
from tradingagents.run.adjustments import (
    apply_adjustment_file,
    apply_data_ref_adjustment,
)
from tradingagents.utils import get_i18n, set_i18n


@pytest.fixture(autouse=True)
def _restore_i18n():
    """保存/恢复全局 i18n 语言，避免依赖套件中其他测试的语言状态。"""
    previous = get_i18n().lang
    yield
    set_i18n(previous)


# 校验拒绝的错误消息随 i18n 语言变化，断言两种语言都可命中。
_REJECTED_RE = r"修正被证据校验拒绝|adjustment rejected by evidence validation"


def _prepare_derived_run(tmp_path: Path) -> Path:
    """构造含派生 ref 的最小 run：两个直接 ref + 一条错误派生 ref。"""
    run_dir = tmp_path / "run-derived"
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True)
    raw = run_dir / "raw"
    raw.mkdir()
    (raw / "ev-0001.json").write_text(
        json.dumps(
            {
                "raw_payload": {
                    "data": [
                        {"date": "2026-12-29", "volume": 31842371.0},
                        {"date": "2026-12-24", "volume": 60950975.0},
                    ]
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest = EvidenceManifest(
        run_id="run-derived",
        recipe_id="test",
        recipe_version="1",
        items=[
            EvidenceItem(
                evidence_id="ev-0001",
                evidence_type="market_raw_kline",
                provider="test",
                method="test",
                summary="test evidence",
                raw_ref="raw/ev-0001.json",
                fetched_at="2026-12-08T00:00:00Z",
            )
        ],
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )

    data_refs = [
        {
            "ref_id": "r_volume",
            "metric": "成交量",
            "value": 31842371.0,
            "unit": "股",
            "period": "2026-12-29",
            "basis": "日线成交量",
            "evidence_ids": ["ev-0001"],
            "quote": '"volume": 31842371.0',
            "source_path": "data[0].volume",
        },
        {
            "ref_id": "r_vol_1224",
            "metric": "成交量",
            "value": 60950975.0,
            "unit": "股",
            "period": "2026-12-24",
            "basis": "日线成交量",
            "evidence_ids": ["ev-0001"],
            "quote": '"volume": 60950975.0',
            "source_path": "data[1].volume",
        },
        {
            "ref_id": "r_vol_ratio_1224",
            "metric": "成交量倍数",
            "value": 0.506,
            "unit": "倍",
            "period": "2026-12-29",
            "basis": "由2026-12-29与2026-12-24成交量推导",
            "evidence_ids": ["ev-0001"],
            "formula": "vol_1229/vol_1224",
            "inputs": ["r_volume", "r_vol_1224"],
        },
    ]
    output = RoleOutput(
        role_id="market_analyst",
        stance="neutral",
        narrative="test",
        cited_evidence=["ev-0001"],
        fields={"data_refs": data_refs},
    )
    (outputs / "market_analyst.json").write_text(
        output.model_dump_json(indent=2), encoding="utf-8"
    )
    for role_id in ("research_manager", "report_generator", "project_manager"):
        (outputs / f"{role_id}.json").write_text("{}", encoding="utf-8")
    (outputs / "orchestration_plan.json").write_text(
        json.dumps(
            {
                "dependencies": {
                    "market_analyst": [],
                    "research_manager": ["market_analyst"],
                    "trader": ["research_manager"],
                    "risk_manager": ["research_manager", "trader"],
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return run_dir


def _load_refs(run_dir: Path) -> dict[str, dict]:
    saved = RoleOutput.model_validate_json(
        (run_dir / "outputs" / "market_analyst.json").read_text(encoding="utf-8")
    )
    return {ref["ref_id"]: ref for ref in saved.fields["data_refs"]}


def _load_output(run_dir: Path) -> RoleOutput:
    return RoleOutput.model_validate_json(
        (run_dir / "outputs" / "market_analyst.json").read_text(encoding="utf-8")
    )


# ---------------------------------------------------------------------------
# 正例：多字段原子修正一次通过
# ---------------------------------------------------------------------------


def test_multi_field_adjustment_fixes_derived_ref_atomically(tmp_path):
    run_dir = _prepare_derived_run(tmp_path)

    result = apply_data_ref_adjustment(
        run_dir,
        "market_analyst",
        "r_vol_ratio_1224",
        field="",
        new_value="",
        reason="formula 裸名 + value 0.506 错值，需同时修正",
        fields={"formula": "r_volume/r_vol_1224", "value": "0.522"},
    )

    adjustment = result["adjustment"]
    assert adjustment["status"] == "applied"
    assert adjustment["field"] == "formula+value"
    assert adjustment.get("fields_applied") == ["formula", "value"]
    assert adjustment["old"] == {"formula": "vol_1229/vol_1224", "value": 0.506}
    assert adjustment["new"] == {"formula": "r_volume/r_vol_1224", "value": pytest.approx(0.522)}
    assert adjustment["allow_unverified"] is False
    assert adjustment["confirmed"] is False
    # 非豁免：不产生 manual_override / original_rejection
    assert adjustment["original_rejection"] is None
    assert result["validation"]["status"] == "verified"
    assert result["validation"]["rejected"] == []

    refs = _load_refs(run_dir)
    assert refs["r_vol_ratio_1224"]["formula"] == "r_volume/r_vol_1224"
    assert refs["r_vol_ratio_1224"]["value"] == pytest.approx(0.522)
    # ref_after 快照是完整归一化后的 ref
    assert adjustment["ref_after"]["ref_id"] == "r_vol_ratio_1224"
    assert adjustment["ref_after"]["formula"] == "r_volume/r_vol_1224"
    assert adjustment["ref_after"]["value"] == pytest.approx(0.522)


# ---------------------------------------------------------------------------
# 反例：多字段合并后仍错误 / 错量纲 / 10x 仍被拒
# ---------------------------------------------------------------------------


def test_multi_field_wrong_value_still_rejected(tmp_path):
    run_dir = _prepare_derived_run(tmp_path)
    with pytest.raises(ValueError, match=_REJECTED_RE):
        apply_data_ref_adjustment(
            run_dir,
            "market_analyst",
            "r_vol_ratio_1224",
            field="",
            new_value="",
            reason="wrong value",
            fields={"formula": "r_volume/r_vol_1224", "value": "0.999"},
        )
    # 失败不落盘
    refs = _load_refs(run_dir)
    assert refs["r_vol_ratio_1224"]["value"] == pytest.approx(0.506)


def test_multi_field_wrong_dimension_still_rejected(tmp_path):
    run_dir = _prepare_derived_run(tmp_path)
    with pytest.raises(ValueError, match=_REJECTED_RE):
        apply_data_ref_adjustment(
            run_dir,
            "market_analyst",
            "r_vol_ratio_1224",
            field="",
            new_value="",
            reason="wrong dimension",
            fields={"formula": "r_volume/r_vol_1224", "value": "0.522", "unit": "元"},
        )


def test_multi_field_ten_x_still_rejected(tmp_path):
    run_dir = _prepare_derived_run(tmp_path)
    with pytest.raises(ValueError, match=_REJECTED_RE):
        apply_data_ref_adjustment(
            run_dir,
            "market_analyst",
            "r_vol_ratio_1224",
            field="",
            new_value="",
            reason="10x",
            fields={"formula": "r_volume/r_vol_1224", "value": "5.22"},
        )


# ---------------------------------------------------------------------------
# 单字段路径不回归
# ---------------------------------------------------------------------------


def test_single_field_adjustment_path_unchanged(tmp_path):
    run_dir = _prepare_derived_run(tmp_path)
    result = apply_data_ref_adjustment(
        run_dir,
        "market_analyst",
        "r_volume",
        field="value",
        new_value="31842371.0",
        reason="single field",
    )
    assert result["adjustment"]["field"] == "value"
    assert result["adjustment"]["status"] == "applied"
    assert result["adjustment"]["old"] == 31842371.0


def test_single_field_still_rejects_derived_mid_state(tmp_path):
    """单字段只改 formula 仍会被拒（中间态 value_mismatch）。"""
    run_dir = _prepare_derived_run(tmp_path)
    with pytest.raises(ValueError, match=_REJECTED_RE):
        apply_data_ref_adjustment(
            run_dir,
            "market_analyst",
            "r_vol_ratio_1224",
            field="formula",
            new_value="r_volume/r_vol_1224",
            reason="only formula",
        )


# ---------------------------------------------------------------------------
# dry-run 与 apply 一致
# ---------------------------------------------------------------------------


def test_multi_field_dry_run_does_not_write(tmp_path):
    run_dir = _prepare_derived_run(tmp_path)
    before = (run_dir / "outputs" / "market_analyst.json").read_text(encoding="utf-8")
    result = apply_data_ref_adjustment(
        run_dir,
        "market_analyst",
        "r_vol_ratio_1224",
        field="",
        new_value="",
        reason="preview",
        fields={"formula": "r_volume/r_vol_1224", "value": "0.522"},
        dry_run=True,
    )
    assert result["dry_run"] is True
    assert result["removed_outputs"] == []
    assert result["adjustment"]["status"] == "applied"
    assert result["adjustment"].get("fields_applied") == ["formula", "value"]
    after = (run_dir / "outputs" / "market_analyst.json").read_text(encoding="utf-8")
    assert after == before


# ---------------------------------------------------------------------------
# 批量文件 fields 映射 + 审计兼容
# ---------------------------------------------------------------------------


def test_adjustment_file_fields_mapping(tmp_path):
    run_dir = _prepare_derived_run(tmp_path)
    file_path = tmp_path / "adjust.json"
    file_path.write_text(
        json.dumps(
            {
                "adjustments": [
                    {
                        "role": "market_analyst",
                        "ref_id": "r_vol_ratio_1224",
                        "fields": {
                            "formula": "r_volume/r_vol_1224",
                            "value": "0.522",
                        },
                        "reason": "multi-field via file",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = apply_adjustment_file(run_dir, file_path)
    assert result["results"][0]["adjustment"]["status"] == "applied"
    assert result["results"][0]["adjustment"]["field"] == "formula+value"
    refs = _load_refs(run_dir)
    assert refs["r_vol_ratio_1224"]["value"] == pytest.approx(0.522)


def test_adjustment_file_empty_fields_rejected(tmp_path):
    run_dir = _prepare_derived_run(tmp_path)
    file_path = tmp_path / "adjust.json"
    file_path.write_text(
        json.dumps(
            {
                "adjustments": [
                    {
                        "role": "market_analyst",
                        "ref_id": "r_vol_ratio_1224",
                        "fields": {},
                        "reason": "empty fields",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        apply_adjustment_file(run_dir, file_path)


def _prepare_count_run(tmp_path: Path) -> Path:
    """构造计数 ref run：formula/inputs 写错，正确修法是清空改为直接计数引用。"""
    run_dir = tmp_path / "run-count"
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True)
    raw = run_dir / "raw"
    raw.mkdir()
    articles = [
        {"title": f"news {index}", "summary": f"summary {index}"}
        for index in range(20)
    ]
    (raw / "ev-0001.json").write_text(
        json.dumps({"raw_payload": {"articles": articles}}, ensure_ascii=False),
        encoding="utf-8",
    )
    manifest = EvidenceManifest(
        run_id="run-count",
        recipe_id="test",
        recipe_version="1",
        items=[
            EvidenceItem(
                evidence_id="ev-0001",
                evidence_type="news_raw",
                provider="test",
                method="test",
                summary="news list",
                raw_ref="raw/ev-0001.json",
                fetched_at="2026-12-30T00:00:00Z",
            )
        ],
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    data_refs = [
        {
            "ref_id": "ref_news_sample_size",
            "metric": "本轮新闻样本条数",
            "value": 20.0,
            "unit": "条",
            "period": "2026-12-16至2026-12-30",
            "basis": "ev-0028 的 articles 列表条目人工计数",
            "evidence_ids": ["ev-0001"],
            "quote": "",
            "source_path": "articles",
            "formula": "20",
            "inputs": ["n_articles=20"],
        }
    ]
    output = RoleOutput(
        role_id="sentiment_analyst",
        stance="neutral",
        narrative="test",
        cited_evidence=["ev-0001"],
        fields={"data_refs": data_refs},
    )
    (outputs / "sentiment_analyst.json").write_text(
        output.model_dump_json(indent=2), encoding="utf-8"
    )
    return run_dir


def test_adjustment_file_clears_formula_and_inputs(tmp_path):
    """adjust --file 用 fields formula="" + inputs=[] 清空派生标记改为直接计数引用。"""
    run_dir = _prepare_count_run(tmp_path)
    file_path = tmp_path / "adjust.json"
    file_path.write_text(
        json.dumps(
            {
                "adjustments": [
                    {
                        "role": "sentiment_analyst",
                        "ref_id": "ref_news_sample_size",
                        "fields": {"formula": "", "inputs": []},
                        "reason": "人工计数 articles 列表长度，改为直接计数引用",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = apply_adjustment_file(run_dir, file_path)
    item = result["results"][0]
    adjustment = item["adjustment"]
    assert adjustment["status"] == "applied"
    assert adjustment["fields_applied"] == ["formula", "inputs"]
    assert adjustment["ref_after"]["formula"] == ""
    assert adjustment["ref_after"]["inputs"] == []
    assert item["validation"]["status"] == "partial"
    assert item["validation"]["rejected"] == []

    output = RoleOutput.model_validate_json(
        (run_dir / "outputs" / "sentiment_analyst.json").read_text(encoding="utf-8")
    )
    saved_ref = next(
        ref
        for ref in output.fields["data_refs"]
        if ref["ref_id"] == "ref_news_sample_size"
    )
    assert saved_ref["formula"] == ""
    assert saved_ref["inputs"] == []
    audit = output.fields["manual_adjustments"][-1]
    assert audit["fields_applied"] == ["formula", "inputs"]


def test_adjustment_file_keeps_formula_without_inputs_rejected(tmp_path):
    """反例：仍保留引用未绑定输入的 formula 时校验仍拒绝。"""
    run_dir = _prepare_count_run(tmp_path)
    file_path = tmp_path / "adjust-bad.json"
    file_path.write_text(
        json.dumps(
            {
                "adjustments": [
                    {
                        "role": "sentiment_analyst",
                        "ref_id": "ref_news_sample_size",
                        "fields": {"formula": "n_articles", "inputs": []},
                        "reason": "keep derived formula but clear inputs",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=_REJECTED_RE):
        apply_adjustment_file(run_dir, file_path)


def test_multi_field_audit_compatible_with_v005(tmp_path):
    """多字段修正不产生 V-005 豁免；审计记录可被 adjustment_log 消费。"""
    run_dir = _prepare_derived_run(tmp_path)
    apply_data_ref_adjustment(
        run_dir,
        "market_analyst",
        "r_vol_ratio_1224",
        field="",
        new_value="",
        reason="atomic fix",
        fields={"formula": "r_volume/r_vol_1224", "value": "0.522"},
    )
    output = _load_output(run_dir)
    adjustments = output.fields["manual_adjustments"]
    assert len(adjustments) == 1
    assert adjustments[0]["status"] == "applied"
    assert adjustments[0]["allow_unverified"] is False
    assert adjustments[0]["ref_after"]["formula"] == "r_volume/r_vol_1224"
    # 没有 manual_override 豁免
    assert all(
        adj.get("status") != "manual_override" for adj in adjustments
    )
