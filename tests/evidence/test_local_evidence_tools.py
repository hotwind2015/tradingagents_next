"""本地 Evidence 索引、提取工具和 DataRouter 合同测试。"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from tradingagents.evidence.context.tools import (
    EvidenceAlias,
    _default_config_dir,
    create_evidence_tool_context,
    create_evidence_tools,
)
from tradingagents.evidence.indexer import create_indexer
from tradingagents.models.evidence import EvidenceItem, EvidenceManifest
from tradingagents.providers.base import RawEvidence
from tradingagents.run.data_router import DataFetchError, DataRouter


def test_default_evidence_type_configs_live_under_config_directory():
    config_dir = _default_config_dir()

    assert config_dir == (
        Path(__file__).resolve().parents[2] / "config" / "evidence_types"
    )
    assert (config_dir / "market.yaml").is_file()


def _item(
    evidence_id: str,
    evidence_type: str,
    provider: str,
    raw_ref: str,
    params: dict | None = None,
    method: str = "fetch",
) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=evidence_id,
        evidence_type=evidence_type,
        provider=provider,
        method=method,
        params=params or {},
        summary=f"summary {evidence_id}",
        raw_ref=raw_ref,
        fetched_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
    )


def _write_run(
    tmp_path: Path,
    evidence: list[tuple[EvidenceItem, dict]],
) -> Path:
    run_dir = tmp_path / "run-1"
    raw_dir = run_dir / "raw"
    raw_dir.mkdir(parents=True)
    for item, payload in evidence:
        (raw_dir / f"{item.evidence_id}.json").write_text(
            json.dumps(
                {
                    "evidence_id": item.evidence_id,
                    "evidence_type": item.evidence_type,
                    "provider": item.provider,
                    "raw_payload": payload,
                }
            ),
            encoding="utf-8",
        )
    manifest = EvidenceManifest(
        run_id=run_dir.name,
        recipe_id="test",
        recipe_version="1",
        items=[item for item, _ in evidence],
    )
    (run_dir / "evidence_manifest.json").write_text(
        manifest.model_dump_json(),
        encoding="utf-8",
    )
    return run_dir


def test_indexer_keeps_provider_schemas_separate_and_indexes_manifest_params(tmp_path):
    first = _item(
        "ev-0001",
        "market_raw_kline",
        "provider_a",
        "raw/ev-0001.json",
        {"period": "daily"},
    )
    second = _item(
        "ev-0002",
        "market_raw_kline",
        "provider_b",
        "raw/ev-0002.json",
    )
    run_dir = _write_run(
        tmp_path,
        [
            (first, {"close": 10.5, "volume": 100}),
            (second, {"settlement": 10.4, "turnover": 20}),
        ],
    )
    manifest = EvidenceManifest.model_validate_json(
        (run_dir / "evidence_manifest.json").read_text(encoding="utf-8")
    )

    indexer = create_indexer(run_dir / "raw", manifest)
    schema = indexer.get_schemas()["market_raw_kline"]

    assert indexer.get("ev-0001").params == {"period": "daily"}
    assert set(schema["provider_schemas"]["provider_a::fetch"]["fields"]) == {
        "close",
        "volume",
    }
    assert set(schema["provider_schemas"]["provider_b::fetch"]["fields"]) == {
        "settlement",
        "turnover",
    }
    assert (
        "settlement"
        not in schema["provider_schemas"]["provider_a::fetch"]["fields"]
    )


def test_bound_tools_apply_shared_aliases_and_extract_csv_columns(tmp_path):
    csv_text = (
        "# downloaded daily bars\n"
        "Date,Open,Close,Volume\n"
        "2025-01-02,10,11,100\n"
        "2025-01-03,11,12,120\n"
    )
    item = _item(
        "ev-0001",
        "provider_kline",
        "yfinance_kline",
        "raw/ev-0001.json",
        {"interval": "1d", "adjust": "raw"},
        method="history",
    )
    run_dir = _write_run(
        tmp_path,
        [
            (
                item,
                {
                    "csv": csv_text,
                    "records": 2,
                    "description": "Provider raw description",
                },
            )
        ],
    )
    config_dir = tmp_path / "config" / "evidence_types"
    config_dir.mkdir(parents=True)
    (config_dir / "market.yaml").write_text(
        """
