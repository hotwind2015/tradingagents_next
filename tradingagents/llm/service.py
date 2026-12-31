"""按 quick/deep 档位持有 LLM 客户端的服务对象。

Orchestrator 只创建一次 ``LLMService``，随后所有角色、PM、Reporter 都
通过它获取对应档位的客户端或 ChatModel，避免各自读取环境变量或重复
创建客户端。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from langchain_core.language_models import BaseChatModel

from tradingagents.llm.config import ResolvedLLMConfig, resolve_llm_config
from tradingagents.utils import get_i18n
from tradingagents.llm.registry import create_llm_client

TIERS = ("quick", "deep")


@dataclass
class LLMService:
    """保存每个模型档位的解析配置与客户端实例。"""

    resolved: dict[str, ResolvedLLMConfig]
    clients: dict[str, Any]
    _chat_models: dict[str, BaseChatModel] = field(default_factory=dict)

    @classmethod
    def from_recipe(
        cls,
        models: Any,
        *,
        plugin_manager: Any | None = None,
        env: Any | None = None,
    ) -> "LLMService":
        """根据配方 ``models`` 段解析并创建 quick/deep 两套客户端。"""
        if env is None:
            from tradingagents.config.settings import get_env_settings

            env = get_env_settings()

        resolved: dict[str, ResolvedLLMConfig] = {}
        clients: dict[str, Any] = {}
        for tier in TIERS:
            config = resolve_llm_config(models, tier, env=env)
            resolved[tier] = config
            clients[tier] = create_llm_client(config, plugin_manager=plugin_manager)
        return cls(resolved=resolved, clients=clients)

    def resolve(self, tier: str) -> ResolvedLLMConfig:
        self._check_tier(tier)
        return self.resolved[tier]

    def client(self, tier: str) -> Any:
        self._check_tier(tier)
        return self.clients[tier]

    def chat_model(self, tier: str) -> BaseChatModel:
        self._check_tier(tier)
        if tier not in self._chat_models:
            client = self.clients[tier]
            get_cached = getattr(client, "chat_model", None)
            if callable(get_cached):
                model = get_cached()
            else:
                # 自定义插件可能只实现 get_chat_model()，不继承
                # BaseLLMClient 的缓存方法。
                model = client.get_chat_model()
            self._chat_models[tier] = model
        return self._chat_models[tier]

    @property
    def raw_clients(self) -> dict[str, Any]:
        return dict(self.clients)

    @property
    def chat_models(self) -> dict[str, BaseChatModel]:
        return {tier: self.chat_model(tier) for tier in self.clients}

    @staticmethod
    def _check_tier(tier: str) -> None:
        if tier not in TIERS:
            raise ValueError(
                get_i18n().t("errors.unknown_model_tier", tier=tier)
            )
