"""对接 LangChain ChatOpenAI 的共享限流与有界重试。"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_openai import ChatOpenAI
from pydantic import Field

from tradingagents.utils import get_i18n

from tradingagents.llm.rate_limiter import (
    message_tokens,
    get_limiter,
    is_retryable_llm_error,
)

logger = logging.getLogger("tradingagents.llm")


class RateLimitedChatOpenAI(ChatOpenAI):
    """为 LangChain 同步/异步请求复用进程内 RPM 限流器。

    ``rate_limit_key`` 默认按 provider 区分，避免不同厂商共用同一个
    RPM 配额。旧的默认 kv 键是 ``global``。
    """

    rate_limit_key: str = Field(default="global")
    rate_limit_rpm: int = Field(default=30, gt=0)
    rate_limit_tpm: int | None = Field(default=None, gt=0)
    rate_limit_retries: int = Field(default=5, ge=0)
    rate_limit_retry_delay: float = Field(default=30.0, ge=0)

    def _limiter_and_tokens(self, messages):
        if self.rate_limit_tpm:
            limiter = get_limiter(
                self.rate_limit_key,
                self.rate_limit_rpm,
                self.rate_limit_tpm,
            )
            request_tokens = message_tokens(self, messages)
        else:
            limiter = get_limiter(self.rate_limit_key, self.rate_limit_rpm)
            request_tokens = 0
        return limiter, request_tokens

    def _generate(
        self,
        messages,
        stop: list[str] | None = None,
        run_manager=None,
        **kwargs: Any,
    ):
        # ``BaseChatModel.invoke()`` always dispatches to ``_generate``; with
        # ``streaming=True`` ChatOpenAI still sends a non-streaming request on
        # that path unless we consume ``_stream`` ourselves. Some gateways
        # (e.g. NVIDIA) drop silent non-streaming connections after ~30s, so
        # aggregate streaming chunks back into a ChatResult for invoke().
        if getattr(self, "streaming", False):
            return self._generate_from_stream(
                messages,
                stop=stop,
                run_manager=run_manager,
                **kwargs,
            )
        limiter, request_tokens = self._limiter_and_tokens(messages)
        for attempt in range(self.rate_limit_retries + 1):
            if request_tokens:
                limiter.wait(request_tokens)
            else:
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
                    get_i18n().t(
                        "llm.langchain_rate_limited_retry",
                        wait=wait_time,
                        attempt=attempt + 1,
                        total=self.rate_limit_retries,
                        error=exc,
                    )
                )
                time.sleep(wait_time)

        raise RuntimeError("LLM retry loop exited unexpectedly")

    def _stream(
        self,
        messages,
        stop: list[str] | None = None,
        run_manager=None,
        **kwargs: Any,
    ):
        limiter, request_tokens = self._limiter_and_tokens(messages)
        for attempt in range(self.rate_limit_retries + 1):
            if request_tokens:
                limiter.wait(request_tokens)
            else:
                limiter.wait()
            emitted = False
            try:
                for chunk in super()._stream(
                    messages,
                    stop=stop,
                    run_manager=run_manager,
                    **kwargs,
                ):
                    emitted = True
                    yield chunk
                return
            except Exception as exc:
                if (
                    emitted
                    or not is_retryable_llm_error(exc)
                    or attempt >= self.rate_limit_retries
                ):
                    raise
                wait_time = self.rate_limit_retry_delay * (2**attempt)
                logger.warning(
                    get_i18n().t(
                        "llm.langchain_rate_limited_retry",
                        wait=wait_time,
                        attempt=attempt + 1,
                        total=self.rate_limit_retries,
                        error=exc,
                    )
                )
                time.sleep(wait_time)

        raise RuntimeError("LLM retry loop exited unexpectedly")

    def _generate_from_stream(
        self,
        messages,
        stop: list[str] | None = None,
        run_manager=None,
        **kwargs: Any,
    ) -> ChatResult:
        final_chunk = None
        for chunk in self._stream(
            messages,
            stop=stop,
            run_manager=run_manager,
            **kwargs,
        ):
            final_chunk = chunk if final_chunk is None else final_chunk + chunk
        if final_chunk is None:
            raise RuntimeError("streaming response produced no chunks")
        return ChatResult(
            generations=[
                ChatGeneration(
                    message=final_chunk.message,
                    generation_info=final_chunk.generation_info,
                )
            ]
        )

    async def _generate_from_astream(
        self,
        messages,
        stop: list[str] | None = None,
        run_manager=None,
        **kwargs: Any,
    ) -> ChatResult:
        final_chunk = None
        async for chunk in self._astream(
            messages,
            stop=stop,
            run_manager=run_manager,
            **kwargs,
        ):
            final_chunk = chunk if final_chunk is None else final_chunk + chunk
        if final_chunk is None:
            raise RuntimeError("streaming response produced no chunks")
        return ChatResult(
            generations=[
                ChatGeneration(
                    message=final_chunk.message,
                    generation_info=final_chunk.generation_info,
                )
            ]
        )

    async def _agenerate(
        self,
        messages,
        stop: list[str] | None = None,
        run_manager=None,
        **kwargs: Any,
    ):
        if getattr(self, "streaming", False):
            return await self._generate_from_astream(
                messages,
                stop=stop,
                run_manager=run_manager,
                **kwargs,
            )
        limiter, request_tokens = self._limiter_and_tokens(messages)
        for attempt in range(self.rate_limit_retries + 1):
            if request_tokens:
                await asyncio.to_thread(limiter.wait, request_tokens)
            else:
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
                    get_i18n().t(
                        "llm.async_langchain_rate_limited_retry",
                        wait=wait_time,
                        attempt=attempt + 1,
                        total=self.rate_limit_retries,
                        error=exc,
                    )
                )
                await asyncio.sleep(wait_time)

        raise RuntimeError("Async LLM retry loop exited unexpectedly")

    async def _astream(
        self,
        messages,
        stop: list[str] | None = None,
        run_manager=None,
        **kwargs: Any,
    ):
        limiter, request_tokens = self._limiter_and_tokens(messages)
        for attempt in range(self.rate_limit_retries + 1):
            if request_tokens:
                await asyncio.to_thread(limiter.wait, request_tokens)
            else:
                await asyncio.to_thread(limiter.wait)
            emitted = False
            try:
                async for chunk in super()._astream(
                    messages,
                    stop=stop,
                    run_manager=run_manager,
                    **kwargs,
                ):
                    emitted = True
                    yield chunk
                return
            except Exception as exc:
                if (
                    emitted
                    or not is_retryable_llm_error(exc)
                    or attempt >= self.rate_limit_retries
                ):
                    raise
                wait_time = self.rate_limit_retry_delay * (2**attempt)
                logger.warning(
                    get_i18n().t(
                        "llm.async_langchain_rate_limited_retry",
                        wait=wait_time,
                        attempt=attempt + 1,
                        total=self.rate_limit_retries,
                        error=exc,
                    )
                )
                await asyncio.sleep(wait_time)

        raise RuntimeError("Async LLM retry loop exited unexpectedly")


def create_rate_limited_chat_openai(
    model_config: dict[str, Any] | None = None,
    *,
    default_max_tokens: int = 1500,
    default_timeout: int = 120,
) -> RateLimitedChatOpenAI:
    """Create the shared LangChain client using the configured provider settings."""
    from tradingagents.config.settings import get_env_settings

    env = get_env_settings()
    config = model_config or {}
    api_key = env.llm_api_key.get_secret_value() if env.llm_api_key else None
    return RateLimitedChatOpenAI(
        base_url=config.get("base_url") or env.llm_base_url,
        api_key=config.get("api_key") or api_key,
        model=config.get("model") or env.llm_model,
        temperature=config.get("temperature", 0.2),
        max_tokens=config.get("max_tokens", default_max_tokens),
        timeout=config.get("timeout", default_timeout),
        max_retries=0,
        rate_limit_key=config.get("rate_limit_key", "global"),
        rate_limit_rpm=config.get("rpm", 30),
        rate_limit_tpm=config.get("tpm"),
        rate_limit_retries=config.get("max_retries", 5),
        rate_limit_retry_delay=config.get("retry_delay", 30),
        streaming=bool(config.get("streaming", False)),
    )