evidence_types:
  market_raw_kline:
    description: Config semantic description
    aliases:
      - evidence_type: provider_kline
        provider_id: yfinance_kline
        method: history
    fields:
      Close: Closing price
""",
        encoding="utf-8",
    )
    tools = create_evidence_tools(
        evidence_view=None,
        run_dir=str(run_dir),
        config_dir=config_dir,
    )
    by_name = {tool.name: tool for tool in tools}

    evidence = json.loads(
        by_name["get_evidence"].invoke({"evidence_id": "ev-0001"})
    )
    selected = json.loads(
        by_name["get_evidence_fields"].invoke(
            {"evidence_id": "ev-0001", "fields": ["close"]}
        )
    )
    schema = json.loads(
        by_name["get_evidence_schema"].invoke(
            {"evidence_type": "provider_kline"}
        )
    )
    listed = by_name["list_evidence"].invoke({})
    limited = json.loads(
        by_name["get_evidence_fields"].invoke(
            {
                "evidence_id": "ev-0001",
                "fields": ["Close"],
                "limit": 1,
            }
        )
    )

    assert evidence == {
        "csv": csv_text,
        "records": 2,
        "description": "Provider raw description",
    }
    assert selected["fields"]["csv_records"] == [
        {"Close": "11"},
        {"Close": "12"},
    ]
    provider_schema = schema["provider_schemas"][0]
    assert provider_schema["provider"] == "yfinance_kline"
    assert provider_schema["method"] == "history"
    assert provider_schema["csv_columns"] == [
        "Date",
        "Open",
        "Close",
        "Volume",
    ]
    assert schema["descriptions"]["market_raw_kline"] == (
        "Config semantic description"
    )
    assert schema["field_semantics"]["market_raw_kline"]["Close"] == (
        "Closing price"
    )
    assert schema["records"][0]["raw_description"] == "Provider raw description"
    assert "frequency=1d" in listed
    assert (
        "Config semantic description"
        in by_name["list_evidence_types"].description
    )
    assert limited["fields"]["csv_total_records"] == 2
    assert limited["fields"]["csv_truncated"] is True
    assert len(limited["fields"]["csv_records"]) == 1


def test_csv_preview_selects_latest_periods_for_descending_financial_csv(tmp_path):
    csv_text = (
        "报告日,revenue\n"
        "20260930,100\n"
        "20260630,90\n"
        "20260331,80\n"
        "20251231,70\n"
    )
    item = _item(
        "ev-0001",
        "financials_raw",
        "akshare_fundamentals",
        "raw/ev-0001.json",
        method="akshare_financial_report_sina",
    )
    run_dir = _write_run(
        tmp_path,
        [
            (
                item,
                {
                    "csv": csv_text,
                    "periods": [
                        "2025-12-31",
                        "2026-03-31",
                        "2026-06-30",
                        "2026-09-30",
                    ],
                    "sort": "desc",
                    "latest_data_date": "2026-09-30",
                },
            )
        ],
    )
    tools = create_evidence_tools(evidence_view=None, run_dir=str(run_dir))
    by_name = {tool.name: tool for tool in tools}

    result = json.loads(
        by_name["get_evidence_fields"].invoke(
            {"evidence_id": "ev-0001", "fields": ["csv"], "limit": 2}
        )
    )

    records = result["fields"]["csv_records"]
    assert [row["报告日"] for row in records] == ["20260930", "20260630"]
    assert result["fields"]["csv_row_selection"] == "latest_by_period"
    assert result["fields"]["csv_period_column"] == "报告日"
    assert result["fields"]["csv_truncated"] is True


def test_top_level_record_lists_select_latest_by_date(tmp_path):
    item = _item(
        "ev-0001",
        "insider_raw",
        "akshare_fundamentals",
        "raw/ev-0001.json",
        method="akshare_shareholder_change_ths",
    )
    run_dir = _write_run(
        tmp_path,
        [
            (
                item,
                {
                    "holder_type": "shareholder_changes",
                    "holders": [
                        {"holder_name": "old", "截至日期": "2020-12-31"},
                        {"holder_name": "mid", "截至日期": "2024-12-31"},
                        {"holder_name": "new", "截至日期": "2026-09-30"},
                    ],
                    "transactions": [
                        {"holder_name": "old", "公告日期": "2015-01-17"},
                        {"holder_name": "mid", "公告日期": "2018-01-25"},
                        {"holder_name": "new", "公告日期": "2020-12-02"},
                    ],
                },
            )
        ],
    )
    tools = create_evidence_tools(evidence_view=None, run_dir=str(run_dir))
    by_name = {tool.name: tool for tool in tools}

    result = json.loads(
        by_name["get_evidence_fields"].invoke(
            {
                "evidence_id": "ev-0001",
                "fields": ["holders", "transactions"],
                "limit": 2,
            }
        )
    )

    fields = result["fields"]
    # 读取时按日期降序：最新在前（V-006 修法 0）。
    assert [row["截至日期"] for row in fields["holders"]] == [
        "2026-09-30",
        "2024-12-31",
    ]
    assert [row["公告日期"] for row in fields["transactions"]] == [
        "2020-12-02",
        "2018-01-25",
    ]
    assert fields["records_row_selection"] == "latest_by_date"
    assert fields["records_row_selection_by_field"]["holders"] == "latest_by_date"
    assert (
        fields["records_row_selection_by_field"]["transactions"]
        == "latest_by_date"
    )
    assert fields["records_date_range_by_field"]["holders"] == {
        "start_date": "2024-12-31",
        "end_date": "2026-09-30",
    }


def test_get_evidence_fields_batches_by_type_and_tracks_read_coverage(tmp_path):
    first = _item(
        "ev-0001",
        "market_indicators",
        "calc",
        "raw/ev-0001.json",
        params={"indicator": "rsi"},
    )
    second = _item(
        "ev-0002",
        "market_indicators",
        "calc",
        "raw/ev-0002.json",
        params={"indicator": "macd"},
    )
    kline = _item(
        "ev-0003",
        "market_raw_kline",
        "provider_a",
        "raw/ev-0003.json",
    )
    run_dir = _write_run(
        tmp_path,
        [
            (first, {"indicator": "rsi", "values": {"2026-12-04": 42.1}}),
            (second, {"indicator": "macd", "values": {"2026-12-04": -0.3}}),
            (kline, {"close": 10.5}),
        ],
    )
    config_dir = tmp_path / "config" / "evidence_types"
    config_dir.mkdir(parents=True)
    (config_dir / "market.yaml").write_text(
        """
