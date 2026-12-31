#!/usr/bin/env python3
"""Audit derived data_refs with the shared strict derived evaluator.

This script is intentionally standalone and read-only. It builds a per-role
data_ref dependency graph, evaluates formulas through
``tradingagents.evidence.derived_refs`` (the same AST/unit/period/basis
evaluator used by runtime ``data_refs`` validation), and reports values whose
stored ``value`` does not match the recomputed result or whose formula cannot
be strictly evaluated. It never writes role outputs.

The companion skill uses the JSON report to ask an LLM to inspect narrative
restatements and generate an ``adjust`` correction file for human review.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tradingagents.evidence import derived_refs  # noqa: E402


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _relative_diff(left: float, right: float) -> float:
    scale = max(abs(left), abs(right), 1e-12)
    return abs(left - right) / scale


def _unit_key(unit: Any) -> str:
    text = re.sub(r"[（(][^）)]*[）)]", "", str(unit or "")).strip().casefold()
    return re.sub(r"[\s_\-]+", "", text)


def _value_hints(value: float, unit: str) -> list[str]:
    hints: set[str] = set()
    key = _unit_key(unit)
    if key in {"%", "％", "percent", "pct"}:
        for scale in (1.0, 100.0):
            number = value * scale
            hints.add(f"{number:.4g}")
            hints.add(f"{number:.2f}")
            hints.add(f"{number:.1f}")
    else:
        for divisor in (1.0, 1e4, 1e8):
            number = value / divisor
            hints.add(f"{number:,.2f}")
            hints.add(f"{number:.2f}")
            hints.add(f"{number:.1f}")
    return sorted((hint for hint in hints if hint and hint != "0"), key=len, reverse=True)


def _narrative_hits(
    role_payload: dict[str, Any], value: float, unit: str
) -> list[dict[str, str]]:
    hints = _value_hints(value, unit)
    if not hints:
        return []
    fields: dict[str, str] = {}
    narrative = role_payload.get("narrative")
    if isinstance(narrative, str) and narrative:
        fields["narrative"] = narrative
    for key, value_obj in (role_payload.get("fields") or {}).items():
        if isinstance(value_obj, str) and value_obj:
            fields[key] = value_obj
    hits: list[dict[str, str]] = []
    for field, text in fields.items():
        for hint in hints:
            index = text.find(hint)
            if index < 0:
                continue
            hits.append(
                {
                    "field": field,
                    "hint": hint,
                    "context": text[max(0, index - 80) : index + 120],
                }
            )
            break
    return hits


def _dependents(refs: dict[str, dict[str, Any]], target: str) -> list[str]:
    found: set[str] = set()
    pending = [target]
    while pending:
        current = pending.pop()
        for ref_id, ref in refs.items():
            if ref_id in found or ref_id == target:
                continue
            inputs = [str(item) for item in (ref.get("inputs") or [])]
            formula = str(ref.get("formula") or "")
            if current in inputs or re.search(
                rf"(?<![A-Za-z0-9_-]){re.escape(current)}(?![A-Za-z0-9_-])",
                formula,
            ):
                found.add(ref_id)
                pending.append(ref_id)
    return sorted(found)


class _Resolver:
    """Resolve refs recursively using the shared derived evaluator."""

    def __init__(self, refs: dict[str, dict[str, Any]]) -> None:
        self.refs = refs
        self.cache: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}

    def resolve(
        self, ref_id: str, stack: tuple[str, ...] = ()
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if ref_id in self.cache:
            return self.cache[ref_id]
        ref = self.refs.get(ref_id)
        if ref is None:
            failure = {
                "ok": False,
                "status": "rejected",
                "reason_code": derived_refs.REASON_INPUT_MISSING,
                "detail": "missing_ref",
                "context": {"missing_refs": [ref_id]},
                "warnings": [],
            }
            return failure, self._meta(ref_id, ref, "rejected", False)
        if ref_id in stack:
            failure = {
                "ok": False,
                "status": "rejected",
                "reason_code": derived_refs.REASON_INPUT_MISSING,
                "detail": "cycle",
                "context": {"ref_id": ref_id},
                "warnings": [],
            }
            return failure, self._meta(ref_id, ref, "rejected", False)

        formula = str(ref.get("formula") or "").strip()
        inputs = list(ref.get("inputs") or [])
        if not formula and not inputs:
            approximate = bool(derived_refs._ref_looks_approximate(ref))
            stored = _to_float(ref.get("value"))
            status = "partial" if approximate else "verified"
            if stored is None:
                status = "rejected"
            meta = self._meta(ref_id, ref, status, approximate)
            ev = {
                "ok": stored is not None,
                "status": status,
                "reason_code": "" if stored is not None else derived_refs.REASON_INPUT_MISSING,
                "detail": "" if stored is not None else "non_numeric_input",
                "context": {"input": ref_id},
                "warnings": ["approximate_input"] if approximate else [],
                "inputs": [],
            }
            self.cache[ref_id] = (ev, meta)
            return ev, meta

        spec = derived_refs.parse_derived_spec(ref)
        resolved_inputs: dict[str, dict[str, Any]] = {}
        next_stack = stack + (ref_id,)
        for name in spec.get("input_ref_names") or []:
            if name not in self.refs:
                continue
            child_ev, child_meta = self.resolve(name, next_stack)
            resolved_inputs[name] = {
                "value": child_meta.get("value", 0.0),
                "unit": child_meta.get("unit", ""),
                "period": child_meta.get("period", ""),
                "basis": child_meta.get("basis", ""),
                "status": child_meta.get("status"),
                "approximate": bool(child_meta.get("approximate")),
            }
        ev = derived_refs.evaluate_derived_ref(ref, spec, resolved_inputs)
        if ev.get("ok"):
            warnings = list(ev.get("warnings") or [])
            approximate = "approximate_input" in warnings
            status = str(ev.get("status") or "verified")
            meta = self._meta(ref_id, ref, status, approximate)
        else:
            meta = self._meta(ref_id, ref, "rejected", False)
        self.cache[ref_id] = (ev, meta)
        return ev, meta

    @staticmethod
    def _meta(
        ref_id: str,
        ref: dict[str, Any] | None,
        status: str,
        approximate: bool,
    ) -> dict[str, Any]:
        stored = _to_float((ref or {}).get("value"))
        return {
            "ref_id": ref_id,
            "value": stored if stored is not None else 0.0,
            "unit": str((ref or {}).get("unit") or ""),
            "period": str((ref or {}).get("period") or ""),
            "basis": str((ref or {}).get("basis") or ""),
            "status": status,
            "approximate": approximate,
        }


def _failure_reason(reason_code: str, detail: str, context: dict[str, Any]) -> str:
    suffix = f" ({detail})" if detail else ""
    if context:
        try:
            rendered = json.dumps(context, ensure_ascii=False, sort_keys=True, default=str)
        except Exception:
            rendered = str(context)
        return f"{reason_code}{suffix}: {rendered}"
    return f"{reason_code}{suffix}"


def audit_run(run_dir: Path, roles: list[str] | None, tolerance: float) -> dict[str, Any]:
    run_dir = Path(run_dir)
    outputs_dir = run_dir / "outputs"
    if not outputs_dir.is_dir():
        raise FileNotFoundError(f"outputs directory not found: {outputs_dir}")
    findings: list[dict[str, Any]] = []
    unevaluable: list[dict[str, Any]] = []
    checked = 0

    candidates = roles or [path.stem for path in sorted(outputs_dir.glob("*.json"))]
    for role in candidates:
        path = outputs_dir / f"{role}.json"
        if not path.is_file():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        fields = payload.get("fields") or {}
        refs = {
            str(ref.get("ref_id")): ref
            for ref in fields.get("data_refs") or []
            if isinstance(ref, dict) and ref.get("ref_id")
        }
        resolver = _Resolver(refs)
        for ref_id, ref in refs.items():
            formula = str(ref.get("formula") or "").strip()
            if not formula:
                continue
            checked += 1
            unit = str(ref.get("unit") or "")
            stored = _to_float(ref.get("value"))
            ev, _meta = resolver.resolve(ref_id, ())
            if ev.get("ok"):
                continue
            reason_code = str(ev.get("reason_code") or "")
            detail = str(ev.get("detail") or "")
            context = dict(ev.get("context") or {})
            if stored is None:
                unevaluable.append(
                    {
                        "role": role,
                        "ref_id": ref_id,
                        "formula": formula,
                        "unit": unit,
                        "reason_code": derived_refs.REASON_INPUT_MISSING,
                        "detail": "non_numeric_input",
                        "reason": "stored value is not numeric",
                    }
                )
                continue
            if reason_code == derived_refs.REASON_VALUE_MISMATCH:
                computed = _to_float(context.get("computed"))
                if computed is None:
                    computed = 0.0
                candidates_to_compare = [
                    float(item)
                    for item in (context.get("candidates") or [computed])
                    if _to_float(item) is not None
                ] or [computed]
                best_diff = min(
                    _relative_diff(stored, candidate)
                    for candidate in candidates_to_compare
                )
                findings.append(
                    {
                        "role": role,
                        "ref_id": ref_id,
                        "metric": ref.get("metric"),
                        "formula": formula,
                        "stored_value": stored,
                        "computed_value": computed,
                        "computed_candidates": candidates_to_compare,
                        "unit": unit,
                        "relative_diff": best_diff,
                        "reason_code": reason_code,
                        "detail": detail,
                        "inputs": list(ev.get("inputs") or context.get("inputs") or []),
                        "dependents": _dependents(refs, ref_id),
                        "evidence_ids": list(ref.get("evidence_ids") or []),
                        "narrative_hits": _narrative_hits(payload, stored, unit),
                    }
                )
                continue
            unevaluable.append(
                {
                    "role": role,
                    "ref_id": ref_id,
                    "formula": formula,
                    "unit": unit,
                    "reason_code": reason_code,
                    "detail": detail,
                    "context": context,
                    "reason": _failure_reason(reason_code, detail, context),
                }
            )

    return {
        "run_id": run_dir.name,
        "run_dir": str(run_dir),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "tolerance": tolerance,
        "evaluator": "tradingagents.evidence.derived_refs",
        "checked_derived_refs": checked,
        "findings": findings,
        "unevaluable": unevaluable,
        "summary": {
            "findings": len(findings),
            "unevaluable": len(unevaluable),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", help="Run directory, for example runs/<run_id>")
    parser.add_argument(
        "--role",
        action="append",
        default=[],
        help="Limit to a role; repeatable",
    )
    parser.add_argument(
        "--tolerance",
        type=float,
        default=0.01,
        help="Relative tolerance recorded in the report (strict evaluator uses 1%%)",
    )
    parser.add_argument(
        "--output",
        help="Write the audit JSON to this path instead of stdout",
    )
    args = parser.parse_args()

    report = audit_run(Path(args.run_dir), args.role or None, args.tolerance)
    rendered = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered, encoding="utf-8")
        print(f"Derived-value audit written to: {output}")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
