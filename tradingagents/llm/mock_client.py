"""用于本地验证和测试的 Mock LLM。

它返回预先配置的文本，不访问网络，也不需要 API Key。通过
``models.provider_args.mock.responses`` 可以配置返回值列表。
"""

from __future__ import annotations

from typing import Any, Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from tradingagents.llm.base import BaseLLMClient


class MockChatModel(BaseChatModel):
    """按顺序循环返回固定文本的最小 ChatModel。"""

    responses: list[str] = Field(
        default_factory=lambda: ['{"note": "mock response"}']
    )
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "tradingagents-mock"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        index = min(self.calls, len(self.responses) - 1)
        text = self.responses[index]
        self.calls = self.calls + 1
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content=text))]
        )

    def bind_tools(self, tools, **kwargs: Any) -> "MockChatModel":
        # Mock 不做真实工具调用，但保持接口可用。
        return self


class MockLLMClient(BaseLLMClient):
    """返回 :class:`MockChatModel` 的测试客户端。"""

    llm_id = "mock"

    def get_chat_model(self) -> BaseChatModel:
        responses = self.extra.get("responses") or ['{"note": "mock response"}']
        if isinstance(responses, str):
            responses = [responses]
        if not isinstance(responses, Sequence):
            responses = [str(responses)]
        return MockChatModel(responses=[str(item) for item in responses])