evidence_types:
  market_raw_indicators:
    description: Calculated technical indicators
    aliases:
      - evidence_type: market_indicators
    fields:
      indicator: Indicator identifier
      values: Calculated values
""",
        encoding="utf-8",
    )
    tools = create_evidence_tools(
        evidence_view=None,
        run_dir=str(run_dir),
        config_dir=config_dir,
        allowed_evidence_types={"market_raw_indicators"},
    )
    fields_tool = next(
        tool for tool in tools if tool.name == "get_evidence_fields"
    )

    batched = json.loads(
        fields_tool.invoke(
            {
                "evidence_type": "market_raw_indicators",
                "fields": ["indicator", "values"],
                "max_records": 1,
            }
        )
    )
    assert batched["count"] == 1
    assert batched["truncated"] is True
    assert batched["evidence"][0]["evidence_id"] == "ev-0001"
    assert batched["evidence"][0]["fields"]["indicator"] == "rsi"

    explicit = json.loads(
        fields_tool.invoke(
            {
                "evidence_ids": ["ev-0001", "ev-0002"],
                "fields": ["indicator"],
            }
        )
    )
    assert [record["evidence_id"] for record in explicit["evidence"]] == [
        "ev-0001",
        "ev-0002",
    ]
    assert explicit["truncated"] is False

    denied = json.loads(
        fields_tool.invoke(
            {
                "evidence_ids": ["ev-0003"],
                "fields": ["close"],
            }
        )
    )
    assert "不在当前角色允许访问的类型范围内" in denied["evidence"][0]["error"]


def test_evidence_coverage_counts_only_successfully_read_records(tmp_path):
    read_item = _item(
        "ev-0001",
        "market_raw_indicators",
        "calc",
        "raw/ev-0001.json",
    )
    missing_item = _item(
        "ev-0002",
        "market_raw_indicators",
        "calc",
        "raw/ev-0002.json",
    )
    run_dir = _write_run(
        tmp_path,
        [
            (read_item, {"indicator": "rsi", "values": [42.1]}),
            (missing_item, {"indicator": "macd", "values": [-0.3]}),
        ],
    )
    context = create_evidence_tool_context(
        evidence_view=None,
        run_dir=str(run_dir),
    )
    fields_tool = next(
        tool
        for tool in create_evidence_tools(
            evidence_view=None,
            run_dir=str(run_dir),
            context=context,
        )
        if tool.name == "get_evidence_fields"
    )
    fields_tool.invoke(
        {"evidence_id": "ev-0001", "fields": ["indicator", "values"]}
    )
    coverage = context.evidence_coverage()

    assert coverage["available"] == 2
    assert coverage["read"] == 1
    assert coverage["missing"] == 1
    assert coverage["read_ids"] == ["ev-0001"]
    assert coverage["missing_ids"] == ["ev-0002"]
    assert coverage["missing_by_type"] == {
        "market_raw_indicators": ["ev-0002"]
    }


def test_evidence_index_lists_ids_and_available_fields_per_type(tmp_path):
    indicator = _item(
        "ev-0001",
        "market_indicators",
        "calc",
        "raw/ev-0001.json",
        params={"indicator": "rsi"},
    )
    snapshot = _item(
        "ev-0002",
        "market_verified_snapshot",
        "snapshot_provider",
        "raw/ev-0002.json",
    )
    unrelated = _item(
        "ev-0003",
        "news_raw",
        "news_provider",
        "raw/ev-0003.json",
    )
    run_dir = _write_run(
        tmp_path,
        [
            (indicator, {"indicator": "rsi", "values": [42.1]}),
            (snapshot, {"snapshot": "quote", "latest_date": "2026-12-04"}),
            (unrelated, {"articles": []}),
        ],
    )
    config_dir = tmp_path / "config" / "evidence_types"
    config_dir.mkdir(parents=True)
    (config_dir / "market.yaml").write_text(
        """
