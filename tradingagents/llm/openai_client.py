"""OpenAI Chat Completions 兼容族客户端。

DeepSeek、Qwen、GLM、MiniMax、OpenRouter、Ollama 等厂商共用这一个
实现，仅在端点、Key 和少量 wire-format 参数上不同。
"""

from __future__ import annotations

from typing import Any

from langchain_core.language_models import BaseChatModel

from tradingagents.llm.base import BaseLLMClient
from tradingagents.llm.capabilities import get_capabilities


class OpenAICompatibleClient(BaseLLMClient):
    """基于 LangChain ``ChatOpenAI`` 的 OpenAI 兼容客户端。"""

    llm_id = "openai"

    def __init__(self, **kwargs: Any) -> None:
        provider = kwargs.pop("provider", None) or self.llm_id
        super().__init__(provider=provider, **kwargs)

    def get_chat_model(self) -> BaseChatModel:
        from tradingagents.llm.langchain_client import RateLimitedChatOpenAI

        capabilities = get_capabilities(self.provider, self.model)
        model_kwargs: dict[str, Any] = {
            "model": self.model,
            "timeout": self.timeout,
            "max_retries": 0,
            "rate_limit_key": self.provider,
            "rate_limit_rpm": self.rpm,
            "rate_limit_tpm": self.tpm,
            "rate_limit_retries": self.max_retries,
            "rate_limit_retry_delay": self.retry_delay,
        }
        if self.api_key:
            model_kwargs["api_key"] = self.api_key
        if self.base_url:
            model_kwargs["base_url"] = self.base_url
        if capabilities.supports_temperature:
            model_kwargs["temperature"] = self.temperature
        if self.max_tokens is not None:
            model_kwargs[capabilities.token_param] = self.max_tokens

        # provider_args 中未被标准字段消费的扩展参数原样透传。这样
        # request_timeout、organization、default_headers、reasoning_split
        # 等厂商或客户端特有能力都无需修改框架代码。
        model_kwargs.update(self.extra)
        return RateLimitedChatOpenAI(**model_kwargs)
