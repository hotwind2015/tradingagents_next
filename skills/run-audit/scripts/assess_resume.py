#!/usr/bin/env python3
"""Assess whether a run can be resumed or is blocked by unavailable evidence.

This script is read-only. It combines:

- ``tradingagents status`` flow inference (phase/next_action/blocked roles);
- role ``consumes`` / ``produces`` from ``effective_config.yaml``;
- the evidence manifest and raw payloads;
- provider failure lines in ``run.log``;
- analysis-impacting report review issues;
- the local ``TRADINGAGENTS_VALIDATION_BLOCKING`` setting.

The output tells the calling skill whether ``run --resume`` is safe. It never
modifies the run, never edits ``.env``, and never changes validation settings.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

try:
    from tradingagents.run.flow_status import inspect_run
except Exception:  # pragma: no cover - only when the script is copied elsewhere
    inspect_run = None

SCHEMA_VERSION = "1"

_PROVIDER_FAILURE_MARKERS = (
    "data_fetch_aborted",
    "data_fetch_failed",
    "provider_failed",
    "证据数据获取失败",
    "无法获取必需的数据类型",
    "数据提供者",
    "分析已中止",
    "failed to fetch",
    "data fetch aborted",
    "evidence retrieval failed",
    "unable to fetch required evidence type",
)

_META_KEYS = {
    "schema_version",
    "symbol",
    "ticker",
    "name",
    "as_of_date",
    "as_of",
    "latest_date",
    "latest_data_date",
    "source",
    "provider",
    "method",
    "fetched_at",
    "currency",
    "unit",
    "units",
    "period",
    "periods",
    "period_format",
    "row_count",
    "sort",
    "statement_type",
    "freq",
    "frequency",
    "column_map",
}

_DATA_KEYS = (
    "values",
    "articles",
    "data",
    "records",
    "rows",
    "items",
    "holders",
    "transactions",
    "csv",
    "content",
    "prices",
    "ohlcv",
)

# Evidence types that make the report materially unreliable when absent.
# Social sentiment, insider data, and other secondary gaps should be disclosed
# in the report instead of blocking resume.
_CRITICAL_EVIDENCE_TYPES = {
    "market_raw_kline",
    "market_verified_snapshot",
    "market_indicators",
    "news_raw",
    "fundamentals_raw",
    "financials_raw",
}


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _load_yaml(path: Path) -> dict[str, Any]:
    try:
        import yaml

        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _field_value(entry: Any) -> Any:
    if isinstance(entry, dict) and "value" in entry:
        return entry.get("value")
    return entry


def _role_contracts(
    fields: dict[str, Any],
) -> tuple[set[str], set[str]]:
    """Return (consumes, produces) union across configured roles."""
    consumes: set[str] = set()
    produces: set[str] = set()
    for key, entry in fields.items():
        match = re.fullmatch(r"roles\.([^.]+)\.(consumes|produces)", str(key))
        if not match:
            continue
        values = _field_value(entry)
        if not isinstance(values, list):
            continue
        target = consumes if match.group(2) == "consumes" else produces
        target.update(str(item) for item in values if isinstance(item, str))
    return consumes, produces


def _market_hint(ticker: str | None) -> str:
    if not ticker:
        return "unknown"
    value = ticker.strip().upper()
    if value.endswith(".HK"):
        return "hk"
    if value.isdigit():
        if len(value) == 6:
            return "cn"
        if 4 <= len(value) <= 5:
            return "hk"
    return "us"


def _payload_empty(payload: Any) -> bool:
    if payload is None:
        return True
    if isinstance(payload, str):
        return not payload.strip()
    if isinstance(payload, (list, tuple, dict, set)):
        if len(payload) == 0:
            return True
    if not isinstance(payload, dict):
        return False

    data_parts = [payload[key] for key in _DATA_KEYS if key in payload]
    if data_parts:
        return all(_payload_empty(part) for part in data_parts)

    content = {
        key: value
        for key, value in payload.items()
        if key not in _META_KEYS
    }
    if not content:
        return True
    return all(value in (None, "", [], {}, ()) for value in content.values())


def _item_empty(run_dir: Path, item: dict[str, Any]) -> bool:
    metadata = item.get("metadata") or {}
    quality = metadata.get("quality_scores") or {}
    completeness = quality.get("completeness")
    if completeness == 0.0:
        return True
    raw_ref = item.get("raw_ref")
    if not raw_ref:
        return True
    raw = _load_json(run_dir / str(raw_ref))
    if not isinstance(raw, dict):
        return True
    return _payload_empty(raw.get("raw_payload"))


def _provider_failures(
    log_text: str,
    required_types: list[str],
) -> tuple[list[str], list[str]]:
    lines: list[str] = []
    failed_types: set[str] = set()
    for raw_line in log_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lowered = line.lower()
        if not any(marker.lower() in lowered for marker in _PROVIDER_FAILURE_MARKERS):
            continue
        if len(lines) < 20:
            lines.append(line[:320])
        for evidence_type in required_types:
            if evidence_type.lower() in lowered:
                failed_types.add(evidence_type)
    return lines, sorted(failed_types)


def _current_draft_digest(run_dir: Path) -> str | None:
    reporter = _load_json(run_dir / "outputs" / "report_generator.json")
    fields = reporter.get("fields") if isinstance(reporter, dict) else None
    if not isinstance(fields, dict):
        return None
    draft = fields.get("draft_report")
    if not isinstance(draft, str) or not draft:
        return None
    return hashlib.sha256(draft.encode("utf-8")).hexdigest()


def _review_draft_digest(review: dict[str, Any]) -> str | None:
    draft = review.get("draft")
    if isinstance(draft, dict):
        digest = draft.get("sha256")
        if isinstance(digest, str) and digest.strip():
            return digest.strip()
    for key in ("draft_sha256", "reviewed_draft_sha256"):
        digest = review.get(key)
        if isinstance(digest, str) and digest.strip():
            return digest.strip()
    return None


def _review_matches_current_draft(run_dir: Path, review: Any) -> bool:
    """Return False when a persisted review belongs to an older draft."""
    if not isinstance(review, dict):
        return True
    review_digest = _review_draft_digest(review)
    current_digest = _current_draft_digest(run_dir)
    if review_digest and current_digest:
        return review_digest == current_digest
    return True


def _analysis_impact_issues(run_dir: Path) -> list[dict[str, Any]]:
    review = _load_json(run_dir / "outputs" / "report_review.json")
    issues: Any = None
    if isinstance(review, dict) and _review_matches_current_draft(run_dir, review):
        issues = review.get("issues")
        if not isinstance(issues, list):
            nested = review.get("review")
            if isinstance(nested, dict):
                issues = nested.get("issues")
    if not isinstance(issues, list):
        pm = _load_json(run_dir / "outputs" / "project_manager.json")
        fields = pm.get("fields") if isinstance(pm, dict) else {}
        if isinstance(fields, dict) and _review_matches_current_draft(run_dir, fields):
            issues = fields.get("issues")
    if not isinstance(issues, list):
        return []
    return [
        issue
        for issue in issues
        if isinstance(issue, dict)
        and str(issue.get("impact") or "").lower() == "analysis"
    ]


def _validation_blocking_setting() -> tuple[str | None, bool]:
    value = os.environ.get("TRADINGAGENTS_VALIDATION_BLOCKING")
    if value is None:
        env_path = REPO_ROOT / ".env"
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if stripped.startswith("export "):
                    stripped = stripped[7:].strip()
                if stripped.startswith("#") or "=" not in stripped:
                    continue
                key, raw = stripped.split("=", 1)
                if key.strip() == "TRADINGAGENTS_VALIDATION_BLOCKING":
                    value = raw.strip().strip('"').strip("'")
                    break
        except OSError:
            value = None
    unsafe = str(value).strip().lower() in {"0", "false", "no", "off"}
    return value, unsafe


def _data_feedback_counts(run_dir: Path) -> dict[str, int]:
    payload = _load_json(run_dir / "outputs" / "data_feedback.json")
    items: Any = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return {}
    counts: dict[str, int] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or "unknown")
        counts[status] = counts.get(status, 0) + 1
    return counts


def assess_run(run_dir: str | Path) -> dict[str, Any]:
    run_path = Path(run_dir)
    if not run_path.is_dir():
        raise FileNotFoundError(f"Run directory not found: {run_path}")

    status = inspect_run(run_path) if inspect_run is not None else None
    phase = getattr(status, "phase", "unknown")
    run_status = getattr(status, "status", "unknown")
    next_action = getattr(status, "next_action", "unknown")
    blocked_roles = list(getattr(status, "blocked_roles", []) or [])
    last_error = getattr(status, "last_error", None)
    attempts = getattr(status, "attempts", {}) or {}
    ticker = getattr(status, "ticker", None)

    snapshot = _load_yaml(run_path / "effective_config.yaml")
    fields = snapshot.get("fields") or {}
    if not isinstance(fields, dict):
        fields = {}
    consumes, produces = _role_contracts(fields)
    required_types = sorted(consumes - produces)

    manifest = _load_json(run_path / "evidence_manifest.json") or {}
    items = manifest.get("items") if isinstance(manifest, dict) else []
    if not isinstance(items, list):
        items = []
    items = [item for item in items if isinstance(item, dict)]
    present_types = sorted(
        {str(item.get("evidence_type")) for item in items if item.get("evidence_type")}
    )
    missing_required = [
        evidence_type
        for evidence_type in required_types
        if evidence_type not in present_types
    ]

    empty_required: list[str] = []
    for evidence_type in required_types:
        if evidence_type not in present_types:
            continue
        typed = [
            item for item in items if item.get("evidence_type") == evidence_type
        ]
        if typed and all(_item_empty(run_path, item) for item in typed):
            empty_required.append(evidence_type)
    empty_required.sort()

    log_text = ""
    log_path = run_path / "run.log"
    try:
        log_text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    provider_lines, failed_types = _provider_failures(log_text, required_types)

    critical_types = set(_CRITICAL_EVIDENCE_TYPES)
    missing_critical = [
        evidence_type for evidence_type in missing_required
        if evidence_type in critical_types
    ]
    empty_critical = [
        evidence_type for evidence_type in empty_required
        if evidence_type in critical_types
    ]
    optional_gaps = sorted(
        (set(missing_required) | set(empty_required)) - critical_types
    )
    failed_critical = sorted(
        set(failed_types) & (set(missing_critical) | set(empty_critical))
    )

    report_review_payload = _load_json(run_path / "outputs" / "report_review.json")
    stale_report_review = (
        isinstance(report_review_payload, dict)
        and not _review_matches_current_draft(run_path, report_review_payload)
    )
    analysis_issues = _analysis_impact_issues(run_path)
    data_feedback = _data_feedback_counts(run_path)
    blocking_value, unsafe_blocking = _validation_blocking_setting()

    market = _market_hint(ticker)
    reasons: list[str] = []
    notes: list[str] = []

    if phase == "completed":
        resume_allowed = False
        recommended_action = "none"
        reasons.append("run is already complete; no resume is needed")
        if last_error and attempts.get("latest_status") == "failed":
            notes.append(
                "The final report exists but the latest review attempt failed; "
                "inspect report/review_history.json if the report may be stale."
            )
    elif unsafe_blocking:
        resume_allowed = False
        recommended_action = "stop_validation_override"
        reasons.append(
            "TRADINGAGENTS_VALIDATION_BLOCKING is disabled; restore the default "
            "blocking mode before resuming"
        )
    elif failed_critical:
        resume_allowed = False
        recommended_action = "stop_data_unavailable"
        reasons.append(
            "critical evidence could not be fetched: "
            + ", ".join(failed_critical)
        )
    elif empty_critical:
        resume_allowed = False
        recommended_action = "stop_empty_evidence"
        reasons.append(
            "critical evidence was returned empty: " + ", ".join(empty_critical)
        )
    elif analysis_issues:
        resume_allowed = False
        recommended_action = "ask_user_reanalysis"
        reasons.append(
            f"{len(analysis_issues)} report review issue(s) have impact=analysis"
        )
    elif market == "hk" and missing_critical and items:
        resume_allowed = False
        recommended_action = "stop_data_unavailable"
        reasons.append(
            "HK ticker has partial evidence and missing critical types: "
            + ", ".join(missing_critical)
        )
        notes.append(
            "For HK/Yahoo runs, prefer a fresh run only if the user explicitly "
            "wants to retry the provider; otherwise mark the ticker unsupported."
        )
    elif blocked_roles or next_action == "adjust":
        resume_allowed = True
        recommended_action = "adjust_then_resume"
        reasons.append(
            "blocked roles require adjust before resuming: "
            + ", ".join(blocked_roles or ["unknown"])
        )
    elif missing_critical:
        resume_allowed = True
        recommended_action = "resume_fetch_evidence"
        reasons.append(
            "missing critical evidence will be fetched on resume: "
            + ", ".join(missing_critical)
        )
        notes.append(
            "If the same critical evidence types are still missing after one "
            "resume, stop and treat the ticker as unsupported for v1.0."
        )
    elif next_action in {
        "run_reporter",
        "run_review",
        "finalize",
        "inspect_finalize_error",
    }:
        resume_allowed = True
        recommended_action = "fix_report_then_resume"
        reasons.append(f"next action is {next_action}; fix the report layer first")
    else:
        resume_allowed = True
        recommended_action = "resume"
        reasons.append(f"next action is {next_action}")

    if market == "hk" and recommended_action in {
        "stop_data_unavailable",
        "stop_empty_evidence",
        "resume_fetch_evidence",
    }:
        notes.append(
            "HK tickers on Yahoo frequently have incomplete fundamentals/news; "
            "prefer switching the provider chain or marking the ticker unsupported."
        )
    if unsafe_blocking:
        notes.append(
            "TRADINGAGENTS_VALIDATION_BLOCKING is disabled locally; do not use "
            "validation-only mode for release verification or to bypass a gate."
        )
    if data_feedback.get("missing_capability"):
        notes.append(
            f"data_feedback reports {data_feedback['missing_capability']} "
            "missing-capability item(s); distinguish optional gaps from missing "
            "required evidence types."
        )
    if optional_gaps:
        notes.append(
            "Optional evidence gaps should be disclosed in the report, not used "
            "to block resume: " + ", ".join(optional_gaps)
        )
    if stale_report_review:
        notes.append(
            "Ignored report_review.json issues because its draft sha256 does not "
            "match the current report_generator draft; PM review will run again "
            "on the current draft."
        )
    if not required_types:
        notes.append(
            "role consumes/produces were not found in effective_config.yaml; "
            "missing-evidence detection is limited."
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_path.name,
        "run_dir": str(run_path),
        "ticker": ticker,
        "market": market,
        "phase": phase,
        "status": run_status,
        "next_action": next_action,
        "last_error": last_error,
        "resume_allowed": resume_allowed,
        "recommended_action": recommended_action,
        "reasons": reasons,
        "notes": notes,
        "evidence": {
            "count": len(items),
            "required_types": required_types,
            "present_types": present_types,
            "missing_required": missing_required,
            "missing_critical": missing_critical,
            "empty_required": empty_required,
            "empty_critical": empty_critical,
            "optional_gaps": optional_gaps,
            "provider_failed_types": failed_types,
            "critical_failed_types": failed_critical,
        },
        "provider_error_lines": provider_lines,
        "blocked_roles": blocked_roles,
        "analysis_impact_issues": [
            {
                "issue_id": issue.get("issue_id"),
                "severity": issue.get("severity"),
                "problem": issue.get("problem"),
            }
            for issue in analysis_issues
        ],
        "data_feedback": data_feedback,
        "validation_blocking": {
            "value": blocking_value,
            "unsafe": unsafe_blocking,
        },
    }


def _format_text(result: dict[str, Any]) -> str:
    evidence = result["evidence"]
    lines = [
        f"Run: {result['run_id']}",
        f"Ticker: {result.get('ticker') or '-'} ({result['market']})",
        f"Phase: {result['phase']} / {result['status']}",
        f"Next action: {result['next_action']}",
        f"Resume allowed: {'yes' if result['resume_allowed'] else 'no'}",
        f"Recommended action: {result['recommended_action']}",
        f"Evidence: {evidence['count']} item(s)",
    ]
    if evidence["missing_critical"]:
        lines.append("Missing critical: " + ", ".join(evidence["missing_critical"]))
    if evidence["empty_critical"]:
        lines.append("Empty critical: " + ", ".join(evidence["empty_critical"]))
    if evidence["optional_gaps"]:
        lines.append("Optional gaps: " + ", ".join(evidence["optional_gaps"]))
    if evidence["provider_failed_types"]:
        lines.append(
            "Provider failed: " + ", ".join(evidence["provider_failed_types"])
        )
    if result["blocked_roles"]:
        lines.append("Blocked roles: " + ", ".join(result["blocked_roles"]))
    for reason in result["reasons"]:
        lines.append(f"Reason: {reason}")
    for note in result["notes"]:
        lines.append(f"Note: {note}")
    if result["last_error"]:
        lines.append(f"Last error: {result['last_error']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Assess whether a tradingagents run can be resumed."
    )
    parser.add_argument("run_dir", help="Path to the run directory")
    parser.add_argument(
        "--format",
        choices=["json", "text"],
        default="json",
        help="Output format (default: json)",
    )
    parser.add_argument(
        "--output",
        help="Optional path to write the JSON result",
    )
    args = parser.parse_args(argv)

    result = assess_run(args.run_dir)
    if args.output:
        Path(args.output).write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    if args.format == "text":
        print(_format_text(result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