evidence_types:
  market_raw_indicators:
    description: Calculated technical indicators
    aliases:
      - evidence_type: market_indicators
  market_raw_snapshot:
    description: Point-in-time snapshot
    aliases:
      - evidence_type: market_verified_snapshot
""",
        encoding="utf-8",
    )
    context = create_evidence_tool_context(
        evidence_view=None,
        run_dir=str(run_dir),
        config_dir=config_dir,
        allowed_evidence_types={"market_indicators", "market_verified_snapshot"},
    )

    index = context.evidence_index()

    assert "ev-0001" in index
    assert "ev-0002" in index
    assert "ev-0003" not in index
    assert "market_raw_indicators" in index
    assert "[fields: indicator, values]" in index
    assert "rsi" in index


def test_get_evidence_fields_csv_all_columns_uses_line_item_key(tmp_path):
    csv_text = (
        "# transposed financial statement\n"
        ",2026-09-30,2026-06-30\n"
        "Total Revenue,100,90\n"
        "Net Income,10,8\n"
    )
    item = _item(
        "ev-0001",
        "financials_raw",
        "yfinance_fundamentals",
        "raw/ev-0001.json",
        method="yf_income_statement",
    )
    run_dir = _write_run(tmp_path, [(item, {"csv": csv_text})])
    tools = create_evidence_tools(evidence_view=None, run_dir=str(run_dir))
    fields_tool = next(
        tool for tool in tools if tool.name == "get_evidence_fields"
    )

    result = json.loads(
        fields_tool.invoke(
            {"evidence_id": "ev-0001", "fields": ["csv"], "limit": 10}
        )
    )

    assert result["fields"]["csv_columns"] == [
        "line_item",
        "2026-09-30",
        "2026-06-30",
    ]
    assert result["fields"]["csv_records"][0]["line_item"] == "Total Revenue"
    assert result["fields"]["csv_records"][0]["2026-09-30"] == "100"


def test_allowed_evidence_ids_restrict_access(tmp_path):
    first = _item(
        "ev-0001",
        "market_raw_kline",
        "provider_a",
        "raw/ev-0001.json",
    )
    second = _item(
        "ev-0002",
        "market_raw_kline",
        "provider_a",
        "raw/ev-0002.json",
    )
    run_dir = _write_run(
        tmp_path,
        [
            (first, {"close": 10}),
            (second, {"close": 11}),
        ],
    )
    tools = create_evidence_tools(
        evidence_view=None,
        run_dir=str(run_dir),
        allowed_evidence_types={"market_raw_kline"},
        allowed_evidence_ids={"ev-0001"},
    )
    by_name = {tool.name: tool for tool in tools}

    listed = by_name["list_evidence"].invoke({})
    denied = by_name["get_evidence"].invoke({"evidence_id": "ev-0002"})

    assert "ev-0001" in listed
    assert "ev-0002" not in listed
    assert "不在当前角色允许访问的类型范围内" in denied


def test_get_evidence_returns_complete_raw_payload_without_truncation(tmp_path):
    csv_text = "Date,Close\n" + "\n".join(
        f"row-{index},{index}" for index in range(251)
    )
    raw_payload = {
        "csv": csv_text,
        "records": 251,
        "start_date": "2025-01-01",
        "end_date": "2025-12-31",
    }
    item = _item(
        "ev-0001",
        "market_raw_kline",
        "yfinance_kline",
        "raw/ev-0001.json",
    )
    run_dir = _write_run(tmp_path, [(item, raw_payload)])
    tools = create_evidence_tools(evidence_view=None, run_dir=str(run_dir))
    get_evidence = next(tool for tool in tools if tool.name == "get_evidence")

    result = json.loads(get_evidence.invoke({"evidence_id": "ev-0001"}))

    assert result == raw_payload


def test_alias_selector_requires_exact_type_and_optional_provider_method():
    alias = EvidenceAlias(
        evidence_type="financials_raw",
        canonical_type="fundamentals_raw_income",
        provider_id="yfinance_fundamentals",
        method="yf_income_statement",
    )

    assert alias.matches(
        SimpleNamespace(
            evidence_type="financials_raw",
            provider="yfinance_fundamentals",
            method="yf_income_statement",
        )
    )
    assert not alias.matches(
        SimpleNamespace(
            evidence_type="financials_raw",
            provider="alpha_vantage_fundamentals",
            method="yf_income_statement",
        )
    )
    assert not alias.matches(
        SimpleNamespace(
            evidence_type="news_raw",
            provider="yfinance_fundamentals",
            method="yf_income_statement",
        )
    )


def test_shared_type_config_is_independent_of_calling_role(tmp_path):
    item = _item(
        "ev-0001",
        "market_raw_kline",
        "provider_a",
        "raw/ev-0001.json",
    )
    run_dir = _write_run(tmp_path, [(item, {"close": 10})])
    config_dir = tmp_path / "config" / "evidence_types"
    config_dir.mkdir(parents=True)
    (config_dir / "market.yaml").write_text(
        """
