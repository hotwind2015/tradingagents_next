"""解析角色 consumes/produces：配置优先，缺省回退到角色类默认值。"""

from __future__ import annotations

from typing import Any


def fill_role_contracts(recipe: Any, plugin_manager: Any) -> None:
    """补齐配置中未显式声明的 consumes/produces。

    配置中显式写出的值（包括空列表）优先；字段缺失时才读取角色类属性。
    """
    roles = getattr(recipe, "roles", {}) or {}
    for role_id, spec in roles.items():
        try:
            role_cls = plugin_manager.get("role", role_id)
        except KeyError:
            # 角色缺失会由后续校验给出更明确的错误。
            continue
        fields_set = getattr(spec, "model_fields_set", set())
        if "consumes" not in fields_set:
            spec.consumes = list(getattr(role_cls, "consumes", []) or [])
        if "produces" not in fields_set:
            spec.produces = list(getattr(role_cls, "produces", []) or [])
