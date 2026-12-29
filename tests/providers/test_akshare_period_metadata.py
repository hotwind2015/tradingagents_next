"""AKShare 财报期间元数据测试。"""

from __future__ import annotations

from tradingagents.providers.akshare.fundamentals import (
    _column_periods,
    _period_metadata,
    _row_periods,
)


def test_column_periods_normalize_wide_table_columns():
    periods = _column_periods(["指标", "20260930", "20260630", "19931231"])
    assert periods == ["2026-09-30", "2026-06-30", "1993-12-31"]


def test_row_periods_read_report_dates():
    periods = _row_periods(
        [
            {"report_date": "2026-09-30T00:00:00"},
            {"report_date": "2026-06-30"},
        ]
    )
    assert periods == ["2026-09-30", "2026-06-30"]


def test_row_periods_read_sina_report_day_column():
    periods = _row_periods(
        [
            {"报告日": "20260930"},
            {"报告日": "20260630"},
        ]
    )
    assert periods == ["2026-09-30", "2026-06-30"]


def test_period_metadata_marks_descending_order_and_latest_date():
    meta = _period_metadata(["2026-09-30", "2026-06-30"])
    assert meta["periods"] == ["2026-06-30", "2026-09-30"]
    assert meta["period_format"] == "YYYY-MM-DD"
    assert meta["row_count"] == 2
    assert meta["sort"] == "desc"
    assert meta["as_of_date"] == "2026-09-30"
    assert meta["latest_data_date"] == "2026-09-30"


def test_period_metadata_marks_ascending_order():
    meta = _period_metadata(["2026-03-31", "2026-06-30"])
    assert meta["sort"] == "asc"
    assert meta["latest_data_date"] == "2026-06-30"


def test_macro_latest_period_label_handles_cumulative_quarters():
    import pandas as pd

    from tradingagents.providers.akshare.macro import _latest_period_label

    quarterly = pd.DataFrame(
        {"date": ["2026年第1季度", "2026年第1-2季度", "2026年第1-3季度"]}
    )
    assert _latest_period_label(quarterly) == "2026年第1-3季度"

    monthly = pd.DataFrame({"date": ["2026年10月份", "2026年11月份"]})
    assert _latest_period_label(monthly) == "2026年11月份"

    iso = pd.DataFrame({"date": ["2026-11-20T00:00:00.000", "2026-12-21T00:00:00.000"]})
    assert _latest_period_label(iso) == "2026-12-21T00:00:00.000"