evidence_types:
  market_raw_kline:
    description: Shared market price series
    fields:
      close: Closing price
""",
        encoding="utf-8",
    )

    schemas = []
    for role_id in ("market_analyst", "risk_manager", "report_generator"):
        tools = create_evidence_tools(
            evidence_view=None,
            run_dir=str(run_dir),
            analyst_outputs={role_id: {}},
            config_dir=config_dir,
        )
        schema_tool = next(
            tool for tool in tools if tool.name == "get_evidence_schema"
        )
        schemas.append(
            json.loads(
                schema_tool.invoke({"evidence_type": "market_raw_kline"})
            )
        )

    assert all(
        schema["descriptions"]["market_raw_kline"] == "Shared market price series"
        for schema in schemas
    )
    assert all(
        schema["field_semantics"]["market_raw_kline"]["close"] == "Closing price"
        for schema in schemas
    )


def test_provider_description_is_fallback_and_missing_description_stays_empty(tmp_path):
    described = _item(
        "ev-0001",
        "unconfigured_type",
        "provider_a",
        "raw/ev-0001.json",
    )
    undescribed = _item(
        "ev-0002",
        "unconfigured_type",
        "provider_b",
        "raw/ev-0002.json",
    )
    empty_type = _item(
        "ev-0003",
        "empty_description_type",
        "provider_c",
        "raw/ev-0003.json",
    )
    run_dir = _write_run(
        tmp_path,
        [
            (described, {"description": "Provider A data description"}),
            (undescribed, {"value": 1}),
            (empty_type, {"value": 2}),
        ],
    )
    config_dir = tmp_path / "empty_evidence_types"
    config_dir.mkdir()
    tools = create_evidence_tools(
        evidence_view=None,
        run_dir=str(run_dir),
        config_dir=config_dir,
    )
    schema_tool = next(tool for tool in tools if tool.name == "get_evidence_schema")

    described_schema = json.loads(
        schema_tool.invoke({"evidence_type": "unconfigured_type"})
    )
    empty_schema = json.loads(
        schema_tool.invoke({"evidence_type": "empty_description_type"})
    )

    assert described_schema["descriptions"]["unconfigured_type"] == (
        "provider_a/fetch: Provider A data description"
    )
    assert empty_schema["descriptions"]["empty_description_type"] == ""


def test_method_aliases_select_distinct_canonical_types(tmp_path):
    income = _item(
        "ev-0001",
        "financials_raw",
        "yfinance_fundamentals",
        "raw/ev-0001.json",
        method="yf_income_statement",
    )
    balance = _item(
        "ev-0002",
        "financials_raw",
        "yfinance_fundamentals",
        "raw/ev-0002.json",
        method="yf_balance_sheet",
    )
    run_dir = _write_run(
        tmp_path,
        [
            (income, {"revenue": 100}),
            (balance, {"total_assets": 200}),
        ],
    )
    config_dir = tmp_path / "config" / "evidence_types"
    config_dir.mkdir(parents=True)
    (config_dir / "fundamentals.yaml").write_text(
        """
