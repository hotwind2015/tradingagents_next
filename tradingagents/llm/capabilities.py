"""模型能力表。

不同厂商/模型在工具调用、token 参数名等方面存在差异。这里集中维护
这些差异，避免在客户端实现中散落 ``if model == ...`` 判断。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelCapabilities:
    """单个模型的可选能力。"""

    supports_tools: bool = True
    supports_tool_choice: bool = True
    token_param: str = "max_tokens"
    supports_temperature: bool = True


#: OpenAI 推理模型使用 max_completion_tokens，并且不接受部分采样参数。
_OPENAI_REASONING_PREFIXES = ("o1", "o3", "o4", "gpt-5")


def get_capabilities(provider: str, model: str | None = None) -> ModelCapabilities:
    """返回 provider/model 的能力描述。"""
    provider = (provider or "").lower()
    model = (model or "").lower()

    if provider == "openai" and model.startswith(_OPENAI_REASONING_PREFIXES):
        return ModelCapabilities(
            supports_temperature=False,
            token_param="max_completion_tokens",
        )

    if provider in {"ollama", "openai_compatible"}:
        # 本地或第三方兼容端点通常不支持 OpenAI 的 tool_choice 结构。
        return ModelCapabilities(supports_tool_choice=False)

    return ModelCapabilities()
