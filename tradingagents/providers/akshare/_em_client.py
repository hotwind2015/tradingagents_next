"""东方财富行情接口直连客户端。

akshare 内部用普通 requests 直连东财主域，没有浏览器 TLS 指纹，也不会先访问行情页
获取 Cookie；单票快照还要翻全市场分页，很容易触发东财 push2 系列的 IP 限流。
本模块参考 ``qlib-example/test_em_cffi.py`` 的做法，提供一个独立的东财直连客户端：

- 使用 curl_cffi Session 模拟 Chrome 浏览器指纹；
- 进程内只预热一次（访问行情页获取服务端下发的基础 Cookie），K 线、快照、
  公司信息和新闻等所有东财调用共享同一个会话；
- 请求带 JSONP 回调 ``cb`` 和毫秒时间戳 ``_``，按编号子域随机轮换，失败或
  空响应时换子域重试；
- 两次请求之间加入随机短延时，降低触发限流的概率；
- 成交量统一换算为“股”（东财原始单位为“手”）。

异常沿用 ``tradingagents.providers.akshare._common`` 的 AKShare 异常类型，
以便 ``_cache`` 的冷却逻辑继续生效。
"""

from __future__ import annotations

import json
import logging
import random
import threading
import time
from typing import Any

import pandas as pd
from curl_cffi import requests as curl_requests

from tradingagents.providers.akshare._common import (
    AKShareDataUnavailableError,
    AKShareNetworkError,
    AKShareRateLimitError,
)

logger = logging.getLogger(__name__)

# =============================================================================
# Defaults & constants
# =============================================================================

DEFAULT_IMPERSONATE = "chrome"
DEFAULT_HOST_ATTEMPTS = 3
# 两次东财请求之间的基准间隔（实际等待为 0.5x~1.2x）
DEFAULT_REQUEST_DELAY = 1.0
DEFAULT_TIMEOUT = 15.0

# 与示例脚本一致的东财 ut 令牌
_UT = "fa5fd1943c7b386f172d6893dbfba10b"

KLINE_HOSTS = ("https://{n}.push2his.eastmoney.com",)
QUOTE_HOSTS = ("https://{n}.push2.eastmoney.com",)

_WARMUP_URL = "https://quote.eastmoney.com/sh600519.html"
_COMMON_HEADERS = {
    "Accept": "*/*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://quote.eastmoney.com/",
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-site",
}
_WARMUP_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
}

_PERIOD_KLT = {"daily": "101", "weekly": "102", "monthly": "103"}
_ADJUST_FQT = {"": "0", "qfq": "1", "hfq": "2"}

# 单票接口 /api/qt/stock/get 的字段编号与全市场 clist 接口不同
_QUOTE_FIELDS = (
    "f43,f44,f45,f46,f47,f48,f50,f57,f58,f60,f116,f117,f162,f167,f168,f169,f170,f171"
)
_INFO_FIELDS = "f57,f58,f84,f85,f127,f116,f117,f189,f43"
_INFO_ITEM_MAP = {
    "f57": "股票代码",
    "f58": "股票简称",
    "f84": "总股本",
    "f85": "流通股",
    "f127": "行业",
    "f116": "总市值",
    "f117": "流通市值",
    "f189": "上市时间",
    "f43": "最新价",
}

# =============================================================================
# Shared session & warmup
# =============================================================================

_state_lock = threading.RLock()
_request_lock = threading.Lock()
_pace_lock = threading.Lock()
_session: curl_requests.Session | None = None
_session_impersonate: str | None = None
_warmed = False
_last_request_at = 0.0


def reset_client() -> None:
    """关闭并重置共享会话（测试和手动诊断使用）。"""
    global _session, _session_impersonate, _warmed, _last_request_at
    with _state_lock:
        if _session is not None:
            try:
                _session.close()
            except Exception:  # noqa: BLE001 - best effort
                pass
        _session = None
        _session_impersonate = None
        _warmed = False
        _last_request_at = 0.0


