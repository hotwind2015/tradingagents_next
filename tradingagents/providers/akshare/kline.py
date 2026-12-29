"""AKShare K-line and Snapshot Provider.

Provides:
- market_raw_kline: Raw OHLCV data from AKShare (东财/新浪/腾讯)
- market_verified_snapshot: Verified market snapshot from real-time data
"""

from __future__ import annotations

import logging
import os

# Disable tqdm progress bars from akshare
os.environ.setdefault("TQDM_DISABLE", "1")

import logging
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from tradingagents.providers.alpha_vantage._common import (
    AlphaVantageNotConfiguredError,
    AlphaVantageRateLimitError,
)
from tradingagents.providers.akshare._common import (
    AKShareDataUnavailableError,
    AKShareNetworkError,
    AKShareRateLimitError,
    add_metadata,
    classify_akshare_error,
    ensure_numeric,
    get_provider_i18n_key,
    handle_akshare_error,
    standardize_kline_columns,
    standardize_spot_columns,
    to_akshare_date,
    t_provider,
    validate_kline_data,
)
from tradingagents.providers.base import DataProvider, DataRequest, RawEvidence
from tradingagents.providers.akshare import _cache, _em_client
from tradingagents.utils import get_i18n

logger = logging.getLogger(__name__)

# =============================================================================
# Constants
# =============================================================================

# Data source priorities for kline
KLINE_SOURCES = ["sina", "tx", "em"]
SNAPSHOT_SOURCES = ["sina", "em"]

# Default parameters
DEFAULT_LOOKBACK_DAYS = 365
DEFAULT_ADJUST = "qfq"  # 前复权

# Column name mappings for different sources
COL_MAP_EM = {
    "日期": "date",
    "股票代码": "symbol",
    "开盘": "open",
    "收盘": "close",
    "最高": "high",
    "最低": "low",
    "成交量": "volume",
    "成交额": "amount",
    "振幅": "amplitude",
    "涨跌幅": "pct_change",
    "涨跌额": "change",
    "换手率": "turnover_rate",
}

COL_MAP_SINA = {
    "date": "date",
    "open": "open",
    "high": "high",
    "low": "low",
    "close": "close",
    "volume": "volume",
    "amount": "amount",
}

COL_MAP_TX = {
    "date": "date",
    "open": "open",
    "close": "close",
    "high": "high",
    "low": "low",
    "volume": "volume",
    "turnover": "turnover",
    "amount": "amount",
}

SNAPSHOT_COL_MAP_EM = {
    "代码": "symbol",
    "名称": "name",
    "最新价": "price",
    "涨跌幅": "pct_change",
    "涨跌额": "change",
    "成交量": "volume",
    "成交额": "amount",
    "振幅": "amplitude",
    "最高": "high",
    "最低": "low",
    "今开": "open",
    "昨收": "prev_close",
    "量比": "volume_ratio",
    "换手率": "turnover_rate",
    "市盈率-动态": "pe_ttm",
    "市净率": "pb",
    "总市值": "total_market_cap",
    "流通市值": "circulating_market_cap",
}


def _as_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(number) else number


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _format_yyyymmdd(value: Any) -> str:
    text = str(value or "").strip()
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return text


