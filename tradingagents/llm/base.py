"""LLM 客户端统一基类。

所有 provider 客户端都只负责一件事：构造并返回一个 LangChain
``BaseChatModel``。角色、PM、Reporter 通过 ``get_chat_model()`` 取得模型，
不再各自读取环境变量或直接实例化 ``ChatOpenAI``。

``invoke()`` 仅作为旧调用方的兼容薄封装，内部同样走 ``get_chat_model()``。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Protocol, runtime_checkable

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)


def content_to_text(content: Any) -> str:
    """把 LangChain 消息 content（str 或多模态 block 列表）归一化为文本。"""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
                elif isinstance(item.get("type"), str) and isinstance(
                    item.get("content"), str
                ):
                    parts.append(item["content"])
            else:
                parts.append(str(item))
        return "\n".join(part for part in parts if part)
    return str(content)


def _as_langchain_messages(
    prompt: str,
    messages: list[dict[str, Any]] | None,
) -> list[BaseMessage]:
    """把旧 OpenAI 风格的 messages 转换为 LangChain 消息。"""
    if not messages:
        return [HumanMessage(content=prompt)]

    converted: list[BaseMessage] = []
    for message in messages:
        role = str(message.get("role", "user")).lower()
        content = message.get("content", "")
        if role == "system":
            converted.append(SystemMessage(content=content))
        elif role in {"assistant", "ai"}:
            converted.append(AIMessage(content=content))
        elif role == "tool":
            tool_call_id = message.get("tool_call_id") or ""
            if tool_call_id:
                converted.append(
                    ToolMessage(content=content, tool_call_id=tool_call_id)
                )
            else:
                converted.append(HumanMessage(content=content))
        else:
            converted.append(HumanMessage(content=content))
    return converted


class BaseLLMClient(ABC):
    """LLM provider 客户端基类。

    子类必须实现 :meth:`get_chat_model`。构造参数统一来自
    :class:`tradingagents.llm.config.ResolvedLLMConfig.client_kwargs`，
    因此自定义插件也会收到 ``provider`` / ``model`` / ``base_url`` /
    ``api_key`` / ``temperature`` / ``max_tokens`` / ``timeout`` / ``rpm``
    以及 ``provider_args`` 中未被标准字段消费的扩展参数。
    """

    plugin_type = "llm"
    llm_id: str = "base"

    def __init__(
        self,
        *,
        provider: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        timeout: float = 120.0,
        rpm: int = 30,
        tpm: int | None = None,
        max_retries: int = 5,
        retry_delay: float = 30.0,
        **extra: Any,
    ) -> None:
        self.provider = (provider or self.llm_id or "openai").lower()
        self.llm_id = self.provider
        self.model = model or ""
        self.base_url = base_url
        self.api_key = api_key
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.rpm = rpm
        self.tpm = tpm
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.extra = extra
        self._chat_model: BaseChatModel | None = None

    @abstractmethod
    def get_chat_model(self) -> BaseChatModel:
        """返回供所有角色复用的 LangChain 聊天模型。"""

    def chat_model(self) -> BaseChatModel:
        """惰性获取并缓存 ChatModel。"""
        if self._chat_model is None:
            self._chat_model = self.get_chat_model()
        return self._chat_model

    def invoke(
        self,
        prompt: str,
        model_config: dict[str, Any] | None = None,
    ) -> str:
        """兼容旧调用方（PM / RoleBase / 旧报告路径）的文本调用入口。"""
        config = model_config or {}
        messages = _as_langchain_messages(prompt, config.get("messages"))
        model = self.chat_model()
        tools = config.get("tools")
        if tools:
            model = model.bind_tools(tools)
        response = model.invoke(messages)
        return content_to_text(getattr(response, "content", ""))


@runtime_checkable
class LLMClient(Protocol):
    """旧代码使用的 LLM 插件协议（保留以兼容类型标注）。"""

    plugin_type: str = "llm"
    llm_id: str

    def get_chat_model(self) -> BaseChatModel: ...

    def invoke(
        self,
        prompt: str,
        model_config: dict[str, Any] | None = None,
    ) -> str: ...
