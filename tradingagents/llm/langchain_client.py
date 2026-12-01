"""对接 LangChain ChatOpenAI 的共享限流与有界重试。"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from langchain_openai import ChatOpenAI
from pydantic import Field

from tradingagents.llm.rate_limiter import (
    get_global_limiter,
    is_retryable_llm_error,
)

logger = logging.getLogger("tradingagents.llm")


class RateLimitedChatOpenAI(ChatOpenAI):
    """为 LangChain 同步/异步请求复用进程内 RPM 限流器。"""

    rate_limit_rpm: int = Field(default=30, gt=0)
    rate_limit_retries: int = Field(default=5, ge=0)
    rate_limit_retry_delay: float = Field(default=30.0, ge=0)

    def _generate(
        self,
        messages,
        stop: list[str] | None = None,
        run_manager=None,
        **kwargs: Any,
    ):
        limiter = get_global_limiter(self.rate_limit_rpm)
        for attempt in range(self.rate_limit_retries + 1):
            limiter.wait()
            try:
                return super()._generate(
                    messages,
                    stop=stop,
                    run_manager=run_manager,
                    **kwargs,
                )
            except Exception as exc:
                if not is_retryable_llm_error(exc) or attempt >= self.rate_limit_retries:
                    raise
                wait_time = self.rate_limit_retry_delay * (2**attempt)
                logger.warning(
                    "LangChain LLM request rate-limited; retrying in %.0fs "
                    "(attempt %d/%d): %s",
                    wait_time,
                    attempt + 1,
                    self.rate_limit_retries,
                    exc,
                )
                time.sleep(wait_time)

        raise RuntimeError("LLM retry loop exited unexpectedly")

    async def _agenerate(
        self,
        messages,
        stop: list[str] | None = None,
        run_manager=None,
        **kwargs: Any,
    ):
        limiter = get_global_limiter(self.rate_limit_rpm)
        for attempt in range(self.rate_limit_retries + 1):
            await asyncio.to_thread(limiter.wait)
            try:
                return await super()._agenerate(
                    messages,
                    stop=stop,
                    run_manager=run_manager,
                    **kwargs,
                )
            except Exception as exc:
                if not is_retryable_llm_error(exc) or attempt >= self.rate_limit_retries:
                    raise
                wait_time = self.rate_limit_retry_delay * (2**attempt)
                logger.warning(
                    "Async LangChain LLM request rate-limited; retrying in %.0fs "
                    "(attempt %d/%d): %s",
                    wait_time,
                    attempt + 1,
                    self.rate_limit_retries,
                    exc,
                )
                await asyncio.sleep(wait_time)

        raise RuntimeError("Async LLM retry loop exited unexpectedly")
