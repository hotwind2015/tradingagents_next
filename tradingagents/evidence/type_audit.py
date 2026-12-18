"""审计当前 run 的证据类型配置覆盖情况。"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

from tradingagents.evidence.context.tools import (
    EvidenceToolContext,
    load_evidence_type_definitions,
)
from tradingagents.evidence.indexer import EvidenceIndexer
from tradingagents.utils import get_i18n


def audit_evidence_type_config(
    indexer: EvidenceIndexer,
    config_dir: Path,
) -> dict[str, Any]:
    """Compare observed source schemas with configured shared type semantics."""
    if not config_dir.is_dir():
        raise FileNotFoundError(
            get_i18n().t(
                "errors.evidence_type_config_dir_missing", path=config_dir
            )
        )
    definitions = load_evidence_type_definitions(config_dir)
    definitions_by_type = {item.canonical_type: item for item in definitions}
    context = EvidenceToolContext(indexer, Path("."), definitions)
    schemas = indexer.get_schemas()
    grouped_entries = defaultdict(list)

    for entry in indexer.get_all():
        grouped_entries[(entry.evidence_type, entry.provider, entry.method)].append(entry)

    records = []
    for (source_type, provider, method), entries in sorted(grouped_entries.items()):
        error = ""
        try:
            resolved_definitions = context.resolve_type_definitions(entries[0])
            configured = [
                definition
                for definition in resolved_definitions
                if definition.canonical_type in definitions_by_type
            ]
        except ValueError as exc:
            configured = []
            error = str(exc)

        if error:
            status = "ambiguous"
        elif configured:
            status = (
                "incomplete"
                if any(
                    not definition.description
                    for definition in configured
                )
                else "configured"
            )
        elif source_type in definitions_by_type or any(
            alias.evidence_type == source_type
            for definition in definitions
            for alias in definition.aliases
        ):
            status = "selector_gap"
        else:
            status = "unmapped"

        provider_schema = (
            schemas.get(source_type, {})
            .get("provider_schemas", {})
            .get(f"{provider}::{method}", {})
        )
        records.append(
            {
                "source_evidence_type": source_type,
                "provider": provider,
                "method": method,
                "status": status,
                "canonical_types": sorted(
                    definition.canonical_type for definition in configured
                ),
                "shared_semantics": {
                    definition.canonical_type: {
                        "description": definition.description,
                        "fields": sorted(definition.fields),
                    }
                    for definition in configured
                },
                "existing_candidate_types": sorted(
                    definition.canonical_type
                    for definition in definitions
                    if any(
                        alias.evidence_type == source_type
                        for alias in definition.aliases
                    )
                ),
                "evidence_ids": sorted(entry.evidence_id for entry in entries),
                "observed_fields": sorted(provider_schema.get("fields", {})),
                "csv_columns": sorted(provider_schema.get("csv_columns", [])),
                "error": error,
            }
        )

    counts = defaultdict(int)
    for record in records:
        counts[record["status"]] += 1
    return {
        "run_id": indexer.manifest.run_id,
        "config_dir": str(config_dir),
        "summary": dict(sorted(counts.items())),
        "records": records,
    }


def render_evidence_type_audit(report: dict[str, Any], i18n) -> str:
    """Render a reviewable Markdown report without changing semantic config."""
    node = "cli.subcommands.evidence.type_report"
    n = lambda key: f"{node}.{key}"
    summary = report["summary"]
    lines = [
        f"# {i18n.t(n('title'))}",
        "",
        f"- {i18n.t(n('run_id'))}: `{report['run_id']}`",
        f"- {i18n.t(n('config_dir'))}: `{report['config_dir']}`",
        f"- {i18n.t(n('observed_schema_note'))}",
        "",
        f"## {i18n.t(n('summary'))}",
        "",
    ]
    if summary:
        lines.extend(
            f"- {i18n.t(n(f'status_{status}'))}: {count}"
            for status, count in summary.items()
        )
    else:
        lines.append(f"- {i18n.t(n('no_evidence_records'))}")

    gaps = [
        record
        for record in report["records"]
        if record["status"] != "configured"
    ]
    lines.extend(["", f"## {i18n.t(n('items_to_review'))}", ""])
    if not gaps:
        lines.append(i18n.t(n("all_configured")))
        return "\n".join(lines) + "\n"

    for record in gaps:
        status_label = i18n.t(n(f"status_{record['status']}"))
        lines.extend(
            [
                f"### `{record['source_evidence_type']}` — {status_label}",
                "",
                f"- {i18n.t(n('provider_method'))}: "
                f"`{record['provider']}/{record['method']}`",
                f"- {i18n.t(n('evidence_ids'))}: "
                f"{', '.join(f'`{item}`' for item in record['evidence_ids'])}",
            ]
        )
        if record["canonical_types"]:
            lines.append(
                f"- {i18n.t(n('canonical_types'))}: "
                f"{', '.join(f'`{item}`' for item in record['canonical_types'])}"
            )
            for canonical_type, semantics in record["shared_semantics"].items():
                lines.append(
                    f"- `{canonical_type}` {i18n.t(n('shared_description'))}: "
                    f"{semantics['description'] or i18n.t(n('empty'))}"
                )
                if semantics["fields"]:
                    lines.append(
                        f"- `{canonical_type}` {i18n.t(n('shared_field_notes'))}: "
                        + ", ".join(f"`{item}`" for item in semantics["fields"])
                    )
        if record["existing_candidate_types"]:
            lines.append(
                f"- {i18n.t(n('existing_candidate_types'))}: "
                + ", ".join(f"`{item}`" for item in record["existing_candidate_types"])
            )
        if record["observed_fields"]:
            lines.append(
                f"- {i18n.t(n('observed_json_fields'))}: "
                + ", ".join(f"`{item}`" for item in record["observed_fields"])
            )
        if record["csv_columns"]:
            lines.append(
                f"- {i18n.t(n('observed_csv_columns'))}: "
                + ", ".join(f"`{item}`" for item in record["csv_columns"])
            )
        if record["error"]:
            lines.append(f"- {i18n.t(n('resolution_error'))}: {record['error']}")
        if record["status"] == "unmapped":
            draft = yaml.safe_dump(
                {
                    "evidence_types": {
                        record["source_evidence_type"]: {
                            "description": "",
                            "fields": {},
                        }
                    }
                },
                allow_unicode=True,
                sort_keys=False,
            ).rstrip()
            lines.extend(
                [
                    f"- {i18n.t(n('candidate_note'))}",
                    "",
                    "```yaml",
                    draft,
                    "```",
                ]
            )
        elif record["status"] == "selector_gap":
            lines.append(
                f"- {i18n.t(n('selector_gap_note'))}"
            )
        elif record["status"] == "incomplete":
            lines.append(
                f"- {i18n.t(n('incomplete_note'))}"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
