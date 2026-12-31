"""validation 子命令：汇总一次 run 的校验结果并生成修正建议。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tradingagents.config.settings import get_env_settings
from tradingagents.evidence.view import EvidenceView
from tradingagents.models.evidence import EvidenceManifest
from tradingagents.report.validation import report_fixes_from_rule_issues
from tradingagents.roles.base import RoleOutput
from tradingagents.run.adjustments import TEXT_FIELDS
from tradingagents.utils import I18n
from tradingagents.validation import run_validation_rules

_SKIP_OUTPUTS = {"orchestration_plan", "report_review"}


def add_validation_subparser(
    subparsers: argparse._SubParsersAction,
    i18n: I18n,
) -> None:
    node = "cli.subcommands.validation"
    n = lambda key: f"{node}.{key}"

    parser = subparsers.add_parser(
        "validation",
        help=i18n.t(n("help")),
        description=i18n.t(n("help")),
    )
    parser.add_argument("--run-id", required=True, help=i18n.t(n("run_id_help")))
    parser.add_argument("--runs-dir", help=i18n.t(n("runs_dir_help")))
    parser.add_argument("--role", help=i18n.t(n("role_help")))
    parser.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help=i18n.t(n("format_help")),
    )
    parser.add_argument("--output", help=i18n.t(n("output_help")))
    parser.add_argument(
        "--attempt",
        type=int,
        help=i18n.t(n("attempt_help")),
    )
    parser.add_argument(
        "--suggest-corrections",
        help=i18n.t(n("suggest_help")),
    )


def _load_role_outputs(run_dir: Path, role_filter: str | None, i18n: I18n) -> dict[str, RoleOutput]:
    outputs: dict[str, RoleOutput] = {}
    outputs_dir = run_dir / "outputs"
    if not outputs_dir.exists():
        raise FileNotFoundError(
            i18n.t(
                "cli.subcommands.validation.outputs_dir_missing",
                path=outputs_dir,
            )
        )
    for path in sorted(outputs_dir.glob("*.json")):
        if path.stem in _SKIP_OUTPUTS:
            continue
        if role_filter and path.stem != role_filter:
            continue
        try:
            outputs[path.stem] = RoleOutput.model_validate_json(
                path.read_text(encoding="utf-8")
            )
        except Exception:
            continue
    return outputs


def _load_evidence_view(run_dir: Path) -> EvidenceView | None:
    manifest_path = run_dir / "evidence_manifest.json"
    if not manifest_path.exists():
        return None
    manifest = EvidenceManifest.model_validate_json(
        manifest_path.read_text(encoding="utf-8")
    )
    return EvidenceView(manifest.items, run_dir / "raw")


def _refresh_outputs(
    outputs: dict[str, RoleOutput],
    evidence_view: EvidenceView | None,
) -> None:
    if evidence_view is None:
        return
    for role_id, output in outputs.items():
        run_validation_rules(
            output,
            evidence_view,
            role_id,
            stage="analyst_output",
            log=False,
        )


def _build_summary(run_id: str, outputs: dict[str, RoleOutput]) -> dict:
    roles = {}
    for role_id, output in outputs.items():
        fields = output.fields or {}
        drift = fields.get("data_ref_validation")
        rules = fields.get("rule_validation")
        if not drift and not rules:
            continue
        role_summary = {
            "data_ref_validation": drift,
            "rule_validation": rules,
        }
        roles[role_id] = role_summary
    return {"run_id": run_id, "roles": roles}


def _load_report_review(
    run_dir: Path, attempt: int | None
) -> tuple[dict | None, str]:
    """Load the newest (or requested) report review attempt."""
    attempts_dir = run_dir / "report" / "attempts"
    candidates: list[tuple[int, Path]] = []
    if attempts_dir.exists():
        for child in attempts_dir.iterdir():
            if not child.is_dir() or not child.name.isdigit():
                continue
            review_path = child / "review.json"
            if review_path.exists():
                candidates.append((int(child.name), review_path))
    candidates.sort()
    if attempt is not None:
        candidates = [item for item in candidates if item[0] == attempt]
    if candidates:
        _, path = candidates[-1]
    else:
        path = run_dir / "outputs" / "report_review.json"
        if not path.exists():
            return None, ""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, str(path)
    return (payload if isinstance(payload, dict) else None), str(path)


def _summarize_report(review: dict | None, path: str) -> dict | None:
    """Extract the report-stage validation and fix suggestions for the summary."""
    if not review:
        return None
    validation = review.get("validation") or {}
    rules = validation.get("rules") or {}
    report_text: str | None = None
    draft_path = Path(path).parent / "draft.md"
    if draft_path.is_file():
        try:
            report_text = draft_path.read_text(encoding="utf-8")
        except OSError:
            report_text = None
    return {
        "attempt": review.get("attempt"),
        "review_id": review.get("review_id"),
        "path": path,
        "verdict": review.get("verdict"),
        "status": validation.get("status") or review.get("status"),
        "validation_before": validation.get("before") or [],
        "validation_after": validation.get("after") or [],
        "suppressed": validation.get("suppressed") or [],
        "manual_review": validation.get("manual_review")
        or review.get("manual_review")
        or [],
        "rules": rules,
        "fixes": validation.get("fixes")
        or report_fixes_from_rule_issues(rules, report_text),
    }


def _format_text(summary: dict, i18n: I18n) -> str:
    node = "cli.subcommands.validation"
    n = lambda key: f"{node}.{key}"
    lines = [i18n.t(n("title"), run_id=summary["run_id"])]
    report = summary.get("report")
    if report:
        lines.append("")
        lines.append(
            i18n.t(
                n("report_title"),
                attempt=report.get("attempt"),
                review_id=report.get("review_id"),
                status=report.get("status"),
            )
        )
        errors = report.get("validation_after") or []
        if errors:
            lines.append(
                "  " + i18n.t(n("report_validation"), count=len(errors))
            )
            for error in errors:
                lines.append(f"    - {error}")
        notes = report.get("manual_review") or []
        if notes:
            lines.append(
                "  " + i18n.t(n("report_manual_review"), count=len(notes))
            )
            for note in notes:
                lines.append(f"    - {note}")
        for issue in (report.get("rules") or {}).get("issues", []):
            details = issue.get("details") or {}
            if not (details.get("old") and details.get("new")):
                continue
            lines.append(
                "  "
                + i18n.t(
                    n("report_fix"),
                    old=details.get("old"),
                    new=details.get("new"),
                    count=details.get("occurrences", 1),
                    evidence=", ".join(details.get("evidence_ids") or []) or "-",
                )
            )
    for role_id, data in summary["roles"].items():
        drift = data.get("data_ref_validation") or {}
        rules = data.get("rule_validation") or {}
        lines.append("")
        lines.append(i18n.t(n("role"), role_id=role_id))
        lines.append(
            "  "
            + i18n.t(
                n("data_refs"),
                status=drift.get("status"),
                verified=len(drift.get("verified", [])),
                partial=len(drift.get("partial", [])),
                rejected=len(drift.get("rejected", [])),
                exempted=len(drift.get("exempted", [])),
            )
        )
        for item in drift.get("exempted", []):
            report = item.get("report") or {}
            lines.append(
                i18n.t(
                    n("exempted_item"),
                    ref_id=item.get("ref_id"),
                    metric=report.get("metric") or "",
                    failure_kind=item.get("failure_kind") or "",
                    adjustment_id=item.get("adjustment_id") or "-",
                    reason=item.get("exemption_reason") or "-",
                )
            )
        for item in drift.get("rejected", []):
            report = item.get("report") or {}
            closest = item.get("closest_matches") or []
            nearest = closest[0] if closest else {}
            failure_text = str(item.get("failure_kind") or "")
            reason_code = str(item.get("reason_code") or "")
            if reason_code and reason_code != failure_text:
                failure_text += f" [{reason_code}]"
            parts = [
                f"    - {item.get('ref_id')} {report.get('metric') or ''}:",
                failure_text,
            ]
            if report:
                parts.append(
                    i18n.t(
                        n("report_part"),
                        value=report.get("value"),
                        unit=report.get("unit") or "",
                        period=report.get("period") or "",
                    )
                )
            if item.get("threshold_bound") is not None:
                parts.append(
                    i18n.t(
                        n("threshold_bound_part"),
                        value=item.get("threshold_bound"),
                        unit=report.get("unit") or "",
                    )
                )
            if nearest:
                parts.append(
                    i18n.t(
                        n("evidence_part"),
                        value=nearest.get("value"),
                        unit=report.get("unit") or "",
                    )
                )
                if nearest.get("context"):
                    parts.append(
                        i18n.t(
                            n("context_part"),
                            context=str(nearest["context"])[:100],
                        )
                    )
            if item.get("suggestion"):
                parts.append(f"| {item.get('suggestion')}")
            if item.get("quote"):
                parts.append(
                i18n.t(n("quote_part"), quote=str(item["quote"])[:120])
            )
            lines.append(" ".join(parts))
        if rules:
            lines.append(
                "  "
                + i18n.t(
                    n("rules"),
                    status=rules.get("status"),
                    count=len(rules.get("issues", [])),
                )
            )
            for issue in rules.get("issues", []):
                if issue.get("blocking") or issue.get("severity") == "error":
                    lines.append(
                        f"    - {issue.get('rule_id')}: {issue.get('message')}"
                    )
    return "\n".join(lines)


_RECOMMENDED_FIELDS = {
    "derived_unverified": ("formula", ["inputs", "source_path"]),
    "unsupported_unit": ("unit", ["value"]),
    "unit_dimension_mismatch": ("unit", ["value"]),
    "precision_unverified": ("value", ["formula", "inputs"]),
    "value_scale_mismatch": ("value", []),
    "value_scale_ambiguous": ("value", []),
    "source_path_mismatch": ("source_path", ["quote", "value"]),
    "basis_mismatch": ("basis", ["source_path"]),
    "unknown_evidence": ("evidence_ids", []),
    "evidence_unavailable": ("evidence_ids", ["quote"]),
}

# Reason codes that point at a more specific adjustable field than the generic
# derived_unverified default.
_DERIVED_REASON_RECOMMENDED_FIELDS = {
    "formula_invalid": ("formula", ["inputs"]),
    "input_missing": ("inputs", ["formula", "source_path"]),
    "dimension_mismatch": ("formula", ["unit", "inputs"]),
    "period_mismatch": ("period", ["inputs"]),
    "basis_mismatch": ("basis", ["inputs"]),
    "value_mismatch": ("value", ["formula", "inputs"]),
    "unit_mismatch": ("unit", ["formula"]),
    "unknown_unit": ("unit", ["formula"]),
    "precision_unverified": ("value", ["inputs", "formula"]),
}


def _build_suggestions(summary: dict) -> dict:
    adjustments = []
    manual_review = []
    for role_id, data in summary["roles"].items():
        drift = data.get("data_ref_validation") or {}
        for item in drift.get("rejected", []):
            suggestion = item.get("suggestion_adjustment")
            if suggestion:
                adjustments.append(
                    {
                        "role": role_id,
                        "ref_id": item.get("ref_id"),
                        **suggestion,
                    }
                )
            else:
                failure_kind = item.get("failure_kind")
                threshold_claim = bool(item.get("threshold_claim"))
                recommended_field, alternative_fields = _RECOMMENDED_FIELDS.get(
                    failure_kind, ("", [])
                )
                reason_code = str(item.get("reason_code") or "")
                if failure_kind == "derived_unverified" and reason_code in (
                    _DERIVED_REASON_RECOMMENDED_FIELDS
                ):
                    recommended_field, alternative_fields = (
                        _DERIVED_REASON_RECOMMENDED_FIELDS[reason_code]
                    )
                prefill_field = ""
                prefill_value: object = ""
                if threshold_claim and failure_kind == "value_not_found":
                    # The quote only gives a bound ("超千万元"); suggest using
                    # that bound as value rather than inventing another number.
                    recommended_field = "value"
                    alternative_fields = ["unit", "quote"]
                    prefill_field = "value"
                    prefill_value = item.get("threshold_bound") or ""
                manual_review.append(
                    {
                        "role": role_id,
                        "ref_id": item.get("ref_id"),
                        "confirmed": False,
                        "allow_unverified": False,
                        "required_fields": ["field", "new_value", "reason"],
                        "recommended_field": recommended_field,
                        "alternative_fields": alternative_fields,
                        "field": prefill_field,
                        "new_value": prefill_value,
                        "reason": "",
                        "failure_kind": failure_kind,
                        "reason_code": item.get("reason_code"),
                        "report": item.get("report"),
                        "quote": item.get("quote"),
                        "evidence_ids": item.get("evidence_ids"),
                        "closest_matches": item.get("closest_matches"),
                        "suggestion": item.get("suggestion"),
                    }
                )

        # Rule-level text issues (for example narrative_amount_scale) carry
        # old/new snippets in details and can be corrected with a text
        # adjustment, even when data_refs itself has no rejected entries.
        rules = data.get("rule_validation") or {}
        seen_rule_fixes: set[tuple[str, str, str]] = set()
        for issue in rules.get("issues") or []:
            details = issue.get("details") or {}
            old = str(details.get("old") or "")
            new = str(details.get("new") or "")
            location = str(
                issue.get("location") or details.get("location") or ""
            )
            if not old or not new or old == new or location not in TEXT_FIELDS:
                continue
            key = (role_id, location, old)
            if key in seen_rule_fixes:
                continue
            seen_rule_fixes.add(key)
            if details.get("requires_confirmation"):
                # Heuristic scale checks (for example narrative_amount_scale)
                # only propose a candidate: the flat evidence index cannot prove
                # the 10x relation, and applying /10 blindly has corrupted
                # otherwise correct reports.
                manual_review.append(
                    {
                        "role": role_id,
                        "field": location,
                        "required_fields": ["confirmed"],
                        "confirmed": False,
                        "old_text": old,
                        "new_value": new,
                        "reason": "",
                        "rule_id": issue.get("rule_id"),
                        "failure_kind": "rule_text_candidate",
                        "message": issue.get("message"),
                        "evidence_ids": list(issue.get("evidence_ids") or []),
                    }
                )
                continue
            adjustments.append(
                {
                    "role": role_id,
                    "field": location,
                    "old_text": old,
                    "new_value": new,
                    "reason": issue.get("message")
                    or f"{issue.get('rule_id')} correction",
                    "evidence_ids": list(issue.get("evidence_ids") or []),
                    "rule_id": issue.get("rule_id"),
                }
            )
    return {
        "schema_version": "1",
        "run_id": summary["run_id"],
        "adjustments": adjustments,
        "manual_review": manual_review,
        "report_fixes": list((summary.get("report") or {}).get("fixes") or []),
    }


def run_validation_command(args: argparse.Namespace, i18n: I18n) -> int:
    node = "cli.subcommands.validation"
    n = lambda key: f"{node}.{key}"
    try:
        runs_dir = Path(args.runs_dir) if args.runs_dir else get_env_settings().runs_dir
        run_dir = runs_dir / args.run_id
        outputs = _load_role_outputs(run_dir, args.role, i18n)
        _refresh_outputs(outputs, _load_evidence_view(run_dir))
        summary = _build_summary(args.run_id, outputs)
        review, review_path = _load_report_review(run_dir, getattr(args, "attempt", None))
        report_summary = _summarize_report(review, review_path)
        if report_summary:
            summary["report"] = report_summary
        if args.format == "json":
            rendered = json.dumps(summary, ensure_ascii=False, indent=2, default=str)
        else:
            rendered = _format_text(summary, i18n)

        if args.output:
            output_path = Path(args.output)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(rendered, encoding="utf-8")
            print(i18n.t(n("saved"), path=output_path))
        else:
            print(rendered)

        if args.suggest_corrections:
            suggestions = _build_suggestions(summary)
            suggestion_path = Path(args.suggest_corrections)
            suggestion_path.parent.mkdir(parents=True, exist_ok=True)
            suggestion_path.write_text(
                json.dumps(suggestions, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
            print(
                i18n.t(
                    n("suggestions_saved"),
                    path=suggestion_path,
                    adjustments=len(suggestions["adjustments"]),
                    manual=len(suggestions["manual_review"]),
                    report_fixes=len(suggestions["report_fixes"]),
                )
            )
        return 0
    except Exception as exc:
        print(i18n.t(n("failed"), error=exc), file=sys.stderr)
        return 1
