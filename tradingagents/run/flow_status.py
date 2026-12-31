"""只读的 run 流程状态推导。

该模块不执行角色、不修改 run 目录，只根据已有的证据清单、角色输出、
审核历史和最终报告推导当前阶段、失败点和建议下一步，供 CLI、skills 和
自动化流程测试复用。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from tradingagents.models.evidence import EvidenceManifest
from tradingagents.roles.base import RoleOutput

_SKIP_OUTPUTS = {
    "data_feedback",
    "orchestration_plan",
    "project_manager",
    "report_generator",
    "report_review",
}
_REVIEW_VERDICTS = {"approved", "needs_revision"}
_MISSING = object()


@dataclass
class RunFlowStatus:
    """一次 run 的只读流程快照。"""

    run_id: str
    run_dir: str
    ticker: str | None
    phase: str
    status: str
    next_action: str
    evidence: dict[str, Any] = field(default_factory=dict)
    roles: dict[str, Any] = field(default_factory=dict)
    reporter: dict[str, Any] = field(default_factory=dict)
    review: dict[str, Any] = field(default_factory=dict)
    final: dict[str, Any] = field(default_factory=dict)
    attempts: dict[str, Any] = field(default_factory=dict)
    blocked_roles: list[str] = field(default_factory=list)
    last_error: str | None = None
    artifacts: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _read_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _read_role(path: Path) -> RoleOutput | None:
    payload = _read_json(path)
    if not isinstance(payload, dict):
        return None
    try:
        return RoleOutput.model_validate(payload)
    except Exception:
        return None


def _expected_roles(outputs_dir: Path, role_outputs: dict[str, RoleOutput]) -> list[str]:
    plan = _read_json(outputs_dir / "orchestration_plan.json")
    if isinstance(plan, dict):
        order = plan.get("analyst_order")
        if isinstance(order, list) and all(isinstance(item, str) for item in order):
            return list(order)
        levels = plan.get("dependency_levels")
        if isinstance(levels, list):
            flattened = [
                item
                for level in levels
                if isinstance(level, list)
                for item in level
                if isinstance(item, str)
            ]
            if flattened:
                return flattened
    return sorted(set(role_outputs) - _SKIP_OUTPUTS)


def _role_validation(output: RoleOutput | None) -> tuple[str, bool | None]:
    if output is None:
        return "missing", None
    fields = output.fields or {}
    data_refs = fields.get("data_ref_validation") or {}
    rules = fields.get("rule_validation") or {}
    status = data_refs.get("status") or rules.get("status") or "unknown"
    allowed_values = [
        value
        for value in (
            data_refs.get("downstream_allowed"),
            rules.get("downstream_allowed"),
        )
        if isinstance(value, bool)
    ]
    allowed = all(allowed_values) if allowed_values else None
    return str(status), allowed


def _load_history(run_dir: Path) -> dict[str, Any]:
    payload = _read_json(run_dir / "report" / "review_history.json")
    return payload if isinstance(payload, dict) else {}


def _latest_attempt(history: dict[str, Any], report_review: dict[str, Any]) -> dict[str, Any]:
    attempts = history.get("attempts")
    if isinstance(attempts, list) and attempts:
        latest = attempts[-1]
        if isinstance(latest, dict):
            return latest
    if isinstance(report_review, dict):
        return {
            "attempt": report_review.get("attempt"),
            "status": report_review.get("status"),
            "review_id": report_review.get("review_id"),
        }
    return {}


def _last_error(report_review: dict[str, Any], latest_attempt: dict[str, Any]) -> str | None:
    errors = report_review.get("validation_errors")
    if isinstance(errors, list) and errors:
        return "; ".join(str(item) for item in errors)
    error = report_review.get("error")
    if isinstance(error, str) and error.strip():
        return error.strip()
    warnings = report_review.get("warnings")
    if isinstance(warnings, list) and warnings:
        return "; ".join(str(item) for item in warnings)
    if latest_attempt.get("status") == "failed":
        return "report attempt failed; inspect report/review_history.json"
    return None


def _final_artifact(run_dir: Path, history: dict[str, Any], report_review: dict[str, Any]) -> dict[str, Any]:
    final = history.get("final")
    if isinstance(final, dict) and final.get("path"):
        path = Path(str(final["path"]))
        return {
            "ready": path.exists(),
            "path": str(path),
            "sha256": final.get("sha256"),
            "review_id": final.get("review_id"),
            "attempt": final.get("attempt"),
        }
    final = report_review.get("final")
    if isinstance(final, dict) and final.get("path"):
        path = Path(str(final["path"]))
        return {
            "ready": path.exists(),
            "path": str(path),
            "sha256": final.get("sha256"),
            "review_id": report_review.get("review_id"),
            "attempt": report_review.get("attempt"),
        }
    return {"ready": False, "path": "", "sha256": "", "review_id": None, "attempt": None}


def inspect_run(run_dir: str | Path) -> RunFlowStatus:
    """读取 run 目录并返回流程状态快照。"""
    run_path = Path(run_dir)
    run_id = run_path.name
    manifest_path = run_path / "evidence_manifest.json"
    manifest = None
    if manifest_path.exists():
        try:
            manifest = EvidenceManifest.model_validate_json(
                manifest_path.read_text(encoding="utf-8")
            )
        except Exception:
            manifest = None

    outputs_dir = run_path / "outputs"
    role_outputs: dict[str, RoleOutput] = {}
    if outputs_dir.exists():
        for path in sorted(outputs_dir.glob("*.json")):
            if path.stem in _SKIP_OUTPUTS:
                continue
            output = _read_role(path)
            if output is not None:
                role_outputs[path.stem] = output

    expected_roles = _expected_roles(outputs_dir, role_outputs)
    roles: dict[str, Any] = {}
    blocked_roles: list[str] = []
    completed_roles: list[str] = []
    for role_id in expected_roles:
        output = role_outputs.get(role_id)
        validation_status, allowed = _role_validation(output)
        present = output is not None
        if present:
            completed_roles.append(role_id)
        if allowed is False:
            blocked_roles.append(role_id)
        roles[role_id] = {
            "present": present,
            "validation_status": validation_status,
            "downstream_allowed": allowed,
        }

    reporter_output = _read_role(outputs_dir / "report_generator.json")
    reporter_draft = ""
    if reporter_output is not None:
        reporter_draft = str((reporter_output.fields or {}).get("draft_report") or "")
    reporter = {
        "ready": bool(reporter_draft.strip()),
        "chars": len(reporter_draft),
        "path": str(outputs_dir / "report_generator.json"),
    }

    review_output = _read_role(outputs_dir / "project_manager.json")
    review_fields = (review_output.fields or {}) if review_output is not None else {}
    verdict = review_fields.get("verdict")
    review = {
        "ready": verdict in _REVIEW_VERDICTS,
        "verdict": verdict,
        "review_schema_version": review_fields.get("review_schema_version"),
        "issue_count": len(review_fields.get("issues") or []),
        "path": str(outputs_dir / "project_manager.json"),
    }

    history = _load_history(run_path)
    report_review = _read_json(run_path / "outputs" / "report_review.json")
    if not isinstance(report_review, dict):
        report_review = {}
    latest_attempt = _latest_attempt(history, report_review)
    final = _final_artifact(run_path, history, report_review)
    attempts = {
        "count": len(history.get("attempts") or []) if isinstance(history.get("attempts"), list) else 0,
        "latest_status": latest_attempt.get("status"),
        "latest_attempt": latest_attempt.get("attempt"),
        "latest_review_id": latest_attempt.get("review_id"),
        "history_path": str(run_path / "report" / "review_history.json"),
    }
    last_error = _last_error(report_review, latest_attempt)

    evidence = {
        "ready": manifest is not None,
        "count": len(manifest.items) if manifest is not None else 0,
        "types": sorted({item.evidence_type for item in manifest.items})
        if manifest is not None
        else [],
        "path": str(manifest_path),
    }
    ticker = manifest.ticker if manifest is not None else None

    missing_roles = [role for role in expected_roles if role not in completed_roles]
    phase = "created"
    status = "pending"
    next_action = "fetch_evidence"

    if manifest is not None:
        if not expected_roles or missing_roles:
            phase = "analysts"
            status = "in_progress" if completed_roles else "pending"
            next_action = "run_analysts"
        elif blocked_roles:
            phase = "analysts"
            status = "failed"
            next_action = "adjust"
        elif not reporter["ready"]:
            phase = "reporter"
            status = "in_progress"
            next_action = "run_reporter"
        elif not review["ready"]:
            phase = "review"
            status = "failed" if latest_attempt.get("status") == "failed" else "in_progress"
            next_action = "run_review"
        elif not final["ready"]:
            phase = "finalize"
            if latest_attempt.get("status") == "failed":
                status = "failed"
                next_action = "inspect_finalize_error"
            else:
                status = "in_progress"
                next_action = "finalize"
        else:
            phase = "completed"
            status = "completed"
            next_action = "complete"

    artifacts = {
        "manifest": str(manifest_path),
        "outputs_dir": str(outputs_dir),
        "report_dir": str(run_path / "report"),
        "report_review": str(outputs_dir / "report_review.json"),
        "history": str(run_path / "report" / "review_history.json"),
    }

    return RunFlowStatus(
        run_id=run_id,
        run_dir=str(run_path),
        ticker=ticker,
        phase=phase,
        status=status,
        next_action=next_action,
        evidence=evidence,
        roles=roles,
        reporter=reporter,
        review=review,
        final=final,
        attempts=attempts,
        blocked_roles=blocked_roles,
        last_error=last_error,
        artifacts=artifacts,
    )
