"""角色 consumes/produces 配置优先级测试。"""

from __future__ import annotations

from types import SimpleNamespace

from tradingagents.models.recipe import RoleSpec
from tradingagents.run.role_contracts import fill_role_contracts


def _spec(**kwargs) -> RoleSpec:
    return RoleSpec(
        role_id="demo",
        display_name_key="demo",
        template="demo.yaml",
        **kwargs,
    )


def _manager(role_cls):
    return SimpleNamespace(get=lambda plugin_type, role_id: role_cls)


def test_missing_contract_fields_fall_back_to_role_class():
    spec = _spec()
    role_cls = SimpleNamespace(
        consumes={"raw_a"},
        produces={"view_a"},
    )

    fill_role_contracts(
        SimpleNamespace(roles={"demo": spec}),
        _manager(role_cls),
    )

    assert spec.consumes == ["raw_a"]
    assert spec.produces == ["view_a"]


def test_explicit_contract_fields_win_including_empty_lists():
    spec = _spec(consumes=[], produces=["custom_view"])
    role_cls = SimpleNamespace(
        consumes={"raw_a"},
        produces={"view_a"},
    )

    fill_role_contracts(
        SimpleNamespace(roles={"demo": spec}),
        _manager(role_cls),
    )

    assert spec.consumes == []
    assert spec.produces == ["custom_view"]
