#!/usr/bin/env python3
"""Drive one ticker through the existing tradingagents CLI and audit scripts.

The script is a thin orchestrator over stable project entry points:

- ``tradingagents run`` / ``tradingagents run --resume``
- ``tradingagents validation --suggest-corrections``
- ``tradingagents adjust --file``
- ``tradingagents status`` (via ``tradingagents.run.flow_status``)
- ``skills/run-audit/scripts/assess_resume.py``
- ``skills/report-finalize-triage/scripts/audit_report_finalize.py``

When ``--runs-dir`` is given, child commands receive
``TRADINGAGENTS_RUNS_DIR`` so ``run``/``resume``/``adjust`` use the same dir.

It never runs providers or LLM calls itself, never edits ``.env``, never sets
``TRADINGAGENTS_VALIDATION_BLOCKING=0`` and never uses ``--allow-unverified``
or V-005 exemptions.  Unambiguous correction suggestions may be applied only
when the caller passes ``--auto-apply``; everything that requires a human
decision stops the pipeline and reports candidate files and reasons.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tradingagents.config.languages import normalize_language  # noqa: E402
from tradingagents.run.adjustments import TEXT_FIELDS  # noqa: E402
from tradingagents.run.flow_status import inspect_run  # noqa: E402

SCHEMA_VERSION = "1"
SUPPORTED_MARKETS = {"us", "cn"}
_SKIP_OUTPUTS = {
    "data_feedback",
    "orchestration_plan",
    "project_manager",
    "report_generator",
    "report_review",
}
_CN_SUFFIXES = (".SH", ".SZ", ".BJ")


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {name} from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _assess_module() -> Any:
    return _load_module(
        "assess_resume",
        REPO_ROOT / "skills" / "run-audit" / "scripts" / "assess_resume.py",
    )


def _report_audit_module() -> Any:
    return _load_module(
        "audit_report_finalize",
        REPO_ROOT
        / "skills"
        / "report-finalize-triage"
        / "scripts"
        / "audit_report_finalize.py",
    )


def _now_stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _detect_market(ticker: str) -> str:
    value = ticker.strip().upper()
    if value.endswith(".HK"):
        return "hk"
    for suffix in _CN_SUFFIXES:
        if value.endswith(suffix):
            return "cn"
    if value.isdigit():
        if len(value) == 6:
            return "cn"
        if 4 <= len(value) <= 5:
            return "hk"
        return "unknown"
    # US tickers are letters, optionally with a dot/class suffix (BRK.B, BF-B).
    if value.isalpha():
        return "us"
    if all(char.isalpha() or char in ".-" for char in value) and any(
        char.isalpha() for char in value
    ):
        return "us"
    return "unknown"


def _market_defaults(market: str) -> tuple[str, str]:
    if market == "cn":
        return "config/default_cn.yaml", "zh-CN"
    return "config/default.yaml", "en-US"


def resolve_target(
    ticker: str,
    *,
    market: str | None = None,
    config: str | None = None,
    lang: str | None = None,
    set_args: list[str] | None = None,
) -> dict[str, Any]:
    """Resolve ticker -> market/config/language suggestion and run command."""
    raw = str(ticker or "").strip()
    if not raw:
        raise ValueError("ticker is required")
    normalized = raw.upper()
    detected = str(market).strip().lower() if market else _detect_market(normalized)
    if detected not in {"us", "cn", "hk", "unknown"}:
        raise ValueError(f"unknown market: {market}")
    default_config, default_lang = _market_defaults(detected)
    chosen_config = str(config or default_config)
    chosen_lang = normalize_language(lang or default_lang)
    config_path = Path(chosen_config)
    if not config_path.is_absolute():
        config_path = REPO_ROOT / config_path
    warnings: list[str] = []
    supported = detected in SUPPORTED_MARKETS
    reason = ""
    if detected == "hk":
        supported = False
        reason = (
            "HK/Yahoo data gaps are a known v1.0 limitation; this pipeline "
            "does not run HK tickers. Mark the ticker unsupported or use a "
            "non-HK listing."
        )
    elif detected == "unknown":
        supported = False
        reason = (
            "cannot determine the market from the ticker; confirm the ticker "
            "and market with the user before running (A-share: 6 digits; "
            "US: letters; HK: .HK or 4-5 digits)"
        )
    elif not config_path.is_file():
        supported = False
        reason = f"config file not found: {chosen_config}"
    elif detected == "cn" and chosen_lang != "zh-CN":
        warnings.append(
            "cross-language report (A-share ticker with non zh-CN language) "
            "is not recommended; confirm with the user"
        )
    elif detected == "us" and chosen_lang != "en-US":
        warnings.append(
            "cross-language report (US ticker with non en-US language) is "
            "not recommended; confirm with the user"
        )

    run_command = [
        sys.executable,
        "-m",
        "tradingagents.cli.main",
        "--lang",
        chosen_lang,
        "run",
        "--ticker",
        normalized,
        "--config",
        chosen_config,
    ]
    for item in set_args or []:
        run_command.extend(["--set", str(item)])
    return {
        "ticker": normalized,
        "market": detected,
        "supported": supported,
        "config": chosen_config,
        "lang": chosen_lang,
        "run_command": run_command,
        "set_args": [str(item) for item in (set_args or [])],
        "warnings": warnings,
        "reason": reason,
    }


def _read_env_setting(key: str) -> str | None:
    value = os.environ.get(key)
    if value is not None:
        return value
    env_path = REPO_ROOT / ".env"
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("export "):
            stripped = stripped[7:].strip()
        if stripped.startswith("#") or "=" not in stripped:
            continue
        name, raw = stripped.split("=", 1)
        if name.strip() == key:
            return raw.strip().strip('"').strip("'")
    return None


def preflight() -> dict[str, Any]:
    """Check the allowed local settings before starting a run."""
    raw_blocking = _read_env_setting("TRADINGAGENTS_VALIDATION_BLOCKING")
    unsafe = str(raw_blocking).strip().lower() in {"0", "false", "no", "off"}
    notes: list[str] = []
    if raw_blocking is None:
        notes.append(
            "TRADINGAGENTS_VALIDATION_BLOCKING is unset; default blocking "
            "mode is assumed"
        )
    if unsafe:
        notes.append(
            "TRADINGAGENTS_VALIDATION_BLOCKING is disabled; restore blocking "
            "mode before running (never use validation-only mode here)"
        )
    return {
        "ok": not unsafe,
        "validation_blocking": raw_blocking,
        "unsafe": unsafe,
        "notes": notes,
    }


def _env_for_runs(runs_dir: Path | None) -> dict[str, str]:
    env = dict(os.environ)
    if runs_dir is not None:
        env["TRADINGAGENTS_RUNS_DIR"] = str(Path(runs_dir).resolve())
    return env


def _default_runner(cmd: list[str], env: dict[str, str]) -> int:
    completed = subprocess.run(cmd, cwd=str(REPO_ROOT), env=env, check=False)
    return int(completed.returncode)


def _snapshot_run_dirs(runs_dir: Path) -> set[str]:
    if not runs_dir.is_dir():
        return set()
    return {child.name for child in runs_dir.iterdir() if child.is_dir()}


def _discover_run(
    runs_dir: Path,
    before: set[str],
    ticker: str,
) -> str | None:
    if not runs_dir.is_dir():
        return None
    after = _snapshot_run_dirs(runs_dir)
    new_dirs = sorted(after - before)
    if not new_dirs:
        return None
    for name in new_dirs:
        manifest = runs_dir / name / "evidence_manifest.json"
        if manifest.is_file():
            try:
                payload = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                payload = {}
            if str(payload.get("ticker") or "").upper() == ticker.upper():
                return name
    return new_dirs[-1]


def _cli_cmd(runs_dir: Path | None, *args: str) -> list[str]:
    cmd = [sys.executable, "-m", "tradingagents.cli.main"]
    cmd.extend(str(arg) for arg in args)
    return cmd


def _is_auto_adjustment(item: Any) -> bool:
    """Whether a validation suggestion is unambiguous enough to auto-apply."""
    if not isinstance(item, dict):
        return False
    if item.get("allow_unverified") or item.get("confirmed") is False:
        return False
    role = item.get("role") or item.get("role_id")
    if not role or not str(item.get("reason") or "").strip():
        return False
    fields_map = item.get("fields")
    if isinstance(fields_map, dict):
        return bool(fields_map) and bool(item.get("ref_id"))
    field = str(item.get("field") or "")
    if not field:
        return False
    new_value = item.get("new_value", item.get("new"))
    if new_value is None or str(new_value) == "":
        return False
    if field in TEXT_FIELDS:
        return bool(str(item.get("old_text") or "").strip())
    return bool(item.get("ref_id"))


def split_suggestions(suggestions: dict[str, Any]) -> dict[str, Any]:
    """Split a suggestions file into auto-safe adjustments and human items."""
    raw_adjustments = suggestions.get("adjustments")
    if not isinstance(raw_adjustments, list):
        raw_adjustments = []
    auto_items = [item for item in raw_adjustments if _is_auto_adjustment(item)]
    skipped = [item for item in raw_adjustments if item not in auto_items]
    manual = list(suggestions.get("manual_review") or [])
    manual.extend(skipped)
    return {
        "auto": auto_items,
        "manual": manual,
        "report_fixes": list(suggestions.get("report_fixes") or []),
    }


def collect_run_stats(run_dir: Path) -> dict[str, Any]:
    """Summarize data_refs and rule warnings from existing role outputs."""
    totals = {"verified": 0, "partial": 0, "rejected": 0, "exempted": 0}
    per_role: dict[str, Any] = {}
    warnings = 0
    outputs_dir = run_dir / "outputs"
    if outputs_dir.is_dir():
        for path in sorted(outputs_dir.glob("*.json")):
            if path.stem in _SKIP_OUTPUTS:
                continue
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            fields = payload.get("fields") if isinstance(payload, dict) else None
            if not isinstance(fields, dict):
                continue
            drift = fields.get("data_ref_validation")
            if not isinstance(drift, dict):
                continue
            counts = {
                key: len(drift.get(key) or [])
                for key in ("verified", "partial", "rejected", "exempted")
            }
            for key in totals:
                totals[key] += counts[key]
            per_role[path.stem] = {
                "status": drift.get("status"),
                "downstream_allowed": drift.get("downstream_allowed"),
                **counts,
            }
            warnings += len(drift.get("warnings") or [])
            rules = fields.get("rule_validation")
            if isinstance(rules, dict):
                warnings += len(rules.get("issues") or [])
    return {"data_refs": totals, "roles": per_role, "warnings": warnings}


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def _initial_result(target: dict[str, Any], runs_dir: Path) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "planned",
        "reason": "not_started",
        "ticker": target["ticker"],
        "market": target["market"],
        "config": target["config"],
        "lang": target["lang"],
        "set_args": target.get("set_args") or [],
        "runs_dir": str(runs_dir),
        "run_id": None,
        "run_dir": None,
        "report_path": None,
        "cycles": [],
        "adjustments_applied": [],
        "manual_review": [],
        "artifacts": {},
        "stats": None,
        "warnings": list(target.get("warnings") or []),
        "next_steps": [],
        "message": "",
    }


def _run_resume_command(
    target: dict[str, Any],
    run_id: str,
    runs_dir: Path,
    runner: Callable[[list[str], dict[str, str]], int],
    env: dict[str, str],
) -> int:
    cmd = _cli_cmd(
        runs_dir,
        "--lang",
        target["lang"],
        "run",
        "--resume",
        run_id,
        "--config",
        target["config"],
    )
    for item in target.get("set_args") or []:
        cmd.extend(["--set", str(item)])
    return runner(cmd, env)


def _finalize_result(
    result: dict[str, Any],
    *,
    status: str,
    reason: str,
    message: str,
    next_steps: list[str] | None = None,
) -> dict[str, Any]:
    result["status"] = status
    result["reason"] = reason
    result["message"] = message
    result["next_steps"] = next_steps or []
    run_dir_value = result.get("run_dir")
    if run_dir_value:
        run_dir = Path(str(run_dir_value))
        if run_dir.is_dir():
            result["stats"] = collect_run_stats(run_dir)
            result["artifacts"]["stats"] = result["stats"]
            if result.get("report_path") is None:
                try:
                    flow = inspect_run(run_dir)
                    if flow.final.get("ready"):
                        result["report_path"] = flow.final.get("path")
                except Exception:
                    pass
            stamp = _now_stamp()
            json_path = run_dir / f"full_run_summary_{stamp}.json"
            md_path = run_dir / f"full_run_summary_{stamp}.md"
            result["artifacts"]["summary_json"] = str(json_path)
            result["artifacts"]["summary_md"] = str(md_path)
            _write_json(json_path, result)
            md_path.write_text(render_summary_markdown(result), encoding="utf-8")
    return result


def run_pipeline(
    ticker: str,
    *,
    market: str | None = None,
    config: str | None = None,
    lang: str | None = None,
    set_args: list[str] | None = None,
    runs_dir: str | Path | None = None,
    auto_apply: bool = False,
    max_cycles: int = 3,
    dry_run: bool = False,
    runner: Callable[[list[str], dict[str, str]], int] | None = None,
) -> dict[str, Any]:
    """Run/repair one ticker through the existing CLI and audit scripts."""
    runs_path = (
        Path(runs_dir)
        if runs_dir is not None
        else Path(_read_env_setting("TRADINGAGENTS_RUNS_DIR") or "runs")
    )
    if not runs_path.is_absolute():
        runs_path = (REPO_ROOT / runs_path).resolve()
    target = resolve_target(
        ticker,
        market=market,
        config=config,
        lang=lang,
        set_args=set_args,
    )
    result = _initial_result(target, runs_path)
    pre = preflight()
    result["preflight"] = pre

    if not pre["ok"]:
        return _finalize_result(
            result,
            status="stopped",
            reason="stop_validation_override",
            message=(
                "TRADINGAGENTS_VALIDATION_BLOCKING is disabled; restore "
                "default blocking mode before running"
            ),
        )
    if not target["supported"]:
        return _finalize_result(
            result,
            status="stopped",
            reason="unsupported_or_ambiguous_target",
            message=target["reason"],
            next_steps=[
                "Confirm ticker and market with the user (A-share: 6 digits; "
                "US: letters; HK: not supported in v1.0)",
            ],
        )
    if dry_run:
        return _finalize_result(
            result,
            status="planned",
            reason="dry_run",
            message="dry-run: planned commands only; no run executed",
            next_steps=["Run without --dry-run after confirming the plan"],
        )

    exec_runner = runner or _default_runner
    env = _env_for_runs(runs_path)
    before = _snapshot_run_dirs(runs_path)
    result["commands"] = {"run": target["run_command"]}
    rc = exec_runner(list(target["run_command"]), env)
    result["initial_exit_code"] = rc
    run_id = _discover_run(runs_path, before, target["ticker"])
    if not run_id:
        return _finalize_result(
            result,
            status="stopped",
            reason="run_failed",
            message=(
                f"run command exited with code {rc} and no new run directory "
                f"was found under {runs_path}"
            ),
        )
    run_dir = runs_path / run_id
    result["run_id"] = run_id
    result["run_dir"] = str(run_dir)

    assessment_mod = _assess_module()
    fetch_resume_used = False
    completed = False
    for cycle in range(1, max(1, max_cycles) + 1):
        flow = inspect_run(run_dir)
        if flow.phase == "completed":
            completed = True
            result["report_path"] = flow.final.get("path") or result.get("report_path")
            break
        assessment = assessment_mod.assess_run(run_dir)
        action = assessment.get("recommended_action")
        cycle_record: dict[str, Any] = {
            "cycle": cycle,
            "phase": flow.phase,
            "next_action": flow.next_action,
            "recommended_action": action,
            "resume_allowed": assessment.get("resume_allowed"),
        }
        result["cycles"].append(cycle_record)

        if action == "stop_validation_override":
            return _finalize_result(
                result,
                status="stopped",
                reason="stop_validation_override",
                message="TRADINGAGENTS_VALIDATION_BLOCKING is disabled; restore blocking mode",
            )
        if action in {"stop_data_unavailable", "stop_empty_evidence"}:
            missing = assessment.get("evidence", {})
            return _finalize_result(
                result,
                status="stopped",
                reason=str(action),
                message=(
                    "critical evidence is unavailable/empty: "
                    f"missing={missing.get('missing_critical')} "
                    f"empty={missing.get('empty_critical')}"
                ),
                next_steps=[
                    "Report the missing evidence types; recommend switching "
                    "provider chain or marking the ticker unsupported; do not loop resume",
                ],
            )
        if action == "ask_user_reanalysis":
            issues = assessment.get("analysis_impact_issues") or []
            return _finalize_result(
                result,
                status="stopped",
                reason="ask_user_reanalysis",
                message=(
                    f"PM review has {len(issues)} impact=analysis issue(s); "
                    "the user must decide whether to re-run analysts"
                ),
                next_steps=[
                    "Show the impact=analysis issues to the user; do not "
                    "patch over them with text corrections",
                ],
            )

        if action == "adjust_then_resume":
            suggestions_path = run_dir / f"suggestions_{_now_stamp()}.json"
            validation_json = run_dir / f"validation_full_{_now_stamp()}.json"
            cmd = _cli_cmd(
                runs_path,
                "--lang",
                target["lang"],
                "validation",
                "--run-id",
                run_id,
                "--runs-dir",
                str(runs_path),
                "--format",
                "json",
                "--output",
                str(validation_json),
                "--suggest-corrections",
                str(suggestions_path),
            )
            exec_runner(cmd, env)
            result["artifacts"]["validation_summary"] = str(validation_json)
            result["artifacts"]["suggestions"] = str(suggestions_path)
            if not suggestions_path.is_file():
                return _finalize_result(
                    result,
                    status="stopped",
                    reason="suggestions_missing",
                    message=(
                        "validation did not produce a suggestions file; "
                        "inspect validation output manually"
                    ),
                )
            suggestions = json.loads(suggestions_path.read_text(encoding="utf-8"))
            split = split_suggestions(suggestions)
            cycle_record["manual_review_count"] = len(split["manual"])
            cycle_record["auto_adjust_count"] = len(split["auto"])
            if not auto_apply:
                return _finalize_result(
                    result,
                    status="stopped",
                    reason="confirmation_required",
                    message=(
                        f"validation suggests {len(split['auto'])} automatic "
                        f"adjustment(s) and {len(split['manual'])} manual-review "
                        "item(s); review the suggestions file and re-run with "
                        "--auto-apply after user confirmation"
                    ),
                    next_steps=[
                        f"Review {suggestions_path}; classify each rejection per "
                        "AGENTS.md §6.0.1 before deciding adjust vs program bug",
                        "If the user approves the unambiguous adjustments, run "
                        "again with --auto-apply (manual_review items still stop)",
                    ],
                )
            manual = split["manual"]
            if manual:
                result["manual_review"] = manual
            if split["auto"]:
                auto_file = run_dir / f"full_run_adjust_{_now_stamp()}.json"
                _write_json(
                    auto_file,
                    {
                        "schema_version": "1",
                        "run_id": run_id,
                        "adjustments": split["auto"],
                    },
                )
                result["artifacts"]["adjustments_file"] = str(auto_file)
                preview_cmd = _cli_cmd(
                    runs_path,
                    "--lang",
                    target["lang"],
                    "adjust",
                    "--run-id",
                    run_id,
                    "--file",
                    str(auto_file),
                    "--dry-run",
                )
                exec_runner(preview_cmd, env)
                apply_cmd = _cli_cmd(
                    runs_path,
                    "--lang",
                    target["lang"],
                    "adjust",
                    "--run-id",
                    run_id,
                    "--file",
                    str(auto_file),
                    "--author",
                    "full-run-skill",
                )
                apply_rc = exec_runner(apply_cmd, env)
                if apply_rc != 0:
                    return _finalize_result(
                        result,
                        status="stopped",
                        reason="adjust_failed",
                        message=(
                            f"adjust --file exited with code {apply_rc}; "
                            f"inspect {auto_file}"
                        ),
                    )
                result["adjustments_applied"].extend(split["auto"])
            if manual:
                return _finalize_result(
                    result,
                    status="stopped",
                    reason="manual_review_required",
                    message=(
                        f"{len(manual)} rejection(s) need a human decision "
                        "(unit/value ambiguity, heuristic candidates, or a "
                        "possible validator false-reject); automatic items "
                        f"applied: {len(split['auto'])}"
                    ),
                    next_steps=[
                        f"Inspect {suggestions_path} and classify each item "
                        "per AGENTS.md §6.0.1",
                        "Apply user-confirmed manual_review items with adjust "
                        "--file, or register a bug report with the dev session; "
                        "then resume the pipeline",
                    ],
                )
            if not split["auto"]:
                return _finalize_result(
                    result,
                    status="stopped",
                    reason="no_automatic_adjustments",
                    message=(
                        "roles are blocked but validation produced no automatic "
                        "or manual-review items; inspect validation output"
                    ),
                )
            # Re-evaluate after applying automatic adjustments.
            flow = inspect_run(run_dir)
            assessment = assessment_mod.assess_run(run_dir)
            action = assessment.get("recommended_action")
            cycle_record["post_adjust_action"] = action
            if action == "adjust_then_resume":
                return _finalize_result(
                    result,
                    status="stopped",
                    reason="adjust_incomplete",
                    message=(
                        "some rejected refs remain after automatic adjustments; "
                        f"inspect {suggestions_path}"
                    ),
                )

        if flow.phase == "completed":
            completed = True
            result["report_path"] = flow.final.get("path") or result.get("report_path")
            break

        if flow.next_action == "inspect_finalize_error":
            audit_mod = _report_audit_module()
            audit, fix_file = audit_mod.audit_run(run_dir)
            stamp = _now_stamp()
            audit_path = run_dir / f"report_fix_audit_{stamp}.json"
            fix_path = run_dir / f"fix_report_{stamp}.json"
            _write_json(audit_path, audit)
            _write_json(fix_path, fix_file)
            result["artifacts"]["report_audit"] = str(audit_path)
            result["artifacts"]["report_fix_file"] = str(fix_path)
            audit_status = audit.get("status")
            cycle_record["report_audit_status"] = audit_status
            fixes = fix_file.get("adjustments") or []
            if audit_status == "needs_reanalysis":
                return _finalize_result(
                    result,
                    status="stopped",
                    reason="ask_user_reanalysis",
                    message="report review has impact=analysis issues; user must decide",
                    next_steps=[f"Inspect {audit_path}"],
                )
            if audit_status != "fixable" or not fixes:
                return _finalize_result(
                    result,
                    status="stopped",
                    reason="manual_review_required",
                    message=(
                        "finalize errors need manual review (missing sections, "
                        "unrecognized citations, forbidden wording, or missing "
                        "disclosures); automatic text fixes are not available"
                    ),
                    next_steps=[
                        f"Inspect {audit_path} and {fix_path}",
                        "Use report-finalize-triage guidance for text-only "
                        "fixes or ask the user for re-analysis",
                    ],
                )
            if not auto_apply:
                return _finalize_result(
                    result,
                    status="stopped",
                    reason="confirmation_required",
                    message=(
                        f"report finalize triage produced {len(fixes)} draft "
                        "text correction(s); review and re-run with --auto-apply "
                        "after user confirmation"
                    ),
                    next_steps=[f"Review {fix_path} and dry-run the adjustments"],
                )
            preview_cmd = _cli_cmd(
                runs_path,
                "--lang",
                target["lang"],
                "adjust",
                "--run-id",
                run_id,
                "--file",
                str(fix_path),
                "--dry-run",
            )
            exec_runner(preview_cmd, env)
            apply_cmd = _cli_cmd(
                runs_path,
                "--lang",
                target["lang"],
                "adjust",
                "--run-id",
                run_id,
                "--file",
                str(fix_path),
                "--author",
                "full-run-skill",
            )
            apply_rc = exec_runner(apply_cmd, env)
            if apply_rc != 0:
                return _finalize_result(
                    result,
                    status="stopped",
                    reason="adjust_failed",
                    message=(
                        f"adjust --file exited with code {apply_rc}; "
                        f"inspect {fix_path}"
                    ),
                )
            result["adjustments_applied"].extend(fixes)
            flow = inspect_run(run_dir)
            assessment = assessment_mod.assess_run(run_dir)
            action = assessment.get("recommended_action")

        if action == "resume_fetch_evidence":
            if fetch_resume_used:
                return _finalize_result(
                    result,
                    status="stopped",
                    reason="stop_data_unavailable",
                    message=(
                        "critical evidence is still missing after one "
                        "fetching resume; stop instead of looping"
                    ),
                )
            fetch_resume_used = True

        latest = assess_resume_or_none(assessment_mod, run_dir)
        if latest is None:
            return _finalize_result(
                result,
                status="stopped",
                reason="assessment_failed",
                message="could not assess run resume state",
            )
        if not latest.get("resume_allowed"):
            return _finalize_result(
                result,
                status="stopped",
                reason=str(latest.get("recommended_action") or "resume_blocked"),
                message="resume gate refused another resume: "
                + "; ".join(str(item) for item in latest.get("reasons") or []),
            )
        cycle_record["resume_recommended_action"] = latest.get("recommended_action")
        resume_rc = _run_resume_command(target, run_id, runs_path, exec_runner, env)
        cycle_record["resume_exit_code"] = resume_rc

    if not completed:
        flow = inspect_run(run_dir)
        if flow.phase == "completed":
            completed = True
            result["report_path"] = flow.final.get("path") or result.get("report_path")

    if completed:
        flow = inspect_run(run_dir)
        result["report_path"] = flow.final.get("path") or result.get("report_path")
        return _finalize_result(
            result,
            status="completed",
            reason="completed",
            message="run completed and final report is ready",
            next_steps=[
                "Deliver the final report path, validation summary and audit "
                "trail to the user",
            ],
        )
    return _finalize_result(
        result,
        status="stopped",
        reason="max_cycles_reached",
        message=f"pipeline stopped after {max_cycles} cycle(s) without a final report",
        next_steps=[
            "Inspect status/validation/run.log and decide the next step with "
            "the user (do not loop resume)",
        ],
    )


def assess_resume_or_none(module: Any, run_dir: Path) -> dict[str, Any] | None:
    try:
        return module.assess_run(run_dir)
    except Exception:
        return None


def render_summary_markdown(result: dict[str, Any]) -> str:
    lines = [
        f"# Full-run summary: {result.get('ticker') or '-'}",
        "",
        f"- status: {result.get('status')}",
        f"- reason: {result.get('reason')}",
        f"- market: {result.get('market')}",
        f"- config: {result.get('config')}",
        f"- lang: {result.get('lang')}",
        f"- run_id: {result.get('run_id') or '-'}",
        f"- report: {result.get('report_path') or '-'}",
        "",
        "## Message",
        "",
        str(result.get("message") or ""),
    ]
    stats = result.get("stats") or {}
    data_refs = stats.get("data_refs") if isinstance(stats, dict) else None
    if data_refs:
        lines.extend(
            [
                "",
                "## data_refs",
                "",
                f"- verified: {data_refs.get('verified', 0)}",
                f"- partial: {data_refs.get('partial', 0)}",
                f"- rejected: {data_refs.get('rejected', 0)}",
                f"- exempted: {data_refs.get('exempted', 0)}",
                f"- warnings: {stats.get('warnings', 0)}",
            ]
        )
    applied = result.get("adjustments_applied") or []
    if applied:
        lines.extend(["", "## Adjustments applied", ""])
        for item in applied:
            role = item.get("role") or item.get("role_id") or "-"
            target = item.get("ref_id") or item.get("field") or "-"
            lines.append(f"- {role} / {target}: {item.get('reason') or ''}")
    manual = result.get("manual_review") or []
    if manual:
        lines.extend(["", "## Manual review", ""])
        for item in manual:
            lines.append(
                f"- {item.get('role') or item.get('role_id') or '-'} / "
                f"{item.get('ref_id') or item.get('field') or '-'}: "
                f"{item.get('failure_kind') or item.get('rule_id') or ''}"
            )
    cycles = result.get("cycles") or []
    if cycles:
        lines.extend(["", "## Cycles", ""])
        for cycle in cycles:
            lines.append(
                f"- cycle {cycle.get('cycle')}: phase={cycle.get('phase')} "
                f"next={cycle.get('next_action')} action={cycle.get('recommended_action')}"
            )
    artifacts = result.get("artifacts") or {}
    if artifacts:
        lines.extend(["", "## Artifacts", ""])
        for key, value in artifacts.items():
            if key == "stats":
                continue
            lines.append(f"- {key}: {value}")
    next_steps = result.get("next_steps") or []
    if next_steps:
        lines.extend(["", "## Next steps", ""])
        for step in next_steps:
            lines.append(f"- {step}")
    return "\n".join(lines) + "\n"


def _format_plan(target: dict[str, Any], pre: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "ticker": target["ticker"],
        "market": target["market"],
        "supported": target["supported"],
        "config": target["config"],
        "lang": target["lang"],
        "run_command": target["run_command"],
        "warnings": target["warnings"],
        "reason": target["reason"],
        "preflight": pre,
    }


def _print_result(result: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return
    print(render_summary_markdown(result))


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    prepare = sub.add_parser("prepare", help="Suggest config/lang and show the run plan")
    prepare.add_argument("--ticker", required=True)
    prepare.add_argument("--market", choices=["us", "cn", "hk"], default=None)
    prepare.add_argument("--config", default=None)
    prepare.add_argument("--lang", default=None)
    prepare.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    prepare.add_argument("--json", action="store_true")

    run = sub.add_parser("run", help="Run one ticker and repair/review until final")
    run.add_argument("--ticker", required=True)
    run.add_argument("--market", choices=["us", "cn", "hk"], default=None)
    run.add_argument("--config", default=None)
    run.add_argument("--lang", default=None)
    run.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    run.add_argument("--runs-dir", default=None)
    run.add_argument(
        "--auto-apply",
        action="store_true",
        help="Apply unambiguous validation/report suggestions (never exemptions)",
    )
    run.add_argument("--max-cycles", type=int, default=3)
    run.add_argument("--dry-run", action="store_true")
    run.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "prepare":
        target = resolve_target(
            args.ticker,
            market=args.market,
            config=args.config,
            lang=args.lang,
            set_args=args.set,
        )
        plan = _format_plan(target, preflight())
        if args.json:
            print(json.dumps(plan, ensure_ascii=False, indent=2))
        else:
            print(render_summary_markdown(plan))
        return 0 if plan["supported"] and plan["preflight"]["ok"] else 2
    # ``prepare`` uses exit 2 for unsupported targets; ``run`` keeps exit 1
    # for stopped runs and returns 0 when no provider/LLM call was attempted
    # (planned dry-run or preflight refusal).

    result = run_pipeline(
        args.ticker,
        market=args.market,
        config=args.config,
        lang=args.lang,
        set_args=args.set,
        runs_dir=args.runs_dir,
        auto_apply=args.auto_apply,
        max_cycles=args.max_cycles,
        dry_run=args.dry_run,
    )
    _print_result(result, args.json)
    if result["status"] == "completed":
        return 0
    if result["status"] == "planned" or result["reason"] in {
        "unsupported_or_ambiguous_target",
        "stop_validation_override",
    }:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
