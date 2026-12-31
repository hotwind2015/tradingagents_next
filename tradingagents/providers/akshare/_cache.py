"""AKShare 行情请求的进程级缓存与数据源冷却。

同一进程内，技术指标、K 线和快照三个 provider 会各自请求东方财富 / 新浪的
全市场行情接口。一次 run 里重复下载全市场快照（约 5000 行）容易触发 IP 级
限流，而东方财富在限流后会持续失败，并提示等待 5-40 分钟、期间不要重复调用。

本模块提供两层保护：

1. 短期 TTL 缓存：全市场快照、单标的历史 K 线在 TTL 内只请求一次，供指标、
   K 线和快照复用；
2. 数据源冷却：某个源被限流或网络失败后，在冷却期内直接跳过，避免重复调用
   延长限流时间。

缓存与冷却都是进程级运行时状态，不写入 run 目录，也不改变证据落盘行为：调用
方要么拿到缓存值，要么拿到原始异常或 ``AKShareSourceCooldownError``。
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any, TypeVar

from tradingagents.providers.akshare._common import (
    AKShareNetworkError,
    AKShareRateLimitError,
    classify_akshare_error,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")

# 全市场快照变化快，但一次 run 内的多次复用只需覆盖证据采集窗口。
SPOT_CACHE_TTL = 120.0
# 日线历史在一天内基本不变，可复用更久。
KLINE_CACHE_TTL = 300.0
# 东方财富提示首次限流约 5 分钟恢复。
RATE_LIMIT_COOLDOWN = 300.0
# 普通网络 / 解析失败（如新浪返回反爬页面）短暂冷却即可。
FAILURE_COOLDOWN = 60.0

_MAX_CACHE_ENTRIES = 256

_lock = threading.RLock()
_cache: dict[str, tuple[float, Any]] = {}
_cooldown: dict[str, tuple[float, str]] = {}


class AKShareSourceCooldownError(AKShareRateLimitError):
    """数据源处于冷却期时抛出，调用方应直接尝试下一个源。"""


def reset_cache() -> None:
    """清空缓存与冷却状态（测试和手动诊断使用）。"""
    with _lock:
        _cache.clear()
        _cooldown.clear()


def cooldown_remaining(source: str) -> float:
    """返回数据源剩余冷却秒数，未冷却时返回 0。"""
    now = time.monotonic()
    with _lock:
        entry = _cooldown.get(source)
        if entry is None:
            return 0.0
        if entry[0] <= now:
            _cooldown.pop(source, None)
            return 0.0
        return entry[0] - now


def cooldown_reason(source: str) -> str:
    """返回数据源冷却原因，未冷却时返回空字符串。"""
    with _lock:
        entry = _cooldown.get(source)
        return entry[1] if entry else ""


def mark_source_failure(source: str, error: BaseException) -> float:
    """按错误类型为数据源设置冷却，返回冷却秒数（0 表示不冷却）。"""
    seconds = _cooldown_seconds(error)
    if seconds <= 0:
        return 0.0
    reason = f"{type(error).__name__}: {error}"[:300]
    with _lock:
        _cooldown[source] = (time.monotonic() + seconds, reason)
    logger.warning(
        "AKShare source %s cooling down for %.0fs after failure: %s",
        source,
        seconds,
        reason,
    )
    return seconds


def cached_source_call(
    source: str,
    cache_key: str,
    ttl: float,
    factory: Callable[[], T],
) -> T:
    """在冷却检查与 TTL 缓存保护下执行一次数据源调用。"""
    remaining = cooldown_remaining(source)
    if remaining > 0:
        raise AKShareSourceCooldownError(
            f"{source} is cooling down for another {remaining:.0f}s "
            f"after: {cooldown_reason(source)}"
        )

    now = time.monotonic()
    with _lock:
        entry = _cache.get(cache_key)
        if entry is not None and entry[0] > now:
            return entry[1]

    try:
        value = factory()
    except Exception as exc:
        mark_source_failure(source, exc)
        raise

    with _lock:
        now = time.monotonic()
        _cache[cache_key] = (now + ttl, value)
        if len(_cache) > _MAX_CACHE_ENTRIES:
            _prune_locked(now)
    return value


def _prune_locked(now: float) -> None:
    expired = [key for key, entry in _cache.items() if entry[0] <= now]
    for key in expired:
        _cache.pop(key, None)


def _cooldown_seconds(error: BaseException) -> float:
    if isinstance(error, AKShareRateLimitError):
        return RATE_LIMIT_COOLDOWN
    if isinstance(error, AKShareNetworkError):
        return FAILURE_COOLDOWN
    error_type = classify_akshare_error(error)
    if issubclass(error_type, AKShareRateLimitError):
        return RATE_LIMIT_COOLDOWN
    if issubclass(error_type, AKShareNetworkError):
        return FAILURE_COOLDOWN
    return 0.0
