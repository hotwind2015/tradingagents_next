"""从 Round 13 之前 44 条 data_refs 反例矩阵中提炼的自包含回归用例。

原矩阵（.planning/archive/.../data-refs-direction/inject_counterexamples.py
+ counterexamples.json）锚定真实 run 证据，依赖 runs/ 下的历史 run 数据。
本文件把其中与「单位/方向」最相关的关键正反例改写成纯 tmp_path 内联证据，
不依赖 runs/，可独立运行并纳入 git 管理。

覆盖的类别：
- direct_positive_unit_equivalence  单位等价（万元↔元、ratio↔%）
- direct_negative_10x / 01x          10x / 0.1x 放大缩小
- direct_negative_cross_dimension    跨量纲（%→元、%→股）
- direct_negative_opposite_sign      方向相反
- direct_negative_binding            unknown_evidence 绑定失败
- direct_negative_precision_from_concept  近似锚点被写成精确值
- direct_positive_approximate        近似/阈值表达为 partial 不阻断
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tradingagents.evidence.data_refs import normalize_data_refs, validate_data_refs
from tradingagents.evidence.view import EvidenceView
from tradingagents.models.evidence import EvidenceItem, EvidenceManifest


def _view(tmp_path: Path, payload: dict, *, evidence_id: str = "ev-0001") -> EvidenceView:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(exist_ok=True)
    (raw_dir / f"{evidence_id}.json").write_text(
        json.dumps({"raw_payload": payload}, ensure_ascii=False),
        encoding="utf-8",
    )
    item = EvidenceItem(
        evidence_id=evidence_id,
        evidence_type="news_raw",
        provider="test",
        method="test",
        summary="test evidence",
        raw_ref=f"raw/{evidence_id}.json",
        fetched_at="2026-12-08T00:00:00Z",
    )
    manifest = EvidenceManifest(
        run_id="test-run",
        recipe_id="test",
        recipe_version="1",
        items=[item],
    )
    return EvidenceView(manifest.items, raw_dir)


def _ref(**overrides) -> dict:
    value = {
        "ref_id": "dr-0001",
        "metric": "指标",
        "value": 14.76,
        "unit": "亿元",
        "period": "2026-12-02",
        "basis": "company",
        "evidence_ids": ["ev-0001"],
        "quote": "",
    }
    value.update(overrides)
    return value


# ---------------------------------------------------------------------------
# direct_positive_unit_equivalence: 单位等价，应 verified
# ---------------------------------------------------------------------------


def test_unit_equivalence_wan_vs_yuan(tmp_path):
    """17.71亿元 == 1,771,000,000 元，同量纲等价换算应 verified。"""
    view = _view(
        tmp_path,
        {"sector_flow": "17.71亿元主力资金净流入某板块"},
    )
    ref = _ref(
        metric="主力净流入",
        value=1_771_000_000.0,
        unit="元",
        quote="17.71亿元主力资金净流入某板块",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "verified", result


def test_unit_equivalence_ratio_vs_percent(tmp_path):
    """0.1031 ratio == 10.31%，ratio↔% 确定性换算应 verified。"""
    view = _view(
        tmp_path,
        {"financials": {"returnOnEquity": 0.1031}},
    )
    ref = _ref(
        metric="净资产收益率",
        value=10.31,
        unit="%",
        quote="returnOnEquity: 0.1031",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "verified", result


# ---------------------------------------------------------------------------
# direct_negative_10x / 01x: 数值放大缩小，应 rejected
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "unit"),
    [
        (-63.8, "%"),   # 10x：证据是 -6.38%
        (-0.638, "%"),  # 0.1x：证据是 -6.38%
    ],
)
def test_scale_mismatch_pct_rejected(tmp_path, value, unit):
    view = _view(
        tmp_path,
        {"news": [{"summary": "中际旭创（300308.SZ）跌6.38%，报375.83元/股。"}]},
    )
    ref = _ref(
        metric="涨跌幅",
        value=value,
        unit=unit,
        quote="中际旭创（300308.SZ）跌6.38%，报375.83元/股。",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected", result
    assert result["rejected"][0]["failure_kind"] in {
        "value_scale_mismatch",
        "value_scale_ambiguous",
    }


# ---------------------------------------------------------------------------
# direct_negative_cross_dimension: 跨量纲，应 rejected
# ---------------------------------------------------------------------------


def test_cross_dimension_pct_to_amount_rejected(tmp_path):
    """证据是 6.38%（ratio 量纲），ref 声明单位 元（amount 量纲），应拒绝。"""
    view = _view(
        tmp_path,
        {"news": [{"summary": "中际旭创跌6.38%，报375.83元/股。"}]},
    )
    ref = _ref(
        metric="涨跌幅",
        value=6.38,
        unit="元",
        quote="中际旭创跌6.38%，报375.83元/股。",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected", result
    assert result["rejected"][0]["failure_kind"] in {
        "unit_dimension_mismatch",
        "value_not_found",
    }


def test_cross_dimension_pct_to_shares_rejected(tmp_path):
    """证据是 51%（ratio 量纲），ref 声明单位 股（quantity 量纲），应拒绝。"""
    view = _view(
        tmp_path,
        {"news": [{"summary": "前十大机构持股比例合计51.0%"}]},
    )
    ref = _ref(
        metric="持股比例",
        value=51.0,
        unit="股",
        quote="前十大机构持股比例合计51.0%",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected", result
    assert result["rejected"][0]["failure_kind"] in {
        "unit_dimension_mismatch",
        "value_not_found",
    }


# ---------------------------------------------------------------------------
# direct_negative_opposite_sign: 方向相反，应 rejected
# ---------------------------------------------------------------------------


def test_opposite_direction_rejected(tmp_path):
    """证据是下跌 6.38%，ref 报告 +6.38（方向相反），应拒绝。"""
    view = _view(
        tmp_path,
        {"news": [{"summary": "中际旭创跌6.38%，报375.83元/股。"}]},
    )
    ref = _ref(
        metric="涨跌幅",
        value=6.38,
        unit="%",
        quote="中际旭创跌6.38%，报375.83元/股。",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected", result
    assert result["rejected"][0]["reason_code"] in {
        "opposite_direction",
        "value_not_found",
    }


# ---------------------------------------------------------------------------
# direct_negative_binding: 绑定不存在的证据，应 rejected
# ---------------------------------------------------------------------------


def test_unknown_evidence_rejected(tmp_path):
    view = _view(tmp_path, {"news": [{"summary": "某新闻 12.3%"}]})
    ref = _ref(
        metric="涨跌幅",
        value=12.3,
        unit="%",
        evidence_ids=["ev-9999"],
        quote="某新闻 12.3%",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected", result
    assert result["rejected"][0]["failure_kind"] == "unknown_evidence"


# ---------------------------------------------------------------------------
# direct_negative_precision_from_concept: 近似锚点写成精确值，应 rejected
# ---------------------------------------------------------------------------


def test_precision_from_concept_rejected(tmp_path):
    """证据是「接近九成」（≈90%），ref 写成精确值 89.3，应 precision_unverified 拒绝。"""
    view = _view(
        tmp_path,
        {"news": [{"summary": "富临精工(300432)预期涨幅接近九成"}]},
    )
    ref = _ref(
        metric="预期涨幅",
        value=89.3,
        unit="%",
        quote="富临精工(300432)预期涨幅接近九成",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "rejected", result
    assert result["rejected"][0]["failure_kind"] == "precision_unverified"


# ---------------------------------------------------------------------------
# direct_positive_approximate: 近似/阈值表达应 partial 不阻断
# ---------------------------------------------------------------------------


def test_approximate_claim_is_partial_not_blocking(tmp_path):
    """证据「封单量接近52万手」，ref 用锚点值 52 万手，应 partial 不阻断。"""
    view = _view(
        tmp_path,
        {"news": [{"summary": "盛和资源直线涨停，截至发稿，封单量接近52万手。"}]},
    )
    ref = _ref(
        metric="封单量",
        value=52.0,
        unit="万手",
        quote="盛和资源直线涨停，截至发稿，封单量接近52万手。",
    )
    result = validate_data_refs(normalize_data_refs([ref]), view)
    assert result["status"] == "partial", result
    assert result["rejected"] == []
