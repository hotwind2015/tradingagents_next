"""followup6: V-006 / V-014 记录列表日期排序、日期键与 coverage 回归测试。"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from tradingagents.evidence.context.tools import create_evidence_tools
from tradingagents.evidence.indexer import _coverage, create_indexer
from tradingagents.evidence.record_dates import (
    record_date_key,
    records_date_range,
    sorted_records_desc,
)
from tradingagents.models.evidence import EvidenceItem, EvidenceManifest


def _item(
    evidence_id: str,
    evidence_type: str,
    provider: str,
    method: str = "fetch",
) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=evidence_id,
        evidence_type=evidence_type,
        provider=provider,
        method=method,
        params={},
        summary=f"summary {evidence_id}",
        raw_ref=f"raw/{evidence_id}.json",
        fetched_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
    )


def _write_run(tmp_path: Path, entries: list[tuple[EvidenceItem, dict]]) -> Path:
    run_dir = tmp_path / "run-1"
    raw_dir = run_dir / "raw"
    raw_dir.mkdir(parents=True)
    for item, payload in entries:
        (raw_dir / f"{item.evidence_id}.json").write_text(
            json.dumps(
                {
                    "evidence_id": item.evidence_id,
                    "evidence_type": item.evidence_type,
                    "provider": item.provider,
                    "raw_payload": payload,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    manifest = EvidenceManifest(
        run_id=run_dir.name,
        recipe_id="test",
        recipe_version="1",
        items=[item for item, _ in entries],
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(), encoding="utf-8"
    )
    return run_dir


def _tools(run_dir: Path) -> dict:
    return {tool.name: tool for tool in create_evidence_tools(None, str(run_dir))}


def _v006_payload(order: str = "desc") -> dict:
    rows = [
        {"holder_name": "old", "截至日期": "2004-04-12", "股东总数": 108684},
        {"holder_name": "mid", "截至日期": "2024-06-30", "股东总数": 108684},
        {"holder_name": "new", "截至日期": "2026-09-30", "股东总数": 348463},
    ]
    return {
        "holder_type": "main_stock_holder",
        "holders": rows if order == "desc" else list(reversed(rows)),
    }


def test_v006_get_evidence_returns_newest_first(tmp_path):
    for file_order in ("desc", "asc"):
        run_dir = _write_run(
            tmp_path / file_order,
            [
                (
                    _item("ev-0001", "fundamentals_raw", "akshare_fundamentals"),
                    _v006_payload(file_order),
                )
            ],
        )
        raw_path = run_dir / "raw" / "ev-0001.json"
        before = raw_path.read_bytes()

        result = json.loads(_tools(run_dir)["get_evidence"].invoke({"evidence_id": "ev-0001"}))

        dates = [row["截至日期"] for row in result["holders"]]
        assert dates == ["2026-09-30", "2024-06-30", "2004-04-12"]
        assert result["holders"][0]["股东总数"] == 348463
        # raw 文件不可变
        assert raw_path.read_bytes() == before


def test_v006_get_evidence_fields_latest_rows_and_range(tmp_path):
    run_dir = _write_run(
        tmp_path,
        [
            (
                _item("ev-0001", "fundamentals_raw", "akshare_fundamentals"),
                _v006_payload("asc"),
            )
        ],
    )
    result = json.loads(
        _tools(run_dir)["get_evidence_fields"].invoke(
            {"evidence_id": "ev-0001", "fields": ["holders"], "limit": 2}
        )
    )
    fields = result["fields"]
    assert [row["截至日期"] for row in fields["holders"]] == [
        "2026-09-30",
        "2024-06-30",
    ]
    assert fields["records_row_selection"] == "latest_by_date"
    assert fields["records_date_range"] == {
        "start_date": "2024-06-30",
        "end_date": "2026-09-30",
    }
    assert fields["records_date_range_by_field"]["holders"] == fields[
        "records_date_range"
    ]


def test_v006_indexer_coverage_from_record_list(tmp_path):
    payload = _v006_payload("asc")
    coverage = _coverage(payload, {}, csv_value=None)
    assert coverage["start_date"] == "2004-04-12"
    assert coverage["end_date"] == "2026-09-30"
    assert coverage["records"] == 3

    # 显式日期优先，不被记录列表覆盖
    explicit = _coverage(payload, {"start_date": "2020-01-01"}, csv_value=None)
    assert explicit["start_date"] == "2020-01-01"
    assert explicit["end_date"] == "2026-09-30"

    # 索引行显示日期范围
    run_dir = _write_run(
        tmp_path,
        [(_item("ev-0001", "fundamentals_raw", "akshare_fundamentals"), payload)],
    )
    indexer = create_indexer(run_dir / "raw", _load_manifest(run_dir))
    entry = indexer.get("ev-0001")
    assert entry.coverage["start_date"] == "2004-04-12"
    assert entry.coverage["end_date"] == "2026-09-30"
    listing = _tools(run_dir)["list_evidence"].invoke({})
    assert "2004-04-12..2026-09-30" in listing


def _load_manifest(run_dir: Path) -> EvidenceManifest:
    return EvidenceManifest.model_validate_json(
        (run_dir / "evidence_manifest.json").read_text(encoding="utf-8")
    )


def _v014_payload() -> dict:
    start = date(2025, 5, 21)
    end = date(2026, 12, 1)
    span = (end - start).days
    rows = [
        {
            "insider": f"insider-{index}",
            "Start Date": (start + timedelta(days=round(span * index / 149))).isoformat(),
            "Shares": 1000 + index,
        }
        for index in range(150)
    ]
    return {"transactions": rows}


def test_v014_start_date_key_and_coverage(tmp_path):
    payload = _v014_payload()
    assert record_date_key(payload["transactions"]) == "Start Date"

    coverage = _coverage(payload, {}, csv_value=None)
    assert coverage["start_date"] == "2025-05-21"
    assert coverage["end_date"] == "2026-12-01"
    assert coverage["records"] == 150


def test_v014_insider_latest_rows_and_range(tmp_path):
    run_dir = _write_run(
        tmp_path,
        [(_item("ev-0002", "insider_raw", "yfinance_insider"), _v014_payload())],
    )
    raw_path = run_dir / "raw" / "ev-0002.json"
    before = raw_path.read_bytes()

    result = json.loads(
        _tools(run_dir)["get_evidence_fields"].invoke(
            {"evidence_id": "ev-0002", "fields": ["transactions"], "limit": 5}
        )
    )
    fields = result["fields"]
    dates = [row["Start Date"] for row in fields["transactions"]]
    assert dates == sorted(dates, reverse=True)
    assert dates[0] == "2026-12-01"
    assert fields["records_row_selection"] == "latest_by_date"
    assert fields["records_date_range"] == {
        "start_date": min(dates),
        "end_date": "2026-12-01",
    }
    assert raw_path.read_bytes() == before


def test_no_date_list_keeps_order_and_no_range(tmp_path):
    payload = {"items": [{"name": "a"}, {"name": "b"}, {"name": "c"}]}
    run_dir = _write_run(
        tmp_path, [(_item("ev-0003", "sentiment_social_raw", "reddit"), payload)]
    )
    tools = _tools(run_dir)
    full = json.loads(tools["get_evidence"].invoke({"evidence_id": "ev-0003"}))
    assert [row["name"] for row in full["items"]] == ["a", "b", "c"]

    result = json.loads(
        tools["get_evidence_fields"].invoke(
            {"evidence_id": "ev-0003", "fields": ["items"], "limit": 2}
        )
    )
    fields = result["fields"]
    # 顶层无日期列表保持既有行为：整列返回，不附加排序/范围元数据。
    assert [row["name"] for row in fields["items"]] == ["a", "b", "c"]
    assert "records_date_range" not in fields
    assert "records_row_selection" not in fields
    assert records_date_range(payload["items"]) is None
    assert sorted_records_desc(payload["items"]) == payload["items"]

    # _latest_records 对无日期列表的既有 tail 回退保持不变（经共享 helper 覆盖）。
    from tradingagents.evidence.context.tools import _latest_records

    rows, selection = _latest_records(payload["items"], 2)
    assert [row["name"] for row in rows] == ["b", "c"]
    assert selection == "tail"


def test_csv_coverage_still_works(tmp_path):
    csv_text = "date,revenue\n2026-06-30,100\n2026-09-30,200\n"
    coverage = _coverage({}, {}, csv_value=csv_text)
    assert coverage["start_date"] == "2026-06-30"
    assert coverage["end_date"] == "2026-09-30"
    assert coverage["records"] == 2


# ---------------------------------------------------------------------------
# BUG-R13-004: 累计季度日期解析（中文「第1-3季度 / 第1至3季度 / 第1到3季度 ...」）
# ---------------------------------------------------------------------------


def test_cumulative_quarter_normalize_date_variants():
    """累计季度多种中文写法都应解析为结束季度的期末日期。"""
    from tradingagents.evidence.record_dates import normalize_date

    expected = "20260930"
    for text in (
        "2026年第1-3季度",
        "2026年第1至3季度",
        "2026年第1到3季度",
        "2026年第1—3季度",
        "2026年第1~3季度",
        "2026年1-3季度",
        "2026年一至三季度",
        "2026Q1-Q3",
        "2026Q1-3",
        "2026Q1~Q3",
    ):
        assert normalize_date(text) == expected, text
    assert normalize_date("2026年第1-2季度") == "20260630"
    assert normalize_date("2025年第1-4季度") == "20251231"
    # 单季度写法不回归
    assert normalize_date("2026Q3") == "20260930"
    assert normalize_date("2026年第三季度") == "20260930"


def test_cumulative_quarter_list_sorted_newest_first():
    """含累计季度的记录列表应按日期降序（最新在前），不再因解析失败放弃排序。"""
    rows = [
        {"date": "2006年第1季度", "gdp_yoy": 12.4},
        {"date": "2026年第1季度", "gdp_yoy": 5.0},
        {"date": "2026年第1-2季度", "gdp_yoy": 4.7},
        {"date": "2026年第1-3季度", "gdp_yoy": 4.6},
    ]
    ordered = sorted_records_desc(rows)
    assert [row["date"] for row in ordered] == [
        "2026年第1-3季度",
        "2026年第1-2季度",
        "2026年第1季度",
        "2006年第1季度",
    ]


def test_unparseable_date_still_keeps_original_order():
    """任一日期无法解析时仍保持原序（既有「放弃排序」行为不变）。"""
    rows = [
        {"date": "2026年第1季度", "v": 1},
        {"date": "not-a-date", "v": 2},
        {"date": "2026年第1-3季度", "v": 3},
    ]
    assert sorted_records_desc(rows) == rows


# ---------------------------------------------------------------------------
# BUG-R13-004（广义中文日期归类）：截至/截止前缀与中文数字月份
# ---------------------------------------------------------------------------


def test_date_prefix_and_chinese_month_variants():
    """截至/截止前缀与中文数字月份都应被归类（正例），无效日期仍返回 None。"""
    from tradingagents.evidence.record_dates import normalize_date

    assert normalize_date("截至2026年9月") == "20260901"
    assert normalize_date("截止到2026年第3季度") == "20260930"
    assert normalize_date("截止2026年9月30日") == "20260930"
    assert normalize_date("2026年九月") == "20260901"
    assert normalize_date("2026年九月15日") == "20260915"
    # 反例：无效日期不回归为日期
    assert normalize_date("not-a-date") is None
    assert normalize_date("") is None
    assert normalize_date("2026年十三月") is None


def test_standard_report_period_labels():
    """A 股标准财报期标签（三季报/一季报/中报/年报/前三季度/1-9月）归类正确。"""
    from tradingagents.evidence.record_dates import date_precision, normalize_date

    # 财报期标签
    assert normalize_date("2026三季报") == "20260930"
    assert normalize_date("2026年三季报") == "20260930"
    assert normalize_date("2026一季报") == "20260331"
    assert normalize_date("2026年一季报") == "20260331"
    assert normalize_date("2026中报") == "20260630"
    assert normalize_date("2026年报") == "20261231"
    assert normalize_date("2026半年报") == "20260630"
    assert normalize_date("2026年半年度") == "20260630"
    # 跨月区间 / 上半年 / 前三季度
    assert normalize_date("2026年前三季度") == "20260930"
    assert normalize_date("2026年1-9月") == "20260930"
    assert normalize_date("2026年1至9月") == "20260930"
    assert normalize_date("2026年1~9月") == "20260930"
    assert normalize_date("2026年上半年") == "20260630"
    assert normalize_date("2026年1-6月") == "20260630"
    assert normalize_date("2026年1-3月") == "20260331"
    # 年度 / 年份：年末，精度 6
    assert normalize_date("2026年度") == "20261231"
    assert normalize_date("2026年") == "20261231"
    assert date_precision("2026年度") == 6
    assert date_precision("2026年") == 6
    # 「累计」后缀剥离
    assert normalize_date("2026年1-9月累计") == "20260930"
    assert normalize_date("2026年三季报累计") == "20260930"
    # 既有行为不变：年月仍是月精度 20260901，季度仍是期末 20260930
    assert normalize_date("2026年9月") == "20260901"
    assert date_precision("2026年9月") == 6
    assert normalize_date("2026年第三季度") == "20260930"
    assert normalize_date("2026年第1-3季度") == "20260930"
    # 反例：无效值仍 None
    assert normalize_date("not-a-date") is None
    assert normalize_date("2026年十三月") is None
