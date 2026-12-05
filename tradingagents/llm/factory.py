"""LLM 客户端工厂入口。"""

from __future__ import annotations

from typing import Any

from tradingagents.llm.config import ResolvedLLMConfig
from tradingagents.llm.registry import create_llm_client

__all__ = ["create_llm_client", "ResolvedLLMConfig"]


def build_llm_client(
    config: ResolvedLLMConfig,
    plugin_manager: Any | None = None,
) -> Any:
    """兼容命名的工厂函数，内部委托给 registry。"""
    return create_llm_client(config, plugin_manager=plugin_manager)
