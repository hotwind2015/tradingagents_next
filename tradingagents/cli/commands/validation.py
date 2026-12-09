"""validation 子命令：汇总一次 run 的校验结果并生成修正建议。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tradingagents.config.settings import get_env_settings
from tradingagents.evidence.view import EvidenceView
from tradingagents.models.evidence import EvidenceManifest
from tradingagents.roles.base import RoleOutput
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
        "--suggest-corrections",
        help=i18n.t(n("suggest_help")),
    )


def _load_role_outputs(run_dir: Path, role_filter: str | None) -> dict[str, RoleOutput]:
    outputs: dict[str, RoleOutput] = {}
    outputs_dir = run_dir / "outputs"
    if not outputs_dir.exists():
        raise FileNotFoundError(f"Outputs directory not found: {outputs_dir}")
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
        roles[role_id] = {
            "data_ref_validation": drift,
            "rule_validation": rules,
        }
    return {"run_id": run_id, "roles": roles}


def _format_text(summary: dict, i18n: I18n) -> str:
    node = "cli.subcommands.validation"
    n = lambda key: f"{node}.{key}"
    lines = [i18n.t(n("title"), run_id=summary["run_id"])]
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
            )
        )
        for item in drift.get("rejected", []):
            report = item.get("report") or {}
            closest = item.get("closest_matches") or []
            nearest = closest[0] if closest else {}
            parts = [
                f"    - {item.get('ref_id')} {report.get('metric') or ''}:",
                f"{item.get('failure_kind')}",
            ]
            if report:
                parts.append(
                    f"| report {report.get('value')} {report.get('unit') or ''} "
                    f"({report.get('period') or ''})"
                )
            if nearest:
                parts.append(
                    f"| evidence {nearest.get('value')} "
                    f"{report.get('unit') or ''}"
                )
                if nearest.get("context"):
                    parts.append(f"| context: {str(nearest['context'])[:100]}")
            if item.get("suggestion"):
                parts.append(f"| {item.get('suggestion')}")
            if item.get("quote"):
                parts.append(f"| quote: {str(item['quote'])[:120]}")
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
    "derived_unverified": ("formula", ["source_path"]),
    "unsupported_unit": ("unit", ["value"]),
    "value_scale_mismatch": ("value", []),
    "value_scale_ambiguous": ("value", []),
    "source_path_mismatch": ("source_path", ["quote", "value"]),
    "basis_mismatch": ("basis", ["source_path"]),
    "unknown_evidence": ("evidence_ids", []),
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
                recommended_field, alternative_fields = _RECOMMENDED_FIELDS.get(
                    failure_kind, ("", [])
                )
                manual_review.append(
                    {
                        "role": role_id,
                        "ref_id": item.get("ref_id"),
                        "confirmed": False,
                        "required_fields": ["field", "new_value", "reason"],
                        "recommended_field": recommended_field,
                        "alternative_fields": alternative_fields,
                        "field": "",
                        "new_value": "",
                        "reason": "",
                        "failure_kind": failure_kind,
                        "report": item.get("report"),
                        "quote": item.get("quote"),
                        "evidence_ids": item.get("evidence_ids"),
                        "closest_matches": item.get("closest_matches"),
                        "suggestion": item.get("suggestion"),
                    }
                )
    return {
        "schema_version": "1",
        "run_id": summary["run_id"],
        "adjustments": adjustments,
        "manual_review": manual_review,
    }


def run_validation_command(args: argparse.Namespace, i18n: I18n) -> int:
    node = "cli.subcommands.validation"
    n = lambda key: f"{node}.{key}"
    try:
        runs_dir = Path(args.runs_dir) if args.runs_dir else get_env_settings().runs_dir
        run_dir = runs_dir / args.run_id
        outputs = _load_role_outputs(run_dir, args.role)
        _refresh_outputs(outputs, _load_evidence_view(run_dir))
        summary = _build_summary(args.run_id, outputs)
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
                )
            )
        return 0
    except Exception as exc:
        print(i18n.t(n("failed"), error=exc), file=sys.stderr)
        return 1
