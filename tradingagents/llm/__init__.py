"""统一的 LLM 层。

所有 provider 客户端都返回 LangChain ChatModel。Orchestrator 通过
``LLMService.from_recipe`` 一次性初始化 quick/deep 两套模型，角色只从
上下文获取对应档位的客户端或模型。
"""

from .base import BaseLLMClient, LLMClient, content_to_text
from .config import ResolvedLLMConfig, resolve_llm_config
from .factory import build_llm_client, create_llm_client
from .openai_client import OpenAICompatibleClient
from .service import LLMService

__all__ = [
    "BaseLLMClient",
    "LLMClient",
    "LLMService",
    "OpenAICompatibleClient",
    "ResolvedLLMConfig",
    "build_llm_client",
    "content_to_text",
    "create_llm_client",
    "resolve_llm_config",
]
