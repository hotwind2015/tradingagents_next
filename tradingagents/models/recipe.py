from __future__ import annotations

from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class RoleSpec(BaseModel):
    # id 字段可以删了，因为字典的 key 就是 id
    role_id: str
    display_name_key: str
    consumes: list[str] = Field(default_factory=list)
    produces: list[str] = Field(default_factory=list)
    template: str
    model_tier: Literal["quick", "deep"] = "quick"
    params: dict[str, Any] = Field(default_factory=dict)
    args: dict[str, Any] = Field(default_factory=dict)


class AnalystOrchestrationConfig(BaseModel):
    """PM 分析师编排配置（来自 project_manager.args.orchestration）。"""

    model_config = ConfigDict(extra="forbid")

    analyst_mode: Literal["sequential", "parallel", "auto"] = "sequential"
    max_parallel: int = Field(4, ge=1, le=32)
    respect_dependencies: bool = True


class TeamSpec(BaseModel):
    # 这里只放角色在 roles 库里的 ID
    analysts: list[str] = Field(default_factory=list)
    project_manager: str
    report_generator: list[str] = Field(default_factory=list)  # 可选：报告生成器角色


class DataSpec(BaseModel):
    provider_chain: dict[str, list[str]] = Field(default_factory=dict)
    fallback: list[str] = Field(default_factory=list)
    provider_args: dict[str, dict[str, Any]] = Field(default_factory=dict)


class ModelTierConfig(BaseModel):
    """单个模型档位（quick/deep）的运行时配置。

    只负责声明配置结构；环境变量、provider 默认值和最终优先级由
    ``tradingagents.llm.config.resolve_llm_config`` 统一解析。
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    provider: str | None = None
    model: str | None = None
    base_url: str | None = None
    api_key: str | None = Field(default=None, repr=False)
    api_key_env: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    timeout: float | None = Field(
        default=None,
        validation_alias=AliasChoices("timeout", "request_timeout"),
    )
    rpm: int | None = None
    max_retries: int | None = None
    retry_delay: float | None = None

    def as_runtime_dict(self) -> dict[str, Any]:
        """返回给旧调用方使用的扁平运行时参数。"""
        data = self.model_dump(exclude_none=True)
        data.update(self.model_extra or {})
        return data


class ModelRouting(BaseModel):
    provider: str = "openai"
    base_url: str | None = None
    api_key: str | None = Field(default=None, repr=False)
    api_key_env: str | None = None
    quick: ModelTierConfig = Field(default_factory=ModelTierConfig)
    deep: ModelTierConfig = Field(default_factory=ModelTierConfig)
    provider_args: dict[str, dict[str, Any]] = Field(default_factory=dict)


class Recipe(BaseModel):
    id: str
    version: str
    target_profile: str
    # === 新增：全量角色资源池 ===
    roles: dict[str, RoleSpec] 
    team: TeamSpec
    data: DataSpec
    models: ModelRouting
    evidence_schema: str = "v1"
    prompt_persistence: Literal["full", "digest", "off"] = "full"
    plugin_dirs: list[str] = Field(default_factory=list)