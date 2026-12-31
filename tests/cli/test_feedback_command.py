"""feedback CLI 聚合逻辑测试。"""

from __future__ import annotations

import json
from pathlib import Path

from tradingagents.cli.commands.feedback import (
    _aggregate_feedback,
    _load_feedback_documents,
)
from tradingagents.utils import I18n


def _write_feedback(run_dir: Path, items: list[dict]) -> None:
    out = run_dir / "outputs"
    out.mkdir(parents=True)
    (out / "data_feedback.json").write_text(
        json.dumps({"items": items}, ensure_ascii=False),
        encoding="utf-8",
    )


def test_feedback_cli_aggregates_and_excludes_unread(tmp_path):
    _write_feedback(
        tmp_path / "20261207_010000_aaaaaa",
        [
            {
                "status": "missing_capability",
                "priority": "high",
                "resolved_evidence_type": "peer_comparison",
                "suggestion": "Peer comparison multiples",
                "source_roles": ["fundamentals_analyst"],
            },
            {
                "status": "unread_existing",
                "priority": "high",
                "resolved_evidence_type": "fundamentals_raw_income",
                "suggestion": "Read income statement",
                "source_roles": ["fundamentals_analyst"],
            },
        ],
    )
    _write_feedback(
        tmp_path / "20261208_010000_bbbbbb",
        [
            {
                "status": "missing_capability",
                "priority": "high",
                "resolved_evidence_type": "peer_comparison",
                "suggestion": "Peer comparison multiples",
                "source_roles": ["risk_manager"],
            }
        ],
    )

    documents, scanned = _load_feedback_documents(
        tmp_path,
        since=None,
        until=None,
        i18n=I18n("en-US"),
    )
    report = _aggregate_feedback(
        documents,
        scanned=scanned,
        include_unread=False,
        limit=10,
    )

    assert report["runs_scanned"] == 2
    assert report["runs_with_feedback"] == 2
    assert report["items_total"] == 2
    assert report["items_excluded_unread"] == 1
    assert report["by_status"] == {"missing_capability": 2}
    peers = next(row for row in report["targets"] if row["target"] == "peer_comparison")
    assert peers["count"] == 2
    assert peers["high_priority"] == 2
    assert peers["run_ids"] == [
        "20261207_010000_aaaaaa",
        "20261208_010000_bbbbbb",
    ]
    assert peers["source_roles"] == ["fundamentals_analyst", "risk_manager"]
