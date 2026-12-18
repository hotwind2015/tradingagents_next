"""把配方中的 ``models`` 配置解析成可直接构造客户端的运行时配置。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from tradingagents.models.recipe import ModelRouting, ModelTierConfig
from tradingagents.llm.provider_specs import get_provider_spec

DEFAULT_TEMPERATURE = 0.2
DEFAULT_TIMEOUT = 120.0
DEFAULT_RPM = 30
DEFAULT_MAX_RETRIES = 5
DEFAULT_RETRY_DELAY = 30.0

_KNOWN_TIER_KEYS = {
    "provider",
    "model",
    "base_url",
    "api_key",
    "api_key_env",
    "temperature",
    "max_tokens",
    "timeout",
    "request_timeout",
    "rpm",
    "tpm",
    "max_retries",
    "retry_delay",
}


@dataclass(frozen=True)
class ResolvedLLMConfig:
    """一个模型档位最终生效的配置。"""

    provider: str
    model: str
    base_url: str | None = None
    api_key: str | None = field(default=None, repr=False)
    api_key_env: str | None = None
    temperature: float = DEFAULT_TEMPERATURE
    max_tokens: int | None = None
    timeout: float = DEFAULT_TIMEOUT
    rpm: int = DEFAULT_RPM
    tpm: int | None = None
    max_retries: int = DEFAULT_MAX_RETRIES
    retry_delay: float = DEFAULT_RETRY_DELAY
    extra: dict[str, Any] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)

    def client_kwargs(self) -> dict[str, Any]:
        """构造 LLM 客户端时使用的关键字参数。"""
        kwargs: dict[str, Any] = {
            "provider": self.provider,
            "model": self.model,
            "base_url": self.base_url,
            "api_key": self.api_key,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "timeout": self.timeout,
            "rpm": self.rpm,
            "tpm": self.tpm,
            "max_retries": self.max_retries,
            "retry_delay": self.retry_delay,
        }
        kwargs.update(self.extra)
        return kwargs

    def to_runtime_dict(self) -> dict[str, Any]:
        """返回给旧调用方（``AnalystContext.model_config``）的扁平参数。

        不包含任何密钥字段。
        """
        data: dict[str, Any] = {
            "provider": self.provider,
            "model": self.model,
            "base_url": self.base_url,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "timeout": self.timeout,
            "rpm": self.rpm,
            "tpm": self.tpm,
            "max_retries": self.max_retries,
            "retry_delay": self.retry_delay,
        }
        data.update(self.extra)
        return {key: value for key, value in data.items() if value is not None}


@lru_cache(maxsize=1)
def _dotenv_values() -> dict[str, str]:
    path = Path(".env")
    if not path.is_file():
        return {}
    values = dotenv_values(path, encoding="utf-8")
    return {key: value for key, value in values.items() if value is not None}


def read_env(name: str) -> str | None:
    """读取环境变量，优先当前进程，其次项目根目录 ``.env``。"""
    value = os.environ.get(name)
    if value:
        return value
    return _dotenv_values().get(name)


def _tier_values(tier_config: ModelTierConfig) -> dict[str, Any]:
    values = tier_config.model_dump(exclude_none=True)
    values.update(tier_config.model_extra or {})
    return values


def _error(message_key: str, **kwargs: Any) -> ValueError:
    try:
        from tradingagents.utils import get_i18n

        message = get_i18n().t(message_key, **kwargs)
    except Exception:
        message = f"{message_key}: {kwargs}"
    return ValueError(message)


def _normalise_timeout(values: dict[str, Any]) -> None:
    if "timeout" not in values and "request_timeout" in values:
        values["timeout"] = values.pop("request_timeout")


def _uses_primary_provider(provider: str, models: ModelRouting) -> bool:
    """判断档位是否仍使用 ``models.provider`` 指定的主 provider。

    ``models`` 级的 base_url/api_key/TRADINGAGENTS_LLM_* 只属于主 provider，
    不能泄漏到按档位单独指定的其他 provider。
    """
    return provider.lower() == (models.provider or "openai").lower()


def _resolve_api_key(
    provider: str,
    values: dict[str, Any],
    models: ModelRouting,
) -> tuple[str | None, str | None]:
    explicit = values.get("api_key")
    if not explicit and _uses_primary_provider(provider, models):
        explicit = models.api_key
    if explicit:
        return str(explicit), None

    spec = get_provider_spec(provider)
    preferred_env = values.get("api_key_env") or models.api_key_env
    candidates: list[str] = []
    if preferred_env:
        candidates.append(str(preferred_env))
    # 应用级 .env 覆盖优先于 provider 标准变量，避免 shell 中无关的
    # OPENAI_API_KEY 被发送到自定义 OpenAI 兼容端点。
    if _uses_primary_provider(provider, models) or spec is None:
        candidates.append("TRADINGAGENTS_LLM_API_KEY")
    if spec is not None:
        candidates.extend(name for name in spec.api_key_envs if name not in candidates)

    for env_name in candidates:
        value = read_env(env_name)
        if value:
            return value, env_name

    if spec is not None and spec.key_optional:
        return spec.placeholder_key, None

    if spec is not None and spec.api_key_envs:
        env_list = preferred_env or ", ".join(spec.api_key_envs)
        raise _error(
            "errors.llm_api_key_missing_for_provider",
            provider=provider,
            env_vars=env_list,
        )

    # 自定义插件自行决定是否需要 Key。
    return None, preferred_env


def resolve_llm_config(
    models: ModelRouting,
    tier: str,
    *,
    env: Any | None = None,
) -> ResolvedLLMConfig:
    """解析 quick/deep 档位的最终 LLM 配置。

    优先级：tier 配置 > provider_args > models 级默认 > 环境变量 > provider 默认。
    """
    if tier not in {"quick", "deep"}:
        raise _error("errors.unknown_model_tier", tier=tier)

    tier_config: ModelTierConfig = getattr(models, tier)
    tier_values = _tier_values(tier_config)
    provider = str(
        tier_values.get("provider") or models.provider or "openai"
    ).lower()

    provider_args = dict(models.provider_args.get(provider, {}))
    _normalise_timeout(provider_args)

    values: dict[str, Any] = {**provider_args, **tier_values}
    _normalise_timeout(values)

    spec = get_provider_spec(provider)

    # --- base_url ---------------------------------------------------------
    base_url = values.get("base_url")
    base_url_source = "config" if base_url else ""
    if not base_url and _uses_primary_provider(provider, models):
        base_url = models.base_url
        base_url_source = "models.base_url" if base_url else ""
    if not base_url and spec is not None and spec.base_url_env:
        base_url = read_env(spec.base_url_env)
        base_url_source = spec.base_url_env if base_url else ""
    if not base_url and _uses_primary_provider(provider, models):
        base_url = read_env("TRADINGAGENTS_LLM_BASE_URL")
        base_url_source = "TRADINGAGENTS_LLM_BASE_URL" if base_url else ""
    if not base_url and spec is not None:
        base_url = spec.base_url
        base_url_source = "provider_default" if base_url else ""
    if spec is not None and spec.require_base_url and not base_url:
        raise _error(
            "errors.llm_base_url_required",
            provider=provider,
            env_vars="TRADINGAGENTS_LLM_BASE_URL",
        )

    # --- model ------------------------------------------------------------
    model = values.get("model")
    model_source = "config" if model else ""
    if not model and _uses_primary_provider(provider, models):
        model = read_env("TRADINGAGENTS_LLM_MODEL")
        model_source = "TRADINGAGENTS_LLM_MODEL" if model else ""
    if not model and env is not None and _uses_primary_provider(provider, models):
        legacy_model = getattr(env, "llm_model", None)
        if legacy_model:
            model = legacy_model
            model_source = "env"
    if not model:
        raise _error(
            "errors.llm_model_missing",
            provider=provider,
            tier=tier,
        )

    # --- api key ----------------------------------------------------------
    api_key, api_key_env = _resolve_api_key(provider, values, models)

    # --- 运行参数 ---------------------------------------------------------
    temperature = values.get("temperature")
    if temperature is None:
        temperature = DEFAULT_TEMPERATURE
    max_tokens = values.get("max_tokens")
    timeout = values.get("timeout")
    if timeout is None:
        timeout = DEFAULT_TIMEOUT
    rpm = values.get("rpm")
    if rpm is None:
        rpm = DEFAULT_RPM
    tpm = values.get("tpm")
    if tpm is not None:
        tpm = int(tpm)
    max_retries = values.get("max_retries")
    if max_retries is None:
        max_retries = DEFAULT_MAX_RETRIES
    retry_delay = values.get("retry_delay")
    if retry_delay is None:
        retry_delay = DEFAULT_RETRY_DELAY

    if rpm <= 0:
        raise _error("errors.llm_invalid_runtime_config", key="rpm", value=rpm)
    if tpm is not None and tpm <= 0:
        raise _error("errors.llm_invalid_runtime_config", key="tpm", value=tpm)
    if max_retries < 0:
        raise _error(
            "errors.llm_invalid_runtime_config", key="max_retries", value=max_retries
        )
    if retry_delay < 0:
        raise _error(
            "errors.llm_invalid_runtime_config", key="retry_delay", value=retry_delay
        )
    if max_tokens is not None and max_tokens <= 0:
        raise _error(
            "errors.llm_invalid_runtime_config", key="max_tokens", value=max_tokens
        )

    extra = {
        key: value
        for key, value in values.items()
        if key not in _KNOWN_TIER_KEYS and value is not None
    }

    sources = {
        "provider": "tier" if tier_values.get("provider") else "models.provider",
        "model": model_source or "config",
        "base_url": base_url_source or "none",
        "api_key": api_key_env or ("config" if api_key else "none"),
    }

    return ResolvedLLMConfig(
        provider=provider,
        model=str(model),
        base_url=str(base_url) if base_url else None,
        api_key=api_key,
        api_key_env=api_key_env,
        temperature=float(temperature),
        max_tokens=int(max_tokens) if max_tokens is not None else None,
        timeout=float(timeout),
        rpm=int(rpm),
        tpm=tpm,
        max_retries=int(max_retries),
        retry_delay=float(retry_delay),
        extra=extra,
        sources=sources,
    )
