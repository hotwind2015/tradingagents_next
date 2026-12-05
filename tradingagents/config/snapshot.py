from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from tradingagents.models.config import EffectiveConfig

_SENSITIVE_KEY_RE = re.compile(
    r"(?:^|[._-])("
    r"api[_-]?key|apikey|secret|password|passwd|token|tokens|"
    r"private[_-]?key|credential|access[_-]?key"
    r")(?:$|[._-])",
    re.IGNORECASE,
)

# token 预算字段不是密钥，不能因为包含 "token" 就被脱敏。
_NON_SECRET_SUFFIXES = ("max_tokens", "max_token", "token_limit")


def _is_sensitive(path: str) -> bool:
    lowered = path.lower()
    if lowered.endswith(_NON_SECRET_SUFFIXES):
        return False
    return bool(_SENSITIVE_KEY_RE.search(lowered))

# === 新增 recipe_data 参数 ===
def write_snapshot(config: EffectiveConfig, path: Path, recipe_data: dict[str, Any] | None = None) -> list[str]:
    redacted: list[str] = []
    fields_out: dict[str, dict[str, Any]] = {}
    for key, field in sorted(config.fields.items()):
        value = field.value
        if _is_sensitive(key) and value not in (None, ""):
            value = "***REDACTED***"
            redacted.append(key)
        fields_out[key] = {"value": value, "source": field.source}

    payload = {
        "recipe": {"id": config.recipe_id, "version": config.recipe_version},
        "evidence_schema": config.evidence_schema,
        "template_versions": config.template_versions,
        "fields": fields_out,
    }
    
    # === 将配方内容合并进快照 ===
    # if recipe_data:
    #     payload["recipe_details"] = recipe_data
    
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")
    config.redacted_keys = redacted
    return redacted