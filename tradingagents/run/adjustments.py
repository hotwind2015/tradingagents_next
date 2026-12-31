"""人工数据引用修正与下游缓存失效。"""

from __future__ import annotations

import copy
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from tradingagents.evidence.data_refs import (
    normalize_data_refs,
    validate_data_refs,
    validate_output_data_refs,
)
from tradingagents.evidence.view import EvidenceView
from tradingagents.models.evidence import EvidenceManifest
from tradingagents.report.validation import validate_report
from tradingagents.roles.base import RoleOutput
from tradingagents.utils import get_i18n
from tradingagents.validation import run_validation_rules

logger = logging.getLogger(__name__)

_ADJUSTABLE_FIELDS = {
    "value",
    "unit",
    "period",
    "basis",
    "metric",
    "evidence_ids",
    "quote",
    "source_path",
    "formula",
    "inputs",
}
_TEXT_FIELDS = {
    "narrative",
    "research_conclusion",
    "bull_case",
    "bear_case",
    "risk_assessment",
    "aggressive_view",
    "conservative_view",
    "neutral_view",
    "market_outlook",
    "draft_report",
}
TEXT_FIELDS = _TEXT_FIELDS


def _load_evidence_view(run_dir: Path) -> EvidenceView:
    manifest_path = run_dir / "evidence_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(
            get_i18n().t("errors.evidence_manifest_not_found", path=manifest_path)
        )
    manifest = EvidenceManifest.model_validate_json(
        manifest_path.read_text(encoding="utf-8")
    )
    return EvidenceView(manifest.items, run_dir / "raw")


def _load_output(run_dir: Path, role_id: str) -> tuple[RoleOutput, Path]:
    path = run_dir / "outputs" / f"{role_id}.json"
    if not path.exists():
        raise FileNotFoundError(
            get_i18n().t("errors.adjust.role_output_not_found", path=path)
        )
    output = RoleOutput.model_validate_json(path.read_text(encoding="utf-8"))
    return output, path


def _coerce_new_value(field: str, new_value: Any) -> Any:
    if field == "value":
        try:
            return float(str(new_value).replace(",", "").strip())
        except ValueError as exc:
            raise ValueError(
                get_i18n().t("errors.adjust.value_not_numeric", value=new_value)
            ) from exc
    if field == "evidence_ids":
        values = [
            item
            for item in re.split(r"[,;\s]+", str(new_value).strip())
            if item
        ]
        if not values:
            raise ValueError(
                get_i18n().t("errors.adjust.evidence_ids_empty")
            )
        return values
    if field == "inputs":
        if new_value is None:
            return []
        if isinstance(new_value, (list, tuple)):
            return [
                str(item).strip()
                for item in new_value
                if str(item).strip()
            ]
        text = str(new_value).strip()
        if not text:
            return []
        return [
            item
            for item in re.split(r"[,;\s]+", text)
            if item
        ]
    return new_value


def _downstream_roles(run_dir: Path, role_id: str) -> set[str]:
    plan_path = run_dir / "outputs" / "orchestration_plan.json"
    if not plan_path.exists():
        return {"report_generator", "project_manager"}
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    dependencies = plan.get("dependencies") or {}
    descendants = {role_id}
    changed = True
    while changed:
        changed = False
        for candidate, deps in dependencies.items():
            if candidate in descendants:
                continue
            if any(dep in descendants for dep in deps or []):
                descendants.add(candidate)
                changed = True
    descendants.update({"report_generator", "project_manager"})
    return descendants


def invalidate_downstream_outputs(run_dir: Path, role_id: str) -> list[str]:
    """Delete cached outputs that depend on the adjusted role."""
    removed: list[str] = []
    for downstream in sorted(_downstream_roles(run_dir, role_id)):
        if downstream == role_id:
            continue
        path = run_dir / "outputs" / f"{downstream}.json"
        if path.exists():
            path.unlink()
            removed.append(downstream)
    return removed


def apply_data_ref_adjustment(
    run_dir: str | Path,
    role_id: str,
    ref_id: str,
    field: str,
    new_value: str,
    reason: str,
    *,
    fields: dict[str, str] | None = None,
    evidence_ids: list[str] | None = None,
    author: str = "user",
    allow_unverified: bool = False,
    dry_run: bool = False,
    source: str = "cli",
    source_file: str = "",
    confirmed: bool = False,
    new_unit: str | None = None,
) -> dict[str, Any]:
    """Apply one audited correction to a role's ``data_refs`` entry.

    When ``fields`` (a ``{field: new_value}`` mapping) is supplied, all listed
    fields are applied to the ref together and the ref is validated once, so a
    derived ref that needs both ``formula`` rebinding and a ``value`` fix can be
    corrected atomically instead of being rejected at each intermediate step.
    """
    run_path = Path(run_dir)
    multi_field = bool(fields)
    if multi_field:
        target_fields = dict(fields or {})
        invalid = sorted(
            key for key in target_fields if key not in _ADJUSTABLE_FIELDS
        )
        if invalid:
            raise ValueError(
                get_i18n().t(
                    "errors.adjust.adjustable_fields",
                    fields=", ".join(sorted(_ADJUSTABLE_FIELDS)),
                )
            )
        if not target_fields:
            raise ValueError(get_i18n().t("errors.adjust.fields_required"))
    else:
        if field not in _ADJUSTABLE_FIELDS:
            raise ValueError(
                get_i18n().t(
                    "errors.adjust.adjustable_fields",
                    fields=", ".join(sorted(_ADJUSTABLE_FIELDS)),
                )
            )
    if not reason or not reason.strip():
        raise ValueError(get_i18n().t("errors.adjust.reason_required"))

    output, output_path = _load_output(run_path, role_id)
    fields_dict = output.fields
    refs = fields_dict.get("data_refs")
    if not isinstance(refs, list):
        raise ValueError(
            get_i18n().t("errors.adjust.no_data_refs", role_id=role_id)
        )
    ref_index = next(
        (
            index
            for index, ref in enumerate(refs)
            if isinstance(ref, dict) and str(ref.get("ref_id")) == ref_id
        ),
        None,
    )
    if ref_index is None:
        raise ValueError(
            get_i18n().t("errors.adjust.ref_not_found", ref_id=ref_id, role_id=role_id)
        )

    ref = dict(refs[ref_index])
    old_unit = ref.get("unit")
    if multi_field:
        old_values = {key: ref.get(key) for key in target_fields}
        coerced_map = {
            key: _coerce_new_value(key, value)
            for key, value in target_fields.items()
        }
        for key, coerced in coerced_map.items():
            ref[key] = coerced
        coerced = coerced_map
    else:
        old_values = ref.get(field)
        coerced = _coerce_new_value(field, new_value)
        ref[field] = coerced
    if new_unit is not None and str(new_unit).strip():
        ref["unit"] = str(new_unit).strip()
    if evidence_ids:
        ref["evidence_ids"] = list(evidence_ids)

    normalized = normalize_data_refs([ref])[0]
    candidate_refs = [
        normalized if index == ref_index else item
        for index, item in enumerate(refs)
    ]
    evidence_view = _load_evidence_view(run_path)
    validation = validate_data_refs(candidate_refs, evidence_view)
    rejected = [
        item
        for item in validation.get("rejected", [])
        if item.get("ref_id") == ref_id
    ]
    if rejected and not allow_unverified:
        raise ValueError(
            get_i18n().t(
                "errors.adjust.rejected",
                reason=rejected[0].get("reason", "unknown"),
            )
        )
    if rejected and allow_unverified and any(
        item.get("failure_kind") == "unknown_evidence" for item in rejected
    ):
        raise ValueError(
            get_i18n().t("errors.adjust.unknown_evidence_not_exemptable")
        )
    if rejected and allow_unverified and source != "cli" and not confirmed:
        raise ValueError(
            get_i18n().t("errors.adjust.file_confirmation_required")
        )
    effective_confirmed = bool(
        confirmed or (source == "cli" and allow_unverified and bool(rejected))
    )

    if multi_field:
        audit_field = "+".join(sorted(target_fields))
    else:
        audit_field = field
    adjustment_id = f"adj-{len(fields_dict.get('manual_adjustments', [])) + 1:04d}"
    adjustment = {
        "adjustment_id": adjustment_id,
        "run_id": run_path.name,
        "role_id": role_id,
        "ref_id": ref_id,
        "field": audit_field,
        "old": old_values,
        "new": coerced,
        "old_unit": old_unit,
        "new_unit": ref.get("unit"),
        "reason": reason.strip(),
        "evidence_ids": list(normalized.get("evidence_ids") or []),
        "author": author,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "source": source,
        "source_file": source_file,
        "confirmed": effective_confirmed,
        "allow_unverified": bool(allow_unverified),
        "ref_after": copy.deepcopy(normalized),
        "status": "applied" if not rejected else "manual_override",
        "original_rejection": copy.deepcopy(rejected[0]) if rejected else None,
        "validation": {
            "status": validation.get("status"),
            "rejected": rejected,
        },
    }
    if multi_field:
        adjustment["fields_applied"] = sorted(target_fields)

    if dry_run:
        preview_output = output.model_copy(deep=True)
        preview_fields = preview_output.fields
        preview_refs = list(preview_fields.get("data_refs") or [])
        preview_refs[ref_index] = copy.deepcopy(normalized)
        preview_fields["data_refs"] = preview_refs
        preview_fields.setdefault("manual_adjustments", []).append(
            copy.deepcopy(adjustment)
        )
        preview_validation = validate_output_data_refs(
            preview_output, evidence_view, role_id, log=False
        )
        adjustment["validation"] = {
            "status": (preview_validation or {}).get("status"),
            "downstream_allowed": (preview_validation or {}).get(
                "downstream_allowed"
            ),
            "rejected": (preview_validation or {}).get("rejected", []),
            "exempted": (preview_validation or {}).get("exempted", []),
        }
        return {
            "adjustment": adjustment,
            "validation": preview_validation or validation,
            "removed_outputs": [],
            "dry_run": True,
        }

    refs[ref_index] = normalized
    fields_dict["data_refs"] = refs
    # Append the audit record before revalidation so a per-item manual
    # exemption is visible to the validation layer during the same adjustment.
    fields_dict.setdefault("manual_adjustments", []).append(adjustment)
    validation = validate_output_data_refs(output, evidence_view, role_id)
    try:
        run_validation_rules(output, evidence_view, role_id)
    except Exception:
        logger.exception(get_i18n().t("run.adjust.validation_refresh_failed"))
    adjustment["validation"] = {
        "status": validation.get("status"),
        "downstream_allowed": validation.get("downstream_allowed"),
        "rejected": validation.get("rejected", []),
        "exempted": validation.get("exempted", []),
    }
    output_path.write_text(output.model_dump_json(indent=2), encoding="utf-8")

    removed = invalidate_downstream_outputs(run_path, role_id)
    return {
        "adjustment": adjustment,
        "validation": validation,
        "removed_outputs": removed,
        "dry_run": False,
    }


