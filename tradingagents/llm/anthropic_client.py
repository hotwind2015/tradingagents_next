"""Anthropic 原生客户端。"""

from __future__ import annotations

from typing import Any

from langchain_core.language_models import BaseChatModel
from pydantic import Field

from tradingagents.llm.base import BaseLLMClient
from tradingagents.llm.rate_limiter import (
    _agenerate_with_retry,
    _generate_with_retry,
)

try:  # pragma: no cover - 依赖缺失时由 registry 给出安装提示
    from langchain_anthropic import ChatAnthropic
except ImportError as exc:  # pragma: no cover
    from tradingagents.utils import get_i18n

    raise ImportError(
        get_i18n().t(
            "errors.llm_provider_dependency_missing",
            provider="anthropic",
            package="langchain-anthropic",
        )
    ) from exc


class RateLimitedChatAnthropic(ChatAnthropic):
    """为 Anthropic 模型复用 provider 级 RPM 限流与有界重试。"""

    rate_limit_key: str = Field(default="anthropic")
    rate_limit_rpm: int = Field(default=30, gt=0)
    rate_limit_tpm: int | None = Field(default=None, gt=0)
    rate_limit_retries: int = Field(default=5, ge=0)
    rate_limit_retry_delay: float = Field(default=30.0, ge=0)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return _generate_with_retry(
            self,
            super()._generate,
            messages,
            stop=stop,
            run_manager=run_manager,
            **kwargs,
        )

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        return await _agenerate_with_retry(
            self,
            super()._agenerate,
            messages,
            stop=stop,
            run_manager=run_manager,
            **kwargs,
        )


class AnthropicClient(BaseLLMClient):
    """基于 LangChain ``ChatAnthropic`` 的客户端。"""

    llm_id = "anthropic"

    def get_chat_model(self) -> BaseChatModel:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "timeout": self.timeout,
            "max_retries": 0,
            "rate_limit_key": self.provider,
            "rate_limit_rpm": self.rpm,
            "rate_limit_tpm": self.tpm,
            "rate_limit_retries": self.max_retries,
            "rate_limit_retry_delay": self.retry_delay,
            "temperature": self.temperature,
            # ChatAnthropic 要求 max_tokens 必须为正整数。
            "max_tokens": self.max_tokens or 4096,
        }
        if self.api_key:
            kwargs["api_key"] = self.api_key
        if self.base_url:
            kwargs["base_url"] = self.base_url
        kwargs.update(self.extra)
        return RateLimitedChatAnthropic(**kwargs)