evidence_types:
  financials_raw:
    description: Generic financial statement data
    aliases:
      - evidence_type: financials_raw
  fundamentals_raw_income:
    description: Income statement data
    aliases:
      - evidence_type: financials_raw
        provider_id: yfinance_fundamentals
        method: yf_income_statement
  fundamentals_raw_balance:
    description: Balance sheet data
    aliases:
      - evidence_type: financials_raw
        provider_id: yfinance_fundamentals
        method: yf_balance_sheet
""",
        encoding="utf-8",
    )
    tools = create_evidence_tools(
        evidence_view=None,
        run_dir=str(run_dir),
        config_dir=config_dir,
    )
    schema_tool = next(tool for tool in tools if tool.name == "get_evidence_schema")
    schema = json.loads(schema_tool.invoke({"evidence_type": "financials_raw"}))

    records = {record["evidence_id"]: record for record in schema["records"]}
    assert records["ev-0001"]["canonical_types"] == ["fundamentals_raw_income"]
    assert records["ev-0002"]["canonical_types"] == ["fundamentals_raw_balance"]
    assert schema["descriptions"] == {
        "fundamentals_raw_balance": "Balance sheet data",
        "fundamentals_raw_income": "Income statement data",
    }


class _FakeI18n:
    def t(self, key: str, **kwargs) -> str:
        return key


class _FakeStore:
    def __init__(self):
        self.manifest = EvidenceManifest(
            run_id="run-1",
            recipe_id="test",
            recipe_version="1",
        )
        self.payloads = []

    def append(self, item, payload):
        self.manifest.items.append(item)
        self.payloads.append(payload)


class _FakeProvider:
    provider_id = "fake_provider"
    provides = {"market_raw_kline"}

    def __init__(self, evidence_type: str):
        self.evidence_type = evidence_type

    def fetch(self, req):
        return [
            RawEvidence(
                evidence_type=self.evidence_type,
                provider=self.provider_id,
                method="fake_fetch",
                params={"period": "daily"},
                summary="fake data",
                raw_payload={"close": 10},
            )
        ]


class _FakePluginManager:
    def __init__(self, provider):
        self.provider = provider

    def get(self, plugin_type, provider_id):
        assert plugin_type == "provider"
        assert provider_id == "fake_provider"
        return self.provider


class _FakeCsvKlineProvider:
    provider_id = "fake_provider"
    provides = {"market_raw_kline"}

    def fetch(self, req):
        return [
            RawEvidence(
                evidence_type="market_raw_kline",
                provider=self.provider_id,
                method="fake_fetch",
                params={"period": "daily"},
                summary="fake data",
                raw_payload={
                    "csv": (
                        "Date,Open,High,Low,Close,Volume\n"
                        "2026-12-08,3.6,3.82,3.57,3.8,21883926\n"
                    ),
                    "records": 1,
                },
            )
        ]


def test_data_router_canonicalizes_provider_payload(monkeypatch):
    monkeypatch.setattr(
        "tradingagents.run.data_router.get_i18n",
        lambda: _FakeI18n(),
    )
    store = _FakeStore()
    router = DataRouter(
        plugin_manager=_FakePluginManager(_FakeCsvKlineProvider()),
        store=store,
    )

    router.fetch_and_store("300737", "market_raw_kline", ["fake_provider"])

    payload = store.payloads[0]
    assert payload["schema_version"] == "1"
    assert payload["data"][0]["close"] == 3.8
    assert payload["data"][0]["volume"] == 21883926.0
    assert payload["date_range"] == {"start": "2026-12-08", "end": "2026-12-08"}
    assert "csv" not in payload


def test_data_router_persists_provider_params_and_rejects_wrong_type(monkeypatch):
    monkeypatch.setattr(
        "tradingagents.run.data_router.get_i18n",
        lambda: _FakeI18n(),
    )
    store = _FakeStore()
    router = DataRouter(
        plugin_manager=_FakePluginManager(_FakeProvider("market_raw_kline")),
        store=store,
    )

    router.fetch_and_store("AAPL", "market_raw_kline", ["fake_provider"])
    assert store.manifest.items[0].params == {"period": "daily"}

    wrong_store = _FakeStore()
    wrong_router = DataRouter(
        plugin_manager=_FakePluginManager(_FakeProvider("news_raw")),
        store=wrong_store,
    )
    with pytest.raises(DataFetchError):
        wrong_router.fetch_and_store("AAPL", "market_raw_kline", ["fake_provider"])
    assert wrong_store.manifest.items == []


class _EmptyProvider:
    provider_id = "fake_provider"
    provides = {"market_raw_kline"}

    def fetch(self, req):
        return []


class _UnavailablePayloadProvider:
    provider_id = "fake_provider"
    provides = {"market_raw_kline"}

    def __init__(self, payloads):
        self.payloads = payloads

    def fetch(self, req):
        return [
            RawEvidence(
                evidence_type="market_raw_kline",
                provider=self.provider_id,
                method="fake_fetch",
                params={},
                summary="fake",
                raw_payload=payload,
            )
            for payload in self.payloads
        ]


def test_data_router_skips_empty_provider_without_error(monkeypatch):
    monkeypatch.setattr(
        "tradingagents.run.data_router.get_i18n",
        lambda: _FakeI18n(),
    )
    store = _FakeStore()
    router = DataRouter(
        plugin_manager=_FakePluginManager(_EmptyProvider()),
        store=store,
    )

    result = router.fetch_and_store("300737", "market_raw_kline", ["fake_provider"])

    assert result is False
    assert store.manifest.items == []
    assert store.payloads == []


def test_data_router_skips_unavailable_payloads_and_keeps_usable(monkeypatch):
    monkeypatch.setattr(
        "tradingagents.run.data_router.get_i18n",
        lambda: _FakeI18n(),
    )
    store = _FakeStore()
    provider = _UnavailablePayloadProvider(
        [
            {"error": "No market data for 'AAPL'"},
            {"withheld": "point-in-time guard"},
            {},
            {
                "csv": (
                    "Date,Open,High,Low,Close,Volume\n"
                    "2026-12-08,3.6,3.82,3.57,3.8,21883926\n"
                ),
                "records": 1,
            },
        ]
    )
    router = DataRouter(
        plugin_manager=_FakePluginManager(provider),
        store=store,
    )

    result = router.fetch_and_store("AAPL", "market_raw_kline", ["fake_provider"])

    assert result is True
    assert len(store.manifest.items) == 1
    assert store.manifest.items[0].evidence_id == "ev-0001"
    assert store.payloads[0]["data"][0]["close"] == 3.8


def test_data_router_skips_all_unavailable_payloads(monkeypatch):
    monkeypatch.setattr(
        "tradingagents.run.data_router.get_i18n",
        lambda: _FakeI18n(),
    )
    store = _FakeStore()
    provider = _UnavailablePayloadProvider([{"error": "fetch failed"}])
    router = DataRouter(
        plugin_manager=_FakePluginManager(provider),
        store=store,
    )

    result = router.fetch_and_store("AAPL", "market_raw_kline", ["fake_provider"])

    assert result is False
    assert store.manifest.items == []
    assert store.payloads == []


def test_data_router_skips_empty_provider_chain(monkeypatch):
    monkeypatch.setattr(
        "tradingagents.run.data_router.get_i18n",
        lambda: _FakeI18n(),
    )
    store = _FakeStore()
    router = DataRouter(
        plugin_manager=_FakePluginManager(_EmptyProvider()),
        store=store,
    )

    result = router.fetch_and_store("002011", "sentiment_social_reddit", [])

    assert result is False
    assert store.manifest.items == []


def test_reddit_provider_returns_no_evidence_when_unavailable(monkeypatch):
    from datetime import date

    from tradingagents.providers.base import DataRequest
    from tradingagents.providers.reddit import social as reddit_social

    monkeypatch.setattr(
        reddit_social,
        "_fetch_subreddit_posts",
        lambda *args, **kwargs: None,
    )
    provider = reddit_social.RedditSocialProvider()
    req = DataRequest(
        evidence_type="sentiment_social_reddit",
        ticker="AAPL",
        as_of=date(2026, 12, 15),
        params={"subreddits": ["stocks", "investing"]},
    )

    assert provider.fetch(req) == []

    monkeypatch.setattr(
        reddit_social,
        "_fetch_subreddit_posts",
        lambda *args, **kwargs: [],
    )
    assert provider.fetch(req) == []


def test_stocktwits_provider_returns_no_evidence_when_unavailable(monkeypatch):
    from datetime import date
    from urllib.error import HTTPError

    from tradingagents.providers.base import DataRequest
    from tradingagents.providers.stocktwits import social as stocktwits_social

    def fail_urlopen(*args, **kwargs):
        raise HTTPError("https://example.invalid", 404, "Not Found", {}, None)

    monkeypatch.setattr(stocktwits_social, "urlopen", fail_urlopen)
    provider = stocktwits_social.StockTwitsSocialProvider()
    req = DataRequest(
        evidence_type="sentiment_social_stocktwits",
        ticker="AAPL",
        as_of=date(2026, 12, 15),
    )
    assert provider.fetch(req) == []

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"messages": []}'

    monkeypatch.setattr(stocktwits_social, "urlopen", lambda *a, **k: _Resp())
    assert provider.fetch(req) == []


def test_yfinance_fundamentals_skips_failed_statements_and_empty_insider(monkeypatch):
    from datetime import date

    import pandas as pd

    from tradingagents.providers.base import DataRequest
    from tradingagents.providers.yfinance import fundamentals as yf_fund

    monkeypatch.setattr(
        yf_fund,
        "_statement",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("no data")),
    )
    provider = yf_fund.YFinanceFundamentalsProvider()
    req = DataRequest(
        evidence_type="financials_raw",
        ticker="0700.HK",
        as_of=date(2026, 12, 15),
        params={"freq": "quarterly"},
    )
    assert provider.fetch(req) == []

    class _FakeTicker:
        insider_transactions = pd.DataFrame()

    monkeypatch.setattr(yf_fund.yf, "Ticker", lambda symbol: _FakeTicker())
    insider_req = DataRequest(
        evidence_type="insider_raw",
        ticker="AAPL",
        as_of=date(2026, 12, 15),
    )
    assert provider.fetch(insider_req) == []
