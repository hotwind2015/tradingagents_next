"""同步 RPM 限流器与 provider 无关的有界重试。"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Any, Optional

from pydantic import Field

logger = logging.getLogger("tradingagents.llm")


class RPMLimiter:
    """固定间隔 RPM 限流器（简化版令牌桶）。"""

    def __init__(self, rpm: int = 30):
        if rpm <= 0:
            raise ValueError("rpm 必须 > 0")
        self.rpm = rpm
        self.interval = 60.0 / rpm
        self._lock = threading.Lock()
        self._last_time = 0.0

    def wait(self) -> None:
        """阻塞直到可发送请求。"""
        with self._lock:
            now = time.monotonic()
            wait_time = self.interval - (now - self._last_time)
            if wait_time > 0:
                time.sleep(wait_time)
            self._last_time = time.monotonic()

    def try_acquire(self) -> bool:
        """非阻塞尝试获取令牌。"""
        with self._lock:
            now = time.monotonic()
            if now - self._last_time >= self.interval:
                self._last_time = now
                return True
            return False


# 进程内共享。key 默认使用 provider id，避免不同厂商共用同一个 RPM 配额。
_limiters: dict[str, RPMLimiter] = {}
_limiter_lock = threading.Lock()


def get_limiter(key: str = "default", rpm: int = 30) -> RPMLimiter:
    """获取某个 key 对应的全局限流器。"""
    with _limiter_lock:
        limiter = _limiters.get(key)
        if limiter is None:
            limiter = RPMLimiter(rpm)
            _limiters[key] = limiter
        elif limiter.rpm != rpm:
            logger.warning(
                "Rate limiter %r already exists with rpm=%s; ignoring rpm=%s",
                key,
                limiter.rpm,
                rpm,
            )
        return limiter


def get_global_limiter(rpm: int = 35) -> RPMLimiter:
    """兼容旧入口：返回默认 key 的限流器。"""
    return get_limiter("global", rpm)


def set_global_rpm(rpm: int) -> None:
    """运行时调整默认 key 的 RPM（需加锁重建）。"""
    with _limiter_lock:
        _limiters["global"] = RPMLimiter(rpm)


def is_retryable_llm_error(error: Exception) -> bool:
    """Return whether an LLM request error is eligible for a bounded retry."""
    status_code = getattr(error, "status_code", None)
    if status_code is None:
        response = getattr(error, "response", None)
        status_code = getattr(response, "status_code", None)
    if status_code in {429, 502, 503, 504}:
        return True

    error_str = str(error)
    return (
        "429" in error_str
        or "RateLimit" in error_str
        or "rate_limit" in error_str.lower()
        or "503" in error_str
        or "502" in error_str
        or "504" in error_str
    )


class RateLimitMixin:
    """给任意 LangChain ChatModel 子类复用限流与有界重试。

    使用时放在 provider ChatModel 之前，例如::

        class RateLimitedChatOpenAI(RateLimitMixin, ChatOpenAI):
            ...
    """

    rate_limit_key: str = "default"
    rate_limit_rpm: int = Field(default=30, gt=0)
    rate_limit_retries: int = Field(default=5, ge=0)
    rate_limit_retry_delay: float = Field(default=30.0, ge=0)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs: Any):
        return _generate_with_retry(
            self,
            super()._generate,
            messages,
            stop=stop,
            run_manager=run_manager,
            **kwargs,
        )

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs: Any):
        return await _agenerate_with_retry(
            self,
            super()._agenerate,
            messages,
            stop=stop,
            run_manager=run_manager,
            **kwargs,
        )


def _generate_with_retry(owner, fn, messages, *, stop=None, run_manager=None, **kwargs):
    limiter = get_limiter(owner.rate_limit_key, owner.rate_limit_rpm)
    for attempt in range(owner.rate_limit_retries + 1):
        limiter.wait()
        try:
            return fn(
                messages,
                stop=stop,
                run_manager=run_manager,
                **kwargs,
            )
        except Exception as exc:
            if not is_retryable_llm_error(exc) or attempt >= owner.rate_limit_retries:
                raise
            wait_time = owner.rate_limit_retry_delay * (2**attempt)
            logger.warning(
                "%s LLM request rate-limited; retrying in %.0fs (attempt %d/%d): %s",
                owner.__class__.__name__,
                wait_time,
                attempt + 1,
                owner.rate_limit_retries,
                exc,
            )
            time.sleep(wait_time)

    raise RuntimeError("LLM retry loop exited unexpectedly")


async def _agenerate_with_retry(
    owner, fn, messages, *, stop=None, run_manager=None, **kwargs
):
    limiter = get_limiter(owner.rate_limit_key, owner.rate_limit_rpm)
    for attempt in range(owner.rate_limit_retries + 1):
        await asyncio.to_thread(limiter.wait)
        try:
            return await fn(
                messages,
                stop=stop,
                run_manager=run_manager,
                **kwargs,
            )
        except Exception as exc:
            if not is_retryable_llm_error(exc) or attempt >= owner.rate_limit_retries:
                raise
            wait_time = owner.rate_limit_retry_delay * (2**attempt)
            logger.warning(
                "%s async LLM request rate-limited; retrying in %.0fs "
                "(attempt %d/%d): %s",
                owner.__class__.__name__,
                wait_time,
                attempt + 1,
                owner.rate_limit_retries,
                exc,
            )
            await asyncio.sleep(wait_time)

    raise RuntimeError("Async LLM retry loop exited unexpectedly")