def apply_text_adjustment(
    run_dir: str | Path,
    role_id: str,
    field: str,
    old_text: str,
    new_text: str,
    reason: str,
    *,
    author: str = "user",
    dry_run: bool = False,
    source: str = "cli",
    source_file: str = "",
    confirmed: bool = False,
) -> dict[str, Any]:
    """Apply an audited literal correction to a role narrative or conclusion."""
    if field not in _TEXT_FIELDS:
        raise ValueError(
            get_i18n().t(
                "errors.adjust.text_fields",
                fields=", ".join(sorted(_TEXT_FIELDS)),
            )
        )
    if not old_text:
        raise ValueError(get_i18n().t("errors.adjust.old_text_empty"))
    if not reason or not reason.strip():
        raise ValueError(get_i18n().t("errors.adjust.reason_required"))

    run_path = Path(run_dir)
    output, output_path = _load_output(run_path, role_id)
    if field == "narrative":
        current = output.narrative
    else:
        current = output.fields.get(field)
    if not isinstance(current, str):
        raise ValueError(
            get_i18n().t("errors.adjust.no_text_field", role_id=role_id, field=field)
        )

    occurrences = current.count(old_text)
    if occurrences == 0:
        raise ValueError(
            get_i18n().t(
                "errors.adjust.old_text_not_found",
                role_id=role_id,
                field=field,
            )
        )
    updated = current.replace(old_text, new_text)

    adjustment_id = f"adj-{len(output.fields.get('manual_adjustments', [])) + 1:04d}"
    adjustment = {
        "adjustment_id": adjustment_id,
        "run_id": run_path.name,
        "role_id": role_id,
        "field": field,
        "old": old_text,
        "new": new_text,
        "occurrences": occurrences,
        "reason": reason.strip(),
        "author": author,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "source": source,
        "source_file": source_file,
        "confirmed": confirmed,
        "status": "applied",
    }

    if dry_run:
        return {
            "adjustment": adjustment,
            "validation": None,
            "removed_outputs": [],
            "dry_run": True,
        }

    if field == "narrative":
        output.narrative = updated
    else:
        output.fields[field] = updated

    evidence_view = _load_evidence_view(run_path)
    # V-022: reporter 的 validation_errors 是由草稿确定性推导的派生字段。
    # adjust 改了 draft_report 后必须同步重算，否则 resume 命中 reporter 缓存时
    # 会把过期错误（如 "report has no evidence citations"）带入 PM 审核输入。
    if role_id == "report_generator" and field == "draft_report":
        output.fields["validation_errors"] = validate_report(
            updated,
            required_sections=output.fields.get("required_sections", []),
            evidence_ids=evidence_view.evidence_ids,
        )
    validation = validate_output_data_refs(output, evidence_view, role_id)
    try:
        run_validation_rules(output, evidence_view, role_id)
    except Exception:
        logger.exception(get_i18n().t("run.adjust.validation_refresh_failed"))
    adjustment["validation"] = {
        "status": (validation or {}).get("status"),
        "downstream_allowed": (validation or {}).get("downstream_allowed"),
        "narrative_conflicts": (validation or {}).get("narrative_conflicts", []),
    }
    output.fields.setdefault("manual_adjustments", []).append(adjustment)
    output_path.write_text(output.model_dump_json(indent=2), encoding="utf-8")

    removed = invalidate_downstream_outputs(run_path, role_id)
    return {
        "adjustment": adjustment,
        "validation": validation,
        "removed_outputs": removed,
        "dry_run": False,
    }


