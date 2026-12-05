"""LLM provider 的静态元数据。

这里只放与具体客户端实现无关的信息：默认端点、API Key 环境变量、
是否允许无 Key、需要用户显式提供 base_url 等。客户端类本身由
``tradingagents.llm.registry`` 懒加载。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderSpec:
    """单个 provider 的静态配置。"""

    base_url: str | None = None
    base_url_env: str | None = None
    api_key_envs: tuple[str, ...] = ()
    key_optional: bool = False
    placeholder_key: str = "EMPTY"
    require_base_url: bool = False
    package: str | None = None


#: OpenAI Chat Completions 兼容族。它们共享同一个客户端实现，仅端点、
#: Key 环境变量和个别 wire-format 行为不同。
OPENAI_COMPATIBLE_PROVIDERS: dict[str, ProviderSpec] = {
    "openai": ProviderSpec(
        api_key_envs=("OPENAI_API_KEY", "TRADINGAGENTS_OPENAI_API_KEY"),
    ),
    "xai": ProviderSpec(
        base_url="https://api.x.ai/v1",
        api_key_envs=("XAI_API_KEY", "TRADINGAGENTS_XAI_API_KEY"),
    ),
    "deepseek": ProviderSpec(
        base_url="https://api.deepseek.com",
        api_key_envs=("DEEPSEEK_API_KEY", "TRADINGAGENTS_DEEPSEEK_API_KEY"),
    ),
    "qwen": ProviderSpec(
        base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        api_key_envs=("DASHSCOPE_API_KEY", "TRADINGAGENTS_DASHSCOPE_API_KEY"),
    ),
    "qwen-cn": ProviderSpec(
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        api_key_envs=("DASHSCOPE_CN_API_KEY", "TRADINGAGENTS_DASHSCOPE_CN_API_KEY"),
    ),
    "glm": ProviderSpec(
        base_url="https://api.z.ai/api/paas/v4/",
        api_key_envs=("ZHIPU_API_KEY", "TRADINGAGENTS_ZHIPU_API_KEY"),
    ),
    "glm-cn": ProviderSpec(
        base_url="https://open.bigmodel.cn/api/paas/v4/",
        api_key_envs=("ZHIPU_CN_API_KEY", "TRADINGAGENTS_ZHIPU_CN_API_KEY"),
    ),
    "minimax": ProviderSpec(
        base_url="https://api.minimax.io/v1",
        api_key_envs=("MINIMAX_API_KEY", "TRADINGAGENTS_MINIMAX_API_KEY"),
    ),
    "minimax-cn": ProviderSpec(
        base_url="https://api.minimaxi.com/v1",
        api_key_envs=("MINIMAX_CN_API_KEY", "TRADINGAGENTS_MINIMAX_CN_API_KEY"),
    ),
    "openrouter": ProviderSpec(
        base_url="https://openrouter.ai/api/v1",
        api_key_envs=("OPENROUTER_API_KEY", "TRADINGAGENTS_OPENROUTER_API_KEY"),
    ),
    "mistral": ProviderSpec(
        base_url="https://api.mistral.ai/v1",
        api_key_envs=("MISTRAL_API_KEY", "TRADINGAGENTS_MISTRAL_API_KEY"),
    ),
    "kimi": ProviderSpec(
        base_url="https://api.moonshot.ai/v1",
        api_key_envs=("MOONSHOT_API_KEY", "TRADINGAGENTS_MOONSHOT_API_KEY"),
    ),
    "groq": ProviderSpec(
        base_url="https://api.groq.com/openai/v1",
        api_key_envs=("GROQ_API_KEY", "TRADINGAGENTS_GROQ_API_KEY"),
    ),
    "nvidia": ProviderSpec(
        base_url="https://integrate.api.nvidia.com/v1",
        api_key_envs=("NVIDIA_API_KEY", "TRADINGAGENTS_NVIDIA_API_KEY"),
    ),
    "ollama": ProviderSpec(
        base_url="http://localhost:11434/v1",
        base_url_env="OLLAMA_BASE_URL",
        key_optional=True,
        placeholder_key="ollama",
    ),
    "openai_compatible": ProviderSpec(
        api_key_envs=("OPENAI_COMPATIBLE_API_KEY",),
        key_optional=True,
        require_base_url=True,
    ),
}


#: 非 OpenAI 兼容协议的原生 provider。
NATIVE_PROVIDERS: dict[str, ProviderSpec] = {
    "anthropic": ProviderSpec(
        api_key_envs=("ANTHROPIC_API_KEY", "TRADINGAGENTS_ANTHROPIC_API_KEY"),
        package="langchain-anthropic",
    ),
    "google": ProviderSpec(
        api_key_envs=("GOOGLE_API_KEY", "TRADINGAGENTS_GOOGLE_API_KEY"),
        package="langchain-google-genai",
    ),
}


PROVIDER_SPECS: dict[str, ProviderSpec] = {
    **OPENAI_COMPATIBLE_PROVIDERS,
    **NATIVE_PROVIDERS,
    # 本地验证用，不需要 Key。
    "mock": ProviderSpec(key_optional=True, placeholder_key="mock"),
}


def get_provider_spec(provider: str) -> ProviderSpec | None:
    """返回 provider 的静态配置；未知 provider 返回 None。"""
    return PROVIDER_SPECS.get((provider or "").lower())


def is_openai_compatible(provider: str) -> bool:
    return (provider or "").lower() in OPENAI_COMPATIBLE_PROVIDERS


def provider_ids() -> list[str]:
    return sorted(PROVIDER_SPECS)
