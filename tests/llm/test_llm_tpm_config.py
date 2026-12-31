"""provider 级 TPM 配置解析测试。"""

from __future__ import annotations

import pytest

from tradingagents.llm.config import resolve_llm_config
from tradingagents.models.recipe import ModelRouting, ModelTierConfig


def _models(tpm: int | None) -> ModelRouting:
    return ModelRouting(
        provider="openai",
        quick=ModelTierConfig(model="gpt-4o", api_key="test-key"),
        provider_args={"openai": {"tpm": tpm}} if tpm is not None else {},
    )


def test_provider_level_tpm_is_resolved():
    resolved = resolve_llm_config(_models(50_000), "quick")

    assert resolved.tpm == 50_000
    assert resolved.to_runtime_dict()["tpm"] == 50_000
    assert resolved.client_kwargs()["tpm"] == 50_000


def test_invalid_tpm_is_rejected():
    with pytest.raises(ValueError, match="tpm"):
        resolve_llm_config(_models(0), "quick")
