"""测试用 Mock LLM 插件：按提示词内容返回预定义响应，仅用于测试与示例。"""

from __future__ import annotations

from typing import Any

from langchain_core.language_models import BaseChatModel

from tradingagents.llm.base import BaseLLMClient
from tradingagents.llm.mock_client import MockChatModel


class MockLLM(BaseLLMClient):
    """简单的 Mock LLM，用于测试"""

    plugin_type = "llm"
    llm_id = "mock"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        responses = self.extra.get("responses")
        if responses is None:
            responses = [
                '{"fundamental_score": 0.8, "narrative": "Mock fundamental analysis"}',
                '{"thesis": "Mock thesis", "narrative": "Mock analysis"}',
            ]
        elif isinstance(responses, str):
            responses = [responses]
        self._responses = [str(item) for item in responses]

    def get_chat_model(self) -> BaseChatModel:
        return MockChatModel(responses=self._responses)

    def configure(self, args: dict[str, Any]) -> None:
        """接收扩展参数（默认空实现）"""
        pass