def _get_session(impersonate: str) -> curl_requests.Session:
    """返回共享会话；首次调用时预热一次以获取服务端下发的追踪 Cookie。"""
    global _session, _session_impersonate, _warmed
    with _state_lock:
        if _session is None or _session_impersonate != impersonate:
            if _session is not None:
                try:
                    _session.close()
                except Exception:  # noqa: BLE001 - best effort
                    pass
            _session = curl_requests.Session(impersonate=impersonate)
            _session_impersonate = impersonate
            _warmed = False
        if not _warmed:
            _warmed = True
            try:
                _session.get(_WARMUP_URL, headers=_WARMUP_HEADERS, timeout=10)
            except Exception as exc:  # noqa: BLE001 - 预热失败不阻断取数
                logger.warning("Eastmoney warmup failed: %s", exc)
        return _session


def _pace(delay: float) -> None:
    """按基准间隔在两次请求之间等待一段随机时长。"""
    global _last_request_at
    if delay <= 0:
        return
    with _pace_lock:
        interval = random.uniform(0.5, 1.2) * delay
        wait = interval - (time.monotonic() - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        _last_request_at = time.monotonic()


def _http_get(
    url: str,
    params: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
    impersonate: str,
    delay: float,
):
    """经共享会话发送一次 GET 请求（串行保护共享 Session）。"""
    _pace(delay)
    session = _get_session(impersonate)
    with _request_lock:
        return session.get(url, params=params, headers=headers, timeout=timeout)


# =============================================================================
# JSON / JSONP helpers
# =============================================================================

def _with_jsonp(params: dict[str, Any]) -> dict[str, Any]:
    """复制参数并补充随机 JSONP 回调与毫秒时间戳。"""
    ts = int(time.time() * 1000)
    query = dict(params)
    query["cb"] = f"jQuery3510{random.randint(10**12, 10**13 - 1)}_{ts}"
    query["_"] = str(ts)
    return query


def _parse_jsonp(text: str) -> Any:
    """解析 JSON 或 JSONP 响应体。"""
    text = text.strip()
    if text.startswith("{"):
        return json.loads(text)
    left, right = text.find("("), text.rfind(")")
    if left == -1 or right <= left:
        raise ValueError(f"非 JSON/JSONP 响应: {text[:150]}")
    return json.loads(text[left + 1 : right])


def _decode_body(response: Any) -> str:
    return response.content.decode("utf-8", errors="replace")


def get_json(
    url: str,
    params: dict[str, Any],
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
    impersonate: str = DEFAULT_IMPERSONATE,
    attempts: int = DEFAULT_HOST_ATTEMPTS,
    delay: float = DEFAULT_REQUEST_DELAY,
) -> Any:
    """请求单个东财 URL 并解析 JSON/JSONP 响应（新闻搜索等使用）。"""
    query = _with_jsonp(params)
    request_headers = {**_COMMON_HEADERS, **(headers or {})}
    attempts = max(1, int(attempts))
    last_error: BaseException | None = None
    for _ in range(attempts):
        try:
            response = _http_get(
                url, query, request_headers, timeout, impersonate, delay
            )
        except Exception as exc:  # noqa: BLE001 - 重试后统一归类
            last_error = exc
            continue
        status = response.status_code
        if status in (403, 429):
            last_error = AKShareRateLimitError(
                f"东方财富接口返回 HTTP {status}: {url}"
            )
            continue
        if status >= 400:
            last_error = AKShareNetworkError(
                f"东方财富接口返回 HTTP {status}: {url}"
            )
            continue
        try:
            return _parse_jsonp(_decode_body(response))
        except Exception as exc:  # noqa: BLE001 - 反爬页面等非 JSON 响应
            last_error = exc
            continue
    if isinstance(last_error, (AKShareRateLimitError, AKShareNetworkError)):
        raise last_error
    raise AKShareNetworkError(f"东方财富请求失败: {last_error}") from last_error


def _em_get_json(
    path: str,
    params: dict[str, Any],
    hosts: tuple[str, ...],
    *,
    referer: str = "https://quote.eastmoney.com/",
    timeout: float = DEFAULT_TIMEOUT,
    impersonate: str = DEFAULT_IMPERSONATE,
    attempts: int = DEFAULT_HOST_ATTEMPTS,
    delay: float = DEFAULT_REQUEST_DELAY,
) -> dict[str, Any]:
    """按编号子域轮换请求东财接口，失败或空响应时换子域重试。"""
    query = _with_jsonp(params)
    headers = {**_COMMON_HEADERS, "Referer": referer}
    attempts = max(1, int(attempts))
    last_error: BaseException | None = None
    saw_rate_limit = False
    for _ in range(attempts):
        host = random.choice(hosts).format(n=random.randint(1, 99))
        url = host + path
        try:
            response = _http_get(url, query, headers, timeout, impersonate, delay)
        except Exception as exc:  # noqa: BLE001 - 换子域重试
            last_error = exc
            continue
        status = response.status_code
        if status in (403, 429):
            saw_rate_limit = True
            last_error = AKShareRateLimitError(
                f"东方财富接口返回 HTTP {status}: {url}"
            )
            continue
        if status >= 400:
            last_error = AKShareNetworkError(
                f"东方财富接口返回 HTTP {status}: {url}"
            )
            continue
        try:
            payload = _parse_jsonp(_decode_body(response))
        except Exception as exc:  # noqa: BLE001 - 反爬页面等非 JSON 响应
            last_error = exc
            continue
        if isinstance(payload, dict) and payload.get("data"):
            return payload
        last_error = AKShareDataUnavailableError(f"东方财富返回空数据: {url}")
    if saw_rate_limit:
        raise AKShareRateLimitError(
            f"东方财富接口限流（HTTP 403/429），已尝试 {attempts} 个编号子域"
        ) from last_error
    if isinstance(last_error, AKShareDataUnavailableError):
        raise last_error
    if isinstance(last_error, (AKShareRateLimitError, AKShareNetworkError)):
        raise last_error
    raise AKShareNetworkError(f"东方财富请求失败: {last_error}") from last_error


# =============================================================================
# Symbol / value helpers
# =============================================================================

def _normalize_code(symbol: str) -> str:
    return symbol.split(".")[0] if "." in symbol else symbol


def _market_code(code: str) -> int:
    # 与 akshare 保持一致：沪市（6 开头）为 1，其余为 0
    return 1 if code.startswith("6") else 0


def _to_number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text or text in ("-", "--"):
            return None
        try:
            number = float(text)
        except ValueError:
            return None
        return None if pd.isna(number) else number
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(number) else number


def _lots_to_shares(value: Any) -> float | None:
    number = _to_number(value)
    return number * 100 if number is not None else None


# =============================================================================
# Public fetch helpers
# =============================================================================

def fetch_kline(
    symbol: str,
    period: str = "daily",
    start_date: str = "19700101",
    end_date: str = "20500101",
    adjust: str = "",
    *,
    impersonate: str = DEFAULT_IMPERSONATE,
    attempts: int = DEFAULT_HOST_ATTEMPTS,
    delay: float = DEFAULT_REQUEST_DELAY,
    timeout: float = DEFAULT_TIMEOUT,
) -> pd.DataFrame:
    """获取东财历史 K 线，返回与新浪 K 线证据一致的标准英文列。

    列名与新浪 ``stock_zh_a_hist_sina`` 对齐：date/open/high/low/close/volume/
    amount/turnover；成交量由东财原始单位“手”换算为“股”，换手率由百分数换算为
    比例（与新浪 turnover = volume / outstanding_share 口径一致）。
    """
    code = _normalize_code(symbol)
    if period not in _PERIOD_KLT:
        raise AKShareDataUnavailableError(f"不支持的 K 线周期: {period}")
    if adjust not in _ADJUST_FQT:
        raise AKShareDataUnavailableError(f"不支持的复权方式: {adjust}")
    params = {
        "secid": f"{_market_code(code)}.{code}",
        "ut": _UT,
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        "klt": _PERIOD_KLT[period],
        "fqt": _ADJUST_FQT[adjust],
        "beg": start_date,
        "end": end_date,
    }
    payload = _em_get_json(
        "/api/qt/stock/kline/get",
        params,
        KLINE_HOSTS,
        timeout=timeout,
        impersonate=impersonate,
        attempts=attempts,
        delay=delay,
    )
    klines = (payload.get("data") or {}).get("klines") or []
    rows: list[dict[str, Any]] = []
    for item in klines:
        parts = str(item).split(",")
        if len(parts) < 11:
            continue
        rows.append(
            {
                "date": parts[0],
                "open": parts[1],
                "close": parts[2],
                "high": parts[3],
                "low": parts[4],
                "volume": parts[5],
                "amount": parts[6],
                "turnover": parts[10],
            }
        )
    if not rows:
        raise AKShareDataUnavailableError(f"东方财富 K 线无数据: {code}")
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
    for column in (
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "turnover",
    ):
        df[column] = pd.to_numeric(df[column], errors="coerce")
    df["volume"] = df["volume"] * 100
    df["turnover"] = df["turnover"] / 100
    return df[
        [
            "date",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
            "turnover",
        ]
    ]


def fetch_quote(
    symbol: str,
    *,
    impersonate: str = DEFAULT_IMPERSONATE,
    attempts: int = DEFAULT_HOST_ATTEMPTS,
    delay: float = DEFAULT_REQUEST_DELAY,
    timeout: float = DEFAULT_TIMEOUT,
) -> pd.DataFrame:
    """获取单票实时快照（编号 push2 子域），返回与新浪快照证据一致的英文字段。

    字段名与新浪快照 ``market_verified_snapshot`` 结构对齐，成交量已由东财原始
    单位“手”换算为“股”。
    """
    code = _normalize_code(symbol)
    params = {
        "secid": f"{_market_code(code)}.{code}",
        "ut": _UT,
        "fltt": "2",
        "invt": "2",
        "fields": _QUOTE_FIELDS,
    }
    payload = _em_get_json(
        "/api/qt/stock/get",
        params,
        QUOTE_HOSTS,
        timeout=timeout,
        impersonate=impersonate,
        attempts=attempts,
        delay=delay,
    )
    data = payload.get("data") or {}
    if not data:
        raise AKShareDataUnavailableError(f"东方财富快照无数据: {code}")
    row = {
        "symbol": code,
        "name": data.get("f58"),
        "price": _to_number(data.get("f43")),
        "pct_change": _to_number(data.get("f170")),
        "change": _to_number(data.get("f169")),
        "volume": _lots_to_shares(data.get("f47")),
        "amount": _to_number(data.get("f48")),
        "high": _to_number(data.get("f44")),
        "low": _to_number(data.get("f45")),
        "open": _to_number(data.get("f46")),
        "prev_close": _to_number(data.get("f60")),
        "volume_ratio": _to_number(data.get("f50")),
        "turnover_rate": _to_number(data.get("f168")),
        "pe_ttm": _to_number(data.get("f162")),
        "pb": _to_number(data.get("f167")),
        "total_market_cap": _to_number(data.get("f116")),
        "circulating_market_cap": _to_number(data.get("f117")),
    }
    return pd.DataFrame([row])


def fetch_company_info(
    symbol: str,
    *,
    impersonate: str = DEFAULT_IMPERSONATE,
    attempts: int = DEFAULT_HOST_ATTEMPTS,
    delay: float = DEFAULT_REQUEST_DELAY,
    timeout: float = DEFAULT_TIMEOUT,
) -> pd.DataFrame:
    """获取个股基本信息，返回与 ``ak.stock_individual_info_em`` 同构的 item/value 表。"""
    code = _normalize_code(symbol)
    params = {
        "secid": f"{_market_code(code)}.{code}",
        "fltt": "2",
        "invt": "2",
        "fields": _INFO_FIELDS,
    }
    payload = _em_get_json(
        "/api/qt/stock/get",
        params,
        QUOTE_HOSTS,
        timeout=timeout,
        impersonate=impersonate,
        attempts=attempts,
        delay=delay,
    )
    data = payload.get("data") or {}
    rows: list[dict[str, Any]] = []
    for field, item in _INFO_ITEM_MAP.items():
        value = data.get(field)
        if value is None:
            continue
        if isinstance(value, str) and value.strip() in ("", "-", "--"):
            continue
        rows.append({"item": item, "value": value})
    if not rows:
        raise AKShareDataUnavailableError(f"东方财富公司信息无数据: {code}")
    return pd.DataFrame(rows)