def apply_adjustment_file(
    run_dir: str | Path,
    file_path: str | Path,
    *,
    author: str = "user",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Apply a JSON batch of corrections from a file."""
    path = Path(file_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        adjustments = data.get("adjustments") or []
        manual_review = data.get("manual_review") or []
        if not isinstance(adjustments, list) or not isinstance(manual_review, list):
            raise ValueError(
                get_i18n().t("errors.adjust.file_lists_required")
            )
        items = list(adjustments)
        for item in manual_review:
            if not isinstance(item, dict):
                continue
            if item.get("allow_unverified") and item.get("confirmed") is not True:
                raise ValueError(
                    get_i18n().t("errors.adjust.file_manual_review_confirmation")
                )
            if item.get("confirmed") is True:
                items.append(item)
    else:
        items = data
    if not isinstance(items, list):
        raise ValueError(
            get_i18n().t("errors.adjust.file_list_required")
        )

    results = []
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise ValueError(
                get_i18n().t("errors.adjust.item_not_object", index=index)
            )
        role_id = item.get("role") or item.get("role_id")
        field = item.get("field")
        reason = item.get("reason")
        new_value = item.get("new_value", item.get("new"))
        fields_map = item.get("fields")
        if isinstance(fields_map, dict):
            if not role_id or not fields_map or not reason:
                raise ValueError(
                    get_i18n().t("errors.adjust.item_fields_required", index=index)
                )
            multi_fields: dict[str, Any] | None = {
                str(key): value for key, value in fields_map.items()
            }
        else:
            multi_fields = None
            if not role_id or not field or not reason or new_value is None:
                raise ValueError(
                    get_i18n().t("errors.adjust.item_fields_required", index=index)
                )
        allow_unverified = bool(item.get("allow_unverified", False))
        confirmed = bool(item.get("confirmed", False))
        if allow_unverified and not confirmed:
            raise ValueError(
                get_i18n().t(
                    "errors.adjust.item_confirmation_required", index=index
                )
            )
        if allow_unverified and str(field or "") in _TEXT_FIELDS:
            raise ValueError(
                get_i18n().t(
                    "errors.adjust.item_text_field_unverified", index=index
                )
            )
        try:
            if multi_fields is not None:
                ref_id = item.get("ref_id")
                if not ref_id:
                    raise ValueError(
                        get_i18n().t("errors.adjust.dataref_requires_ref_id")
                    )
                evidence_ids = item.get("evidence_ids")
                if isinstance(evidence_ids, str):
                    evidence_ids = [
                        value
                        for value in re.split(r"[,;\s]+", evidence_ids)
                        if value
                    ]
                result = apply_data_ref_adjustment(
                    run_dir=run_dir,
                    role_id=str(role_id),
                    ref_id=str(ref_id),
                    field="",
                    new_value="",
                    reason=str(reason),
                    fields={
                        key: (
                            value
                            if key == "inputs"
                            and isinstance(value, (list, tuple, type(None)))
                            else str(value)
                        )
                        for key, value in multi_fields.items()
                    },
                    evidence_ids=evidence_ids,
                    author=author,
                    allow_unverified=allow_unverified,
                    dry_run=dry_run,
                    source="file",
                    source_file=str(path),
                    confirmed=confirmed,
                    new_unit=item.get("new_unit"),
                )
            elif field in _TEXT_FIELDS:
                old_text = item.get("old_text", item.get("old"))
                if not old_text:
                    raise ValueError(
                        get_i18n().t("errors.adjust.text_requires_old_text")
                    )
                result = apply_text_adjustment(
                    run_dir=run_dir,
                    role_id=str(role_id),
                    field=str(field),
                    old_text=str(old_text),
                    new_text=str(new_value),
                    reason=str(reason),
                    author=author,
                    dry_run=dry_run,
                    source="file",
                    source_file=str(path),
                    confirmed=confirmed,
                )
            else:
                ref_id = item.get("ref_id")
                if not ref_id:
                    raise ValueError(
                        get_i18n().t("errors.adjust.dataref_requires_ref_id")
                    )
                evidence_ids = item.get("evidence_ids")
                if isinstance(evidence_ids, str):
                    evidence_ids = [
                        value
                        for value in re.split(r"[,;\s]+", evidence_ids)
                        if value
                    ]
                result = apply_data_ref_adjustment(
                    run_dir=run_dir,
                    role_id=str(role_id),
                    ref_id=str(ref_id),
                    field=str(field),
                    new_value=str(new_value),
                    reason=str(reason),
                    evidence_ids=evidence_ids,
                    author=author,
                    allow_unverified=allow_unverified,
                    dry_run=dry_run,
                    source="file",
                    source_file=str(path),
                    confirmed=confirmed,
                    new_unit=item.get("new_unit"),
                )
        except Exception as exc:
            field_label = (
                "+".join(sorted(multi_fields))
                if multi_fields is not None
                else field
            )
            raise ValueError(
                get_i18n().t(
                    "errors.adjust.item_failed",
                    index=index,
                    role_id=role_id,
                    field=field_label,
                    error=exc,
                )
            ) from exc
        results.append(result)
    return {"results": results, "source_file": str(path), "dry_run": dry_run}