class AKShareKlineProvider:
    """AKShare K-line and Snapshot Provider.

    provider_id = "akshare_kline"
    provides = {"market_raw_kline", "market_verified_snapshot"}
    """

    provider_id = "akshare_kline"
    provides = {"market_raw_kline", "market_verified_snapshot"}
    plugin_type = "provider"

    def __init__(self, **kwargs):
        """Initialize with provider_args from recipe.

        Args:
            look_back_days: Days to look back for kline data (default: 365)
            adjust: Adjustment mode - "qfq" (前复权), "hfq" (后复权), "" (不复权)
            sources: List of data sources to try in order (default: ["em", "sina", "tx"])
        """
        self.default_look_back_days = kwargs.get("look_back_days", 365)
        self.default_adjust = kwargs.get("adjust", "qfq")
        self.sources = kwargs.get("sources", KLINE_SOURCES)
        self.snapshot_sources = kwargs.get("snapshot_sources", SNAPSHOT_SOURCES)
        self.enrich_valuation = kwargs.get("enrich_valuation", True)
        self.enrich_company_info = kwargs.get("enrich_company_info", True)
        self.em_impersonate = kwargs.get(
            "em_impersonate", _em_client.DEFAULT_IMPERSONATE
        )
        self.em_host_attempts = int(
            kwargs.get("em_host_attempts", _em_client.DEFAULT_HOST_ATTEMPTS)
        )
        self.em_request_delay = float(
            kwargs.get("em_request_delay", _em_client.DEFAULT_REQUEST_DELAY)
        )

    def fetch(self, req: DataRequest) -> list[RawEvidence]:
        i18n = get_i18n()
        results = []

        if req.evidence_type == "market_raw_kline":
            results.extend(self._fetch_raw_kline(req))
        elif req.evidence_type == "market_verified_snapshot":
            results.extend(self._fetch_verified_snapshot(req))

        return results

    # -------------------------------------------------------------------------
    # market_raw_kline: Historical OHLCV data
    # -------------------------------------------------------------------------
    def _fetch_raw_kline(self, req: DataRequest) -> list[RawEvidence]:
        """Fetch raw OHLCV data from AKShare."""
        symbol = req.ticker
        start_date = req.params.get("start_date", (datetime.now() - timedelta(days=self.default_look_back_days)).strftime("%Y-%m-%d"))
        end_date = req.params.get("end_date", datetime.now().strftime("%Y-%m-%d"))
        adjust = req.params.get("adjust", self.default_adjust)
        period = req.params.get("period", "daily")

        # Try each source in priority order
        last_error = None
        for source in self.sources:
            try:
                df = self._fetch_kline_from_source(source, symbol, period, start_date, end_date, adjust)
                if df is not None and not df.empty:
                    # Standardize columns first
                    df = self._standardize_kline_columns(df, source)
                    df = self._append_latest_snapshot(df, symbol, req)

                    # Validate data quality after standardization
                    warnings = validate_kline_data(df, symbol)
                    for w in warnings:
                        logger.warning(w)

                    # Generate summary
                    summary = self._generate_kline_summary(symbol, df, source)

                    return [RawEvidence(
                        evidence_type="market_raw_kline",
                        provider=self.provider_id,
                        method=f"akshare_{source}_kline",
                        params={"source": source, "period": period, "adjust": adjust, "start_date": start_date, "end_date": end_date},
                        summary=summary,
                        raw_payload=self._df_to_raw_payload(df, source)
                    )]

            except Exception as e:
                last_error = handle_akshare_error(e, symbol, f"fetch kline from {source}")
                logger.warning(f"Source {source} failed for {symbol}: {e}")
                continue

        # All sources failed
        if last_error:
            raise last_error
        raise AKShareDataUnavailableError(f"No data available for {symbol} from any source")

    def _fetch_kline_from_source(self, source: str, symbol: str, period: str,
                                  start_date: str, end_date: str, adjust: str) -> pd.DataFrame | None:
        """Fetch kline data from specific source, reusing the run-local cache."""
        import akshare as ak

        ak_symbol = self._format_symbol_for_source(source, symbol)
        cache_key = (
            f"kline:{source}:{ak_symbol}:{period}:{adjust}:{start_date}:{end_date}"
        )

        def _load() -> pd.DataFrame | None:
            if source == "em":
                return _em_client.fetch_kline(
                    ak_symbol,
                    period=period,
                    start_date=to_akshare_date(start_date),
                    end_date=to_akshare_date(end_date),
                    adjust=adjust,
                    impersonate=self.em_impersonate,
                    attempts=self.em_host_attempts,
                    delay=self.em_request_delay,
                )
            elif source == "sina":
                return ak.stock_zh_a_hist_sina(
                    symbol=ak_symbol,
                    period=period,
                    start_date=to_akshare_date(start_date),
                    end_date=to_akshare_date(end_date),
                    adjust=adjust
                )
            elif source == "tx":
                return ak.stock_zh_a_hist_tx(
                    symbol=ak_symbol,
                    start_date=to_akshare_date(start_date),
                    end_date=to_akshare_date(end_date),
                    adjust=adjust
                )
            return None

        df = _cache.cached_source_call(
            source, cache_key, _cache.KLINE_CACHE_TTL, _load
        )
        # 缓存持有原始 DataFrame，返回副本避免下游标准化时污染缓存。
        return df.copy() if isinstance(df, pd.DataFrame) else df

    def _format_symbol_for_source(self, source: str, symbol: str) -> str:
        """Format symbol for specific data source."""
        if source == "em":
            # 东财使用不带前缀的6位代码
            return symbol.split(".")[0] if "." in symbol else symbol
        elif source == "sina":
            # 新浪使用 sz/sh 前缀
            market = "sh" if symbol.startswith(("6", "688")) else "sz"
            code = symbol.split(".")[0] if "." in symbol else symbol
            return f"{market}{code}"
        elif source == "tx":
            # 腾讯使用 sz/sh 前缀
            market = "sz" if symbol.startswith(("0", "3")) else "sh"
            code = symbol.split(".")[0] if "." in symbol else symbol
            return f"{market}{code}"
        return symbol

    def _standardize_kline_columns(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        """Standardize column names to English."""
        col_maps = {
            "em": {
                "日期": "date",
                "股票代码": "symbol",
                "开盘": "open",
                "收盘": "close",
                "最高": "high",
                "最低": "low",
                "成交量": "volume",
                "成交额": "amount",
                "振幅": "amplitude",
                "涨跌幅": "pct_change",
                "涨跌额": "change",
                "换手率": "turnover_rate",
            },
            "sina": {
                "date": "date",
                "open": "open",
                "high": "high",
                "low": "low",
                "close": "close",
                "volume": "volume",
                "amount": "amount",
            },
            "tx": {
                "date": "date",
                "open": "open",
                "close": "close",
                "high": "high",
                "low": "low",
                "volume": "volume",
                "turnover": "turnover",
                "amount": "amount",
            },
        }
        col_map = col_maps.get(source, {})
        df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})

        # Ensure date column is standardized and rows are chronological
        if "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
            df = df.sort_values("date").reset_index(drop=True)

        # Ensure numeric columns
        numeric_cols = ["open", "high", "low", "close", "volume", "amount"]
        for col in numeric_cols:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        return df

    def _generate_kline_summary(self, symbol: str, df: pd.DataFrame, source: str) -> str:
        """Generate human-readable summary for kline data."""
        i18n = get_i18n()
        if df.empty:
            return f"No kline data for {symbol} from {source}"

        latest = df.iloc[-1]
        prev = df.iloc[-2] if len(df) > 1 else latest

        close_val = float(latest.get("close", 0))
        prev_close = float(prev.get("close", 0))
        pct_change = ((close_val - prev_close) / prev_close * 100) if prev_close else 0.0

        return i18n.t(
            "providers.akshare.kline.market_summary",
            ticker=symbol,
            close=close_val,
            pct_change=pct_change,
        )

    def _append_latest_snapshot(
        self,
        df: pd.DataFrame,
        symbol: str,
        req: DataRequest,
    ) -> pd.DataFrame:
        """Append today's real-time bar when daily history lags by one day."""
        if df.empty or "date" not in df.columns:
            return df
        today = datetime.now().strftime("%Y-%m-%d")
        as_of = str(req.params.get("as_of_date") or today)
        if as_of != today or pd.Timestamp(today).weekday() >= 5:
            return df
        last_date = str(df["date"].iloc[-1])
        if today <= last_date:
            return df

        for source in self.snapshot_sources:
            try:
                snapshot_df = self._fetch_snapshot_from_source(source, symbol)
                if snapshot_df is None or snapshot_df.empty:
                    continue
                snapshot = self._extract_snapshot_data(snapshot_df, symbol)
                close = _as_float(snapshot.get("price"))
                volume = _as_float(snapshot.get("volume"))
                if close is None or close <= 0 or not volume or volume <= 0:
                    continue

                row = {
                    "date": today,
                    "open": _as_float(snapshot.get("open")),
                    "high": _as_float(snapshot.get("high")),
                    "low": _as_float(snapshot.get("low")),
                    "close": close,
                    "volume": volume,
                    "amount": _as_float(snapshot.get("amount")),
                }
                turnover = _as_float(snapshot.get("turnover_rate"))
                if turnover is not None:
                    # 快照接口的换手率是百分数，K 线 turnover 统一为比例（新浪口径）。
                    row["turnover"] = turnover / 100

                df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
                df = (
                    df.drop_duplicates(subset=["date"], keep="last")
                    .sort_values("date")
                    .reset_index(drop=True)
                )
                logger.info(
                    "Appended latest %s snapshot bar for %s on %s",
                    source,
                    symbol,
                    today,
                )
                return df
            except Exception as exc:
                logger.warning(
                    "Failed to append latest snapshot for %s from %s: %s",
                    symbol,
                    source,
                    exc,
                )
        return df

    def _df_to_raw_payload(self, df: pd.DataFrame, source: str) -> dict:
        """Convert the full requested window to raw payload without truncation."""
        return {
            "source": source,
            "records": len(df),
            "date_range": {
                "start": df["date"].iloc[0] if "date" in df.columns and not df.empty else None,
                "end": df["date"].iloc[-1] if "date" in df.columns and not df.empty else None,
            },
            "columns": list(df.columns),
            "data": df.to_dict(orient="records") if not df.empty else [],
        }

    # -------------------------------------------------------------------------
    # market_verified_snapshot: Real-time verified snapshot
    # -------------------------------------------------------------------------
    def _fetch_verified_snapshot(self, req: DataRequest) -> list[RawEvidence]:
        """Fetch verified market snapshot from real-time data."""
        symbol = req.ticker
        as_of_date = req.params.get("as_of_date", datetime.now().strftime("%Y-%m-%d"))

        for source in self.snapshot_sources:
            try:
                df = self._fetch_snapshot_from_source(source, symbol)
                if df is not None and not df.empty:
                    snapshot_data = self._extract_snapshot_data(df, symbol)
                    if snapshot_data:
                        if self.enrich_valuation:
                            snapshot_data = self._enrich_snapshot_valuation(
                                snapshot_data, symbol
                            )
                        if self.enrich_company_info:
                            snapshot_data = self._enrich_snapshot_company_info(
                                snapshot_data, symbol
                            )
                        summary = f"Verified snapshot for {symbol} as of {as_of_date}"
                        return [RawEvidence(
                            evidence_type="market_verified_snapshot",
                            provider=self.provider_id,
                            method=f"akshare_{source}_snapshot",
                            params={"as_of_date": as_of_date, "source": source},
                            summary=summary,
                            raw_payload=snapshot_data
                        )]
            except Exception as e:
                logger.warning(f"Snapshot source {source} failed for {symbol}: {e}")
                continue

        raise AKShareDataUnavailableError(f"No snapshot data available for {symbol}")

    def _fetch_snapshot_from_source(self, source: str, symbol: str) -> pd.DataFrame | None:
        """Fetch snapshot from specific source.

        新浪全市场快照接口一次返回约 5000 行，重复调用容易触发限流，这里按数据源
        缓存整张快照表；东方财富改用单票快照接口（编号 push2 子域），不再翻全市场
        分页，并按标的缓存，供指标、K 线补 bar 和 verified snapshot 复用。
        """
        import akshare as ak

        code = symbol.split(".")[0] if "." in symbol else symbol
        if source == "em":
            def _load_em() -> pd.DataFrame:
                return _em_client.fetch_quote(
                    code,
                    impersonate=self.em_impersonate,
                    attempts=self.em_host_attempts,
                    delay=self.em_request_delay,
                )

            quote_df = _cache.cached_source_call(
                "em", f"spot:em:{code}", _cache.SPOT_CACHE_TTL, _load_em
            )
            if quote_df is None or quote_df.empty:
                return None
            return quote_df.copy()
        elif source == "sina":
            market_df = _cache.cached_source_call(
                "sina", "spot:sina", _cache.SPOT_CACHE_TTL, ak.stock_zh_a_spot_sina
            )
            if market_df is None or market_df.empty:
                return None
            market = "sh" if symbol.startswith(("6", "688")) else "sz"
            return market_df[market_df["代码"] == f"{market}{code}"]
        return None

    def _enrich_snapshot_valuation(
        self,
        snapshot_data: dict,
        symbol: str,
    ) -> dict:
        """Merge valuation fields from the EM snapshot when Sina lacks them."""
        required = ("pe_ttm", "pb", "total_market_cap")
        if all(not _is_missing(snapshot_data.get(key)) for key in required):
            return snapshot_data
        try:
            em_df = self._fetch_snapshot_from_source("em", symbol)
            if em_df is None or em_df.empty:
                return snapshot_data
            em_data = self._extract_snapshot_data(em_df, symbol)
        except Exception as exc:  # noqa: BLE001 - snapshot enrichment is best effort
            logger.debug("Failed to enrich snapshot valuation for %s: %s", symbol, exc)
            return snapshot_data
        for key in (
            "name",
            "pe_ttm",
            "pb",
            "total_market_cap",
            "circulating_market_cap",
            "turnover_rate",
            "volume_ratio",
        ):
            if _is_missing(snapshot_data.get(key)) and not _is_missing(em_data.get(key)):
                snapshot_data[key] = em_data[key]
        return snapshot_data

    def _enrich_snapshot_company_info(
        self,
        snapshot_data: dict,
        symbol: str,
    ) -> dict:
        """Add company identity fields (industry, shares, listing date) to snapshot."""
        if not _is_missing(snapshot_data.get("industry")) and not _is_missing(
            snapshot_data.get("total_shares")
        ):
            return snapshot_data
        if _cache.cooldown_remaining("em") > 0:
            logger.debug(
                "Skip company info enrichment for %s: em is cooling down", symbol
            )
            return snapshot_data
        try:
            code = symbol.split(".")[0]

            def _load_info() -> pd.DataFrame:
                return _em_client.fetch_company_info(
                    code,
                    impersonate=self.em_impersonate,
                    attempts=self.em_host_attempts,
                    delay=self.em_request_delay,
                )

            df = _cache.cached_source_call(
                "em", f"info:em:{code}", _cache.KLINE_CACHE_TTL, _load_info
            )
            if df is None or df.empty:
                return snapshot_data
            info = dict(zip(df["item"].astype(str), df["value"]))
        except Exception as exc:  # noqa: BLE001 - company info is best effort
            logger.debug("Failed to enrich company info for %s: %s", symbol, exc)
            return snapshot_data
        mapping = {
            "行业": "industry",
            "总股本": "total_shares",
            "流通股": "circulating_shares",
            "上市时间": "listing_date",
            "股票简称": "name",
        }
        for source_key, target_key in mapping.items():
            current = snapshot_data.get(target_key)
            value = info.get(source_key)
            if _is_missing(current) and not _is_missing(value):
                if target_key == "listing_date":
                    value = _format_yyyymmdd(value)
                snapshot_data[target_key] = value
        return snapshot_data

    def _extract_snapshot_data(self, df: pd.DataFrame, symbol: str) -> dict:
        """Extract snapshot data from DataFrame."""
        if df.empty:
            return {}

        row = df.iloc[0]
        data = {}

        # 快照字段统一映射为英文（新浪原始列为中文列名，东财快照已直接返回英文列）。
        col_map = {
            "symbol": "symbol",
            "name": "name",
            "price": "price",
            "pct_change": "pct_change",
            "change": "change",
            "volume": "volume",
            "amount": "amount",
            "amplitude": "amplitude",
            "high": "high",
            "low": "low",
            "open": "open",
            "prev_close": "prev_close",
            "volume_ratio": "volume_ratio",
            "turnover_rate": "turnover_rate",
            "pe_ttm": "pe_ttm",
            "pb": "pb",
            "total_market_cap": "total_market_cap",
            "circulating_market_cap": "circulating_market_cap",
            "代码": "symbol",
            "名称": "name",
            "最新价": "price",
            "涨跌幅": "pct_change",
            "涨跌额": "change",
            "成交量": "volume",
            "成交额": "amount",
            "振幅": "amplitude",
            "最高": "high",
            "最低": "low",
            "今开": "open",
            "昨收": "prev_close",
            "量比": "volume_ratio",
            "换手率": "turnover_rate",
            "市盈率-动态": "pe_ttm",
            "市净率": "pb",
            "总市值": "total_market_cap",
            "流通市值": "circulating_market_cap",
        }

        for source_key, en in col_map.items():
            if source_key in row.index and en not in data:
                data[en] = row[source_key]

        data["symbol"] = symbol
        return data


AKShareKlineProvider = AKShareKlineProvider