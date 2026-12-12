#!/usr/bin/env python3
"""Audit derived data_refs for formula/value/dependency inconsistencies.

This script is intentionally standalone and read-only. It builds a per-role
data_ref dependency graph, evaluates only simple arithmetic formulas, and
reports values whose stored ``value`` does not match the recomputed result.
It never writes role outputs.

The companion skill uses the JSON report to ask an LLM to inspect narrative
restatements and generate an ``adjust`` correction file for human review.
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
UNITS_PATH = REPO_ROOT / "config" / "validation" / "units.yaml"

_BUILTIN_MULTIPLIERS = {
    "元": 1.0,
    "cny": 1.0,
    "rmb": 1.0,
    "usd": 1.0,
    "千元": 1_000.0,
    "万元": 10_000.0,
    "万": 10_000.0,
    "百万元": 1_000_000.0,
    "亿元": 100_000_000.0,
    "亿": 100_000_000.0,
    "十亿元": 1_000_000_000.0,
    "十亿": 1_000_000_000.0,
    "股": 1.0,
    "万股": 10_000.0,
    "亿股": 100_000_000.0,
}
_BUILTIN_DIMENSIONS = {
    **{key: "amount" for key in _BUILTIN_MULTIPLIERS},
    "%": "ratio",
    "％": "ratio",
    "percent": "ratio",
    "pct": "ratio",
    "倍": "ratio",
    "x": "ratio",
    "ratio": "ratio",
}

_ALLOWED_AST = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Constant,
    ast.Name,
    ast.Load,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.USub,
    ast.UAdd,
)


def _unit_key(unit: Any) -> str:
    text = re.sub(r"[（(][^）)]*[）)]", "", str(unit or "")).strip().casefold()
    return re.sub(r"[\s_\-]+", "", text)


def _load_units() -> tuple[dict[str, float], dict[str, str]]:
    multipliers = dict(_BUILTIN_MULTIPLIERS)
    dimensions = dict(_BUILTIN_DIMENSIONS)
    if not UNITS_PATH.is_file():
        return multipliers, dimensions
    try:
        import yaml

        data = yaml.safe_load(UNITS_PATH.read_text(encoding="utf-8")) or {}
    except Exception:
        return multipliers, dimensions
    for dimension, spec in (data.get("dimensions") or {}).items():
        if not isinstance(spec, dict):
            continue
        units = spec.get("units") or {}
        if isinstance(units, dict):
            for unit, multiplier in units.items():
                key = _unit_key(unit)
                dimensions.setdefault(key, str(dimension))
                try:
                    multipliers.setdefault(key, float(multiplier))
                except (TypeError, ValueError):
                    pass
        elif isinstance(units, (list, tuple)):
            for unit in units:
                dimensions.setdefault(_unit_key(unit), str(dimension))
    return multipliers, dimensions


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


def _evaluate_formula(
    formula: str,
    refs: dict[str, dict[str, Any]],
    multipliers: dict[str, float],
    dimensions: dict[str, str],
    stack: tuple[str, ...] = (),
) -> tuple[float, list[str]]:
    """Evaluate a simple arithmetic formula using ref values."""
    if not formula or any(char in formula for char in ("=", "，", "。", "（", "）")):
        raise ValueError("formula is not simple arithmetic")
    tree = ast.parse(formula, mode="eval")
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_AST):
            raise ValueError(f"unsupported formula node: {type(node).__name__}")

    used: list[str] = []

    def resolve(name: str) -> float:
        ref = refs.get(name)
        if ref is None:
            raise ValueError(f"missing input ref: {name}")
        if name in stack:
            raise ValueError(f"cyclic formula dependency: {' -> '.join(stack + (name,))}")
        nested = str(ref.get("formula") or "").strip()
        if nested:
            value, nested_used = _evaluate_formula(
                nested, refs, multipliers, dimensions, stack + (name,)
            )
            used.extend(nested_used)
            used.append(name)
            return value
        value = _to_float(ref.get("value"))
        if value is None:
            raise ValueError(f"input ref {name} has no numeric value")
        used.append(name)
        return value

    def walk(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            return resolve(node.id)
        if isinstance(node, ast.UnaryOp):
            value = walk(node.operand)
            if isinstance(node.op, ast.USub):
                return -value
            if isinstance(node.op, ast.UAdd):
                return value
            raise ValueError("unsupported unary operator")
        if isinstance(node, ast.BinOp):
            left = walk(node.left)
            right = walk(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                if right == 0:
                    raise ValueError("division by zero")
                return left / right
        raise ValueError(f"unsupported formula node: {type(node).__name__}")

    return walk(tree), list(dict.fromkeys(used))


def _formula_units_compatible(
    refs: dict[str, dict[str, Any]],
    inputs: list[str],
    target_unit: str,
    dimensions: dict[str, str],
) -> bool:
    """Return whether a formula can be evaluated without unit conversion.

    Amount formulas must use the target unit throughout. Ratio formulas may
    divide amounts and still produce a ratio/percent result.
    """
    target_dimension = dimensions.get(_unit_key(target_unit), "")
    for name in inputs:
        input_unit = str(refs.get(name, {}).get("unit") or "")
        if not input_unit or not target_unit:
            continue
        if target_dimension == "ratio":
            continue
        if _unit_key(input_unit) != _unit_key(target_unit):
            return False
    return True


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


def audit_run(run_dir: Path, roles: list[str] | None, tolerance: float) -> dict[str, Any]:
    run_dir = Path(run_dir)
    outputs_dir = run_dir / "outputs"
    if not outputs_dir.is_dir():
        raise FileNotFoundError(f"outputs directory not found: {outputs_dir}")
    multipliers, dimensions = _load_units()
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
        for ref_id, ref in refs.items():
            formula = str(ref.get("formula") or "").strip()
            if not formula:
                continue
            checked += 1
            unit = str(ref.get("unit") or "")
            stored = _to_float(ref.get("value"))
            try:
                computed, inputs = _evaluate_formula(
                    formula, refs, multipliers, dimensions
                )
                if not _formula_units_compatible(
                    refs, inputs, unit, dimensions
                ):
                    raise ValueError(
                        "formula mixes units; manual review required"
                    )
            except ValueError as exc:
                unevaluable.append(
                    {
                        "role": role,
                        "ref_id": ref_id,
                        "formula": formula,
                        "unit": unit,
                        "reason": str(exc),
                    }
                )
                continue
            if stored is None:
                unevaluable.append(
                    {
                        "role": role,
                        "ref_id": ref_id,
                        "formula": formula,
                        "unit": unit,
                        "reason": "stored value is not numeric",
                    }
                )
                continue

            key = _unit_key(unit)
            candidates_to_compare = [computed]
            if key in {"%", "％", "percent", "pct"} and abs(computed) <= 1.0:
                candidates_to_compare.append(computed * 100.0)
            best_diff = min(
                _relative_diff(stored, candidate)
                for candidate in candidates_to_compare
            )
            absolute_best = min(
                abs(stored - candidate) for candidate in candidates_to_compare
            )
            limit = max(abs(stored) * tolerance, 0.0005 if key in {"%", "％", "percent", "pct"} else 0.01)
            if absolute_best <= limit:
                continue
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
                    "inputs": inputs,
                    "dependents": _dependents(refs, ref_id),
                    "evidence_ids": list(ref.get("evidence_ids") or []),
                    "narrative_hits": _narrative_hits(payload, stored, unit),
                }
            )

    return {
        "run_id": run_dir.name,
        "run_dir": str(run_dir),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "tolerance": tolerance,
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
        help="Relative tolerance (default: 0.01)",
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
