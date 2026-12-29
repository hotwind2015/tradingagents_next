"""运行时证据访问范围测试。"""

from __future__ import annotations

from types import SimpleNamespace

from tradingagents.evidence.access import resolve_evidence_access


def _item(evidence_id: str, evidence_type: str, lineage: list[str] | None = None):
    return SimpleNamespace(
        evidence_id=evidence_id,
        evidence_type=evidence_type,
        lineage=lineage or [],
    )


def _recipe():
    return SimpleNamespace(
        team=SimpleNamespace(
            analysts=["base", "mid", "top"],
            project_manager="pm",
        ),
        roles={
            "base": SimpleNamespace(
                consumes=["raw_a"],
                produces=["base_view"],
                args={},
            ),
            "mid": SimpleNamespace(
                consumes=["base_view"],
                produces=["mid_view"],
                args={},
            ),
            "top": SimpleNamespace(
                consumes=["mid_view"],
                produces=["top_view"],
                args={},
            ),
            "pm": SimpleNamespace(
                consumes=[],
                produces=["final_report"],
                args={},
            ),
        },
    )


def _outputs():
    return {
        "base": SimpleNamespace(cited_evidence=["ev-0001", "ev-0002"]),
        "mid": SimpleNamespace(cited_evidence=["ev-0003"]),
    }


def test_default_access_uses_own_evidence_for_base_role():
    scope = resolve_evidence_access(
        role_id="base",
        role_args={},
        recipe=_recipe(),
        prior_outputs={},
        evidence_items=[
            _item("ev-0001", "raw_a"),
            _item("ev-0002", "raw_a"),
            _item("ev-0003", "raw_b"),
        ],
    )

    assert scope.mode == "own"
    assert scope.read_ids == ["ev-0001", "ev-0002"]
    assert scope.citation_ids == ["ev-0001", "ev-0002"]


def test_upstream_transitive_citation_closure_and_bounded_reads():
    scope = resolve_evidence_access(
        role_id="top",
        role_args={
            "evidence_access": {
                "mode": "upstream_transitive",
                "max_reads": 3,
                "lineage_depth": 0,
            }
        },
        recipe=_recipe(),
        prior_outputs=_outputs(),
        evidence_items=[
            _item("ev-0001", "raw_a"),
            _item("ev-0002", "raw_a"),
            _item("ev-0003", "raw_c"),
        ],
    )

    assert scope.mode == "upstream_transitive"
    assert scope.direct_ids == []
    assert scope.citation_ids == ["ev-0001", "ev-0002", "ev-0003"]
    # top reads only direct upstream citations (mid cites ev-0003), not the
    # full transitive closure.
    assert scope.read_ids == ["ev-0003"]
    assert scope.inherited_ids == ["ev-0001", "ev-0002", "ev-0003"]


def test_upstream_mode_without_upstream_dependency_warns_and_falls_back():
    scope = resolve_evidence_access(
        role_id="base",
        role_args={
            "evidence_access": {
                "mode": "upstream_transitive",
                "max_reads": 10,
            }
        },
        recipe=_recipe(),
        prior_outputs={},
        evidence_items=[_item("ev-0001", "raw_a")],
    )

    assert scope.mode == "own"
    assert scope.warnings == [
        {
            "code": "upstream_without_upstream",
            "configured_mode": "upstream_transitive",
            "fallback": "own",
        }
    ]


def test_lineage_expands_read_scope_with_depth_and_cap():
    scope = resolve_evidence_access(
        role_id="top",
        role_args={
            "evidence_access": {
                "mode": "upstream_transitive",
                "max_reads": 5,
                "lineage_depth": 1,
            }
        },
        recipe=_recipe(),
        prior_outputs=_outputs(),
        evidence_items=[
            _item("ev-0001", "raw_a"),
            _item("ev-0002", "raw_a"),
            _item("ev-0003", "raw_c", ["ev-0001"]),
        ],
    )

    assert scope.read_ids == ["ev-0003", "ev-0001"]
    assert scope.read_truncated is False
