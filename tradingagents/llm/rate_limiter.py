"""同步 RPM 限流器与 provider 无关的有界重试。"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections import deque
from typing import Any, Optional

from pydantic import Field

from tradingagents.utils import get_i18n

logger = logging.getLogger("tradingagents.llm")


def message_tokens(owner: Any, messages: Any) -> int:
    """优先使用 LangChain 模型自带的 token 计数，失败时按字符估算。"""
    getter = getattr(owner, "get_num_tokens_from_messages", None)
    if callable(getter):
        try:
            return int(getter(messages))
        except Exception:
            pass
    if not isinstance(messages, (list, tuple)):
        messages = [messages]
    total = 0
    for message in messages:
        content = getattr(message, "content", message)
        total += max(1, len(str(content or "")) // 4)
    return total


class RPMLimiter:
    """进程内 RPM/TPM 限流器。"""

    def __init__(self, rpm: int = 30, tpm: int | None = None):
        if rpm <= 0:
            raise ValueError(get_i18n().t("llm.rpm_positive"))
        if tpm is not None and tpm <= 0:
            tpm = None
        self.rpm = rpm
        self.tpm = tpm
        self.interval = 60.0 / rpm
        self._lock = threading.Lock()
        self._last_time = -float("inf")
        self._token_events: deque[tuple[float, int]] = deque()

    def _prune(self, now: float) -> None:
        while self._token_events and now - self._token_events[0][0] >= 60.0:
            self._token_events.popleft()

    def _used_tokens(self) -> int:
        return sum(tokens for _, tokens in self._token_events)

    def wait(self, tokens: int = 0) -> None:
        """阻塞直到 RPM 和 TPM 都允许发送。"""
        with self._lock:
            now = time.monotonic()
            wait_time = self.interval - (now - self._last_time)
            if wait_time > 0:
                time.sleep(wait_time)

            if self.tpm and tokens > 0:
                if tokens > self.tpm:
                    logger.warning(
                        get_i18n().t(
                            "llm.tpm_window_wait",
                            tokens=tokens,
                            tpm=self.tpm,
                        )
                    )
                tokens = min(tokens, self.tpm)
                while True:
                    now = time.monotonic()
                    self._prune(now)
                    if self._used_tokens() + tokens <= self.tpm:
                        self._token_events.append((now, tokens))
                        break
                    oldest = self._token_events[0][0]
                    time.sleep(max(0.01, 60.0 - (now - oldest) + 0.01))

            self._last_time = time.monotonic()

    def try_acquire(self, tokens: int = 0) -> bool:
        """非阻塞尝试获取 RPM/TPM 令牌。"""
        with self._lock:
            now = time.monotonic()
            if now - self._last_time < self.interval:
                return False
            if self.tpm and tokens > 0:
                tokens = min(tokens, self.tpm)
                self._prune(now)
                if self._used_tokens() + tokens > self.tpm:
                    return False
                self._token_events.append((now, tokens))
            self._last_time = now
            return True


# 进程内共享。key 默认使用 provider id，避免不同厂商共用同一个 RPM 配额。
_limiters: dict[str, RPMLimiter] = {}
_limiter_lock = threading.Lock()


def get_limiter(
    key: str = "default",
    rpm: int = 30,
    tpm: int | None = None,
) -> RPMLimiter:
    """获取某个 key 对应的全局限流器。"""
    with _limiter_lock:
        limiter = _limiters.get(key)
        if limiter is None:
            limiter = RPMLimiter(rpm, tpm)
            _limiters[key] = limiter
        else:
            if limiter.rpm != rpm:
                logger.warning(
                    get_i18n().t(
                        "llm.limiter_rpm_exists",
                        limiter_key=key,
                        existing=limiter.rpm,
                        requested=rpm,
                    )
                )
            if tpm is not None:
                with limiter._lock:
                    if limiter.tpm is None:
                        limiter.tpm = tpm
                    elif limiter.tpm != tpm:
                        logger.warning(
                            get_i18n().t(
                                "llm.limiter_tpm_exists",
                                limiter_key=key,
                                existing=limiter.tpm,
                                requested=tpm,
                            )
                        )
        return limiter


def get_global_limiter(rpm: int = 35) -> RPMLimiter:
    """兼容旧入口：返回默认 key 的限流器。"""
    return get_limiter("global", rpm)


def set_global_rpm(rpm: int) -> None:
    """运行时调整默认 key 的 RPM（需加锁重建）。"""
    with _limiter_lock:
        old = _limiters.get("global")
        _limiters["global"] = RPMLimiter(rpm, old.tpm if old else None)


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
    rate_limit_tpm: int | None = Field(default=None, gt=0)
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
    if owner.rate_limit_tpm:
        limiter = get_limiter(
            owner.rate_limit_key,
            owner.rate_limit_rpm,
            owner.rate_limit_tpm,
        )
        request_tokens = message_tokens(owner, messages)
    else:
        limiter = get_limiter(owner.rate_limit_key, owner.rate_limit_rpm)
        request_tokens = 0
    for attempt in range(owner.rate_limit_retries + 1):
        if request_tokens:
            limiter.wait(request_tokens)
        else:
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
                get_i18n().t(
                    "llm.owner_rate_limited_retry",
                    owner=owner.__class__.__name__,
                    wait=wait_time,
                    attempt=attempt + 1,
                    total=owner.rate_limit_retries,
                    error=exc,
                )
            )
            time.sleep(wait_time)

    raise RuntimeError("LLM retry loop exited unexpectedly")


async def _agenerate_with_retry(
    owner, fn, messages, *, stop=None, run_manager=None, **kwargs
):
    if owner.rate_limit_tpm:
        limiter = get_limiter(
            owner.rate_limit_key,
            owner.rate_limit_rpm,
            owner.rate_limit_tpm,
        )
        request_tokens = message_tokens(owner, messages)
    else:
        limiter = get_limiter(owner.rate_limit_key, owner.rate_limit_rpm)
        request_tokens = 0
    for attempt in range(owner.rate_limit_retries + 1):
        if request_tokens:
            await asyncio.to_thread(limiter.wait, request_tokens)
        else:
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
                get_i18n().t(
                    "llm.owner_async_rate_limited_retry",
                    owner=owner.__class__.__name__,
                    wait=wait_time,
                    attempt=attempt + 1,
                    total=owner.rate_limit_retries,
                    error=exc,
                )
            )
            await asyncio.sleep(wait_time)

    raise RuntimeError("Async LLM retry loop exited unexpectedly")
