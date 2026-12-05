"""Provider registry：把 provider id 映射到具体客户端实现。

内置 provider 优先；未命中的 id 再回退到 ``PluginManager`` 中注册的
自定义 LLM 插件，保证既有扩展方式仍然可用。
"""

from __future__ import annotations

import importlib
from typing import Any

from tradingagents.llm.config import ResolvedLLMConfig
from tradingagents.llm.provider_specs import (
    NATIVE_PROVIDERS,
    OPENAI_COMPATIBLE_PROVIDERS,
)

#: 原生 SDK provider -> (模块路径, 类名)。按需导入，避免未安装
#: optional dependency 时影响其他 provider。
_NATIVE_CLIENTS: dict[str, tuple[str, str]] = {
    "anthropic": ("tradingagents.llm.anthropic_client", "AnthropicClient"),
    "google": ("tradingagents.llm.google_client", "GoogleClient"),
}

_MOCK_CLIENT = ("tradingagents.llm.mock_client", "MockLLMClient")


def is_builtin_provider(provider: str) -> bool:
    provider = (provider or "").lower()
    return (
        provider in OPENAI_COMPATIBLE_PROVIDERS
        or provider in NATIVE_PROVIDERS
        or provider in _NATIVE_CLIENTS
        or provider == "mock"
    )


def _import_client(module_path: str, class_name: str):
    return getattr(importlib.import_module(module_path), class_name)


def _legacy_plugin_error(plugin_id: str) -> TypeError:
    from tradingagents.utils import get_i18n

    return TypeError(
        get_i18n().t(
            "errors.llm_plugin_missing_get_chat_model",
            plugin_id=plugin_id,
        )
    )


def _instantiate_custom_plugin(
    plugin_cls: Any,
    config: ResolvedLLMConfig,
) -> Any:
    # 旧插件只实现 invoke()；在构造前就给出明确的迁移错误，而不是让
    # 构造函数因未知参数抛出难以理解的 TypeError。
    if not callable(getattr(plugin_cls, "get_chat_model", None)):
        raise _legacy_plugin_error(config.provider)

    instance = plugin_cls(**config.client_kwargs())
    if not callable(getattr(instance, "get_chat_model", None)):
        raise _legacy_plugin_error(config.provider)
    return instance


def create_llm_client(
    config: ResolvedLLMConfig,
    plugin_manager: Any | None = None,
) -> Any:
    """根据解析后的配置创建 LLM 客户端。

    返回对象必须实现 ``get_chat_model()``。内置 provider 优先，未知
    provider 再查自定义 LLM 插件。
    """
    provider = (config.provider or "").lower()
    kwargs = config.client_kwargs()

    if provider in OPENAI_COMPATIBLE_PROVIDERS:
        from tradingagents.llm.openai_client import OpenAICompatibleClient

        return OpenAICompatibleClient(**kwargs)

    if provider == "mock":
        module_path, class_name = _MOCK_CLIENT
        return _import_client(module_path, class_name)(**kwargs)

    if provider in _NATIVE_CLIENTS:
        module_path, class_name = _NATIVE_CLIENTS[provider]
        try:
            client_cls = _import_client(module_path, class_name)
        except ImportError as exc:
            from tradingagents.llm.provider_specs import get_provider_spec

            spec = get_provider_spec(provider)
            package = spec.package if spec else provider
            from tradingagents.utils import get_i18n

            raise ImportError(
                get_i18n().t(
                    "errors.llm_provider_dependency_missing",
                    provider=provider,
                    package=package,
                )
            ) from exc
        return client_cls(**kwargs)

    if plugin_manager is not None:
        try:
            plugin_cls = plugin_manager.get("llm", provider)
        except KeyError:
            plugin_cls = None
        if plugin_cls is not None:
            return _instantiate_custom_plugin(plugin_cls, config)

    from tradingagents.utils import get_i18n

    raise ValueError(
        get_i18n().t(
            "errors.llm_provider_unknown",
            provider=provider,
        )
    )
