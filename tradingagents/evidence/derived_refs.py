"""派生数据引用的严格求值器（data_refs 与 derived-value-audit 共用）。

本模块只做确定性计算：解析有限的算术表达式，按 ``inputs`` 递归取
同一角色已求值的 ``data_refs`` 或显式数字常量，复用 ``units.yaml`` 做量纲
与倍率换算，并检查期间/口径/近似输入。模块不读写 run 文件、不调用 LLM，
也不依赖 i18n；调用方（``data_refs.py`` / skill 脚本）负责展示文案与落盘。
"""

from __future__ import annotations

import ast
import math
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

REASON_FORMULA_INVALID = "formula_invalid"
REASON_INPUT_MISSING = "input_missing"
REASON_DIMENSION_MISMATCH = "dimension_mismatch"
REASON_PERIOD_MISMATCH = "period_mismatch"
REASON_BASIS_MISMATCH = "basis_mismatch"
REASON_VALUE_MISMATCH = "value_mismatch"
REASON_UNIT_MISMATCH = "unit_mismatch"
REASON_UNKNOWN_UNIT = "unknown_unit"
REASON_PRECISION_UNVERIFIED = "precision_unverified"

REASON_CODES = (
    REASON_FORMULA_INVALID,
    REASON_INPUT_MISSING,
    REASON_DIMENSION_MISMATCH,
    REASON_PERIOD_MISMATCH,
    REASON_BASIS_MISMATCH,
    REASON_VALUE_MISMATCH,
    REASON_UNIT_MISMATCH,
    REASON_UNKNOWN_UNIT,
    REASON_PRECISION_UNVERIFIED,
)

_DEFAULT_UNITS_PATH = (
    Path(__file__).resolve().parents[2] / "config" / "validation" / "units.yaml"
)

_PERCENT_LIKE_KEYS = {
    "%",
    "％",
    "percent",
    "percentage",
    "pct",
}
_RATIO_GENERIC_KEYS = {
    "ratio",
    "ratios",
    "dimensionless",
    "无量纲",
    "times",
    "multiple",
    "multiples",
    "x",
    "倍",
    "bps",
}
_DERIVED_BASIS_VALUES = {
    "derived",
    "calculation",
    "calculated",
    "computed",
    "computedvalue",
    "派生",
    "计算",
    "推算",
    "推导",
}
_ACCOUNTING_CONSOLIDATED_MARKERS = ("consolidated", "合并")
_ACCOUNTING_ATTRIBUTABLE_MARKERS = ("attributable", "归母", "归属于母公司", "归属")
_APPROX_MARKERS = (
    "接近",
    "大约",
    "约",
    "左右",
    "至少",
    "不低于",
    "不少于",
    "超过",
    "不足",
    "少于",
    "低于",
    "不到",
    "非精确",
    "approx",
    "roughly",
    "about",
    "around",
    "over",
    "under",
    "at least",
    "more than",
    "less than",
    "near",
    "estimated",
)
_APPROX_PATTERN = re.compile(
    r"(?:接近|大约|左右|约(?!定)|"
    r"近(?=[一二三四五六七八九十两\d]|九成|八成|千万|百万|万手|十万|亿元)|"
    r"[一二三四五六七八九十两\d]成|"
    r"(?:千|百|十|万|亿)?万?手?级|"
    r"超(?:过)?\s*[一二三四五六七八九十两\d]|"
    r"至少|不低于|不少于|不足|少于|低于|不到|超过|"
    r"approx|roughly|about|around|over|under|at least|more than|less than|near|estimated)",
    re.IGNORECASE,
)
_TTM_MARKERS = ("ttm", "ltm", "滚动", "近12", "最近12", "近四个季度")


def _unit_key(unit: Any, corrections: Mapping[str, str]) -> str:
    text = re.sub(r"[（(][^）)]*[）)]", "", str(unit or "")).strip().casefold()
    key = re.sub(r"[\s_\-]+", "", text)
    return corrections.get(key, key)


class _UnitTables:
    def __init__(self, path: Path | None = None) -> None:
        self.corrections: dict[str, str] = {}
        self.dimensions: dict[str, str] = {}
        self.multipliers: dict[str, float] = {}
        self.raw_units: dict[str, str] = {}
        self._load(Path(path) if path else _DEFAULT_UNITS_PATH)

    def _load(self, path: Path) -> None:
        if not path.is_file():
            return
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception:  # noqa: BLE001 - config issues fall back loudly upstream
            return
        if not isinstance(data, dict):
            return
        corrections = data.get("corrections") or {}
        if isinstance(corrections, dict):
            for source, target in corrections.items():
                source_key = _unit_key(source, {})
                target_key = _unit_key(target, {})
                if source_key and target_key:
                    self.corrections[source_key] = target_key
        dimensions = data.get("dimensions") or {}
        if not isinstance(dimensions, dict):
            return
        for dimension, spec in dimensions.items():
            if not isinstance(spec, dict):
                continue
            units = spec.get("units") or []
            if isinstance(units, dict):
                items = list(units.items())
            elif isinstance(units, (list, tuple)):
                items = [(unit, None) for unit in units]
            else:
                continue
            for unit, multiplier in items:
                key = _unit_key(unit, self.corrections)
                if not key:
                    continue
                self.dimensions.setdefault(key, str(dimension))
                self.raw_units.setdefault(key, str(unit))
                try:
                    value = float(multiplier) if multiplier is not None else 1.0
                except (TypeError, ValueError):
                    value = 1.0
                self.multipliers.setdefault(key, value)

    def spec(self, unit: Any) -> dict[str, Any]:
        raw = str(unit or "").strip()
        key = _unit_key(raw, self.corrections)
        dimension = self.dimensions.get(key, "")
        known = bool(dimension)
        if key in _PERCENT_LIKE_KEYS:
            percent_like = True
        elif dimension == "ratio" and key not in _RATIO_GENERIC_KEYS:
            percent_like = True
        else:
            percent_like = False
        return {
            "raw": raw,
            "key": key,
            "dimension": dimension,
            "known": known,
            "percent_like": percent_like,
            "multiplier": float(self.multipliers.get(key, 1.0)),
        }


_TABLES = _UnitTables()


def reload_units(path: Path | None = None) -> None:
    """Reload unit tables (used by tests or skill scripts pointing to a config)."""
    global _TABLES
    _TABLES = _UnitTables(path)


def unit_spec(unit: Any) -> dict[str, Any]:
    """Return dimension/multiplier metadata for a unit label."""
    return _TABLES.spec(unit)


def known_unit(unit: Any) -> bool:
    return bool(_TABLES.spec(unit)["known"])


def _dim_vector(spec: Mapping[str, Any]) -> dict[str, int]:
    if not spec.get("known"):
        return {f"unknown:{spec.get('key') or spec.get('raw') or ''}": 1}
    dimension = str(spec.get("dimension") or "")
    if not dimension or dimension == "ratio":
        return {}
    return {dimension: 1}


def _add_dims(a: Mapping[str, int], b: Mapping[str, int], sign: int = 1) -> dict[str, int]:
    result = dict(a)
    for key, exponent in b.items():
        result[key] = result.get(key, 0) + sign * exponent
        if result[key] == 0:
            del result[key]
    return result


class _FormulaError(ValueError):
    pass


class _DimensionError(ValueError):
    pass


class _UnknownUnitError(ValueError):
    pass


_FULLWIDTH_TRANSLATION = str.maketrans(
    {
        "０": "0",
        "１": "1",
        "２": "2",
        "３": "3",
        "４": "4",
        "５": "5",
        "６": "6",
        "７": "7",
        "８": "8",
        "９": "9",
        "（": "(",
        "）": ")",
        "＋": "+",
        "－": "-",
        "−": "-",
        "＊": "*",
        "×": "*",
        "／": "/",
        "÷": "/",
        "，": ",",
        "　": " ",
    }
)

_ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div)
_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_NUMERIC_CONSTANT_RE = re.compile(r"^[-+]?\d[\d,]*(?:\.\d+)?$")
# "name=value" constant entries (the analyst templates promise these):
# left side is a formula identifier, right side is a plain number. Anything
# else containing "=" (e.g. "100=percent") is an annotation and is ignored,
# not bound as an input.
_NAMED_CONSTANT_RE = re.compile(
    r"^(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?P<value>[-+]?\d[\d,]*(?:\.\d+)?)$"
)


def normalize_formula(formula: Any) -> str:
    """Normalize common arithmetic spellings before parsing."""
    text = str(formula or "").strip().translate(_FULLWIDTH_TRANSLATION)
    text = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", text)
    text = text.replace("^", "**")
    return text.strip()


def _validate_ast(node: ast.AST, names: set[str]) -> None:
    if isinstance(node, ast.Expression):
        _validate_ast(node.body, names)
        return
    if isinstance(node, ast.BinOp):
        if not isinstance(node.op, _ALLOWED_BINOPS):
            raise _FormulaError("operator")
        _validate_ast(node.left, names)
        _validate_ast(node.right, names)
        return
    if isinstance(node, ast.UnaryOp):
        if not isinstance(node.op, (ast.USub, ast.UAdd)):
            raise _FormulaError("unary_operator")
        _validate_ast(node.operand, names)
        return
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise _FormulaError("constant")
        return
    if isinstance(node, ast.Name):
        if not _IDENTIFIER_RE.match(node.id):
            raise _FormulaError("identifier")
        names.add(node.id)
        return
    raise _FormulaError(type(node).__name__)


def parse_derived_spec(ref: Mapping[str, Any]) -> dict[str, Any]:
    """Parse ``formula``/``inputs`` into an AST spec with deterministic errors."""
    raw_formula = str(ref.get("formula") or "").strip()
    raw_inputs = [str(item).strip() for item in (ref.get("inputs") or []) if str(item).strip()]
    spec: dict[str, Any] = {
        "ok": False,
        "reason_code": "",
        "formula": raw_formula,
        "normalized_formula": "",
        "inputs": raw_inputs,
        "names": [],
        "input_ref_names": [],
        "input_constants": {},
        "tree": None,
        "missing_input_bindings": [],
        "detail": "",
    }
    if not raw_formula:
        spec["reason_code"] = REASON_FORMULA_INVALID
        spec["detail"] = "missing_formula"
        return spec
    if not raw_inputs:
        spec["reason_code"] = REASON_INPUT_MISSING
        spec["detail"] = "empty_inputs"
        return spec

    normalized = normalize_formula(raw_formula)
    if not normalized:
        spec["reason_code"] = REASON_FORMULA_INVALID
        spec["detail"] = "empty_formula"
        return spec
    try:
        tree = ast.parse(normalized, mode="eval")
    except SyntaxError:
        spec["reason_code"] = REASON_FORMULA_INVALID
        spec["detail"] = "syntax_error"
        return spec
    names: set[str] = set()
    try:
        _validate_ast(tree, names)
    except _FormulaError as exc:
        spec["reason_code"] = REASON_FORMULA_INVALID
        spec["detail"] = str(exc)
        return spec

    input_ref_names: list[str] = []
    input_constants: dict[str, float] = {}
    for item in raw_inputs:
        if _NUMERIC_CONSTANT_RE.match(item):
            try:
                value = float(item.replace(",", ""))
            except ValueError:
                value = None
            if value is not None:
                # A numeric literal input is used directly by the AST; keep it
                # recorded for auditing but do not bind a synthetic name.
                spec.setdefault("numeric_input_values", []).append(value)
                continue
        named = _NAMED_CONSTANT_RE.match(item)
        if named:
            # "name=value" constants are bound by name so the formula can
            # reference them; they carry no unit (dimensionless).
            try:
                constant_value = float(named.group("value").replace(",", ""))
            except ValueError:
                constant_value = None
            if constant_value is not None:
                input_constants[named.group("name")] = constant_value
                continue
        if "=" in item:
            # Not a ref_id and not a bindable constant (e.g. "100=percent"):
            # treat it as an annotation instead of an unresolvable input.
            spec.setdefault("ignored_input_annotations", []).append(item)
            continue
        input_ref_names.append(item)

    input_names = set(input_ref_names) | set(input_constants)
    unbound = sorted(name for name in names if name not in input_names)
    if unbound:
        spec["reason_code"] = REASON_INPUT_MISSING
        spec["detail"] = "unbound_names"
        spec["missing_input_bindings"] = unbound
        return spec

    spec.update(
        {
            "ok": True,
            "normalized_formula": normalized,
            "names": sorted(names),
            "input_ref_names": input_ref_names,
            "input_constants": input_constants,
            "tree": tree,
        }
    )
    return spec


def _parse_tree_number(node: ast.AST) -> float:
    value = getattr(node, "value", None)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _FormulaError("constant")
    result = float(value)
    if not math.isfinite(result):
        raise _FormulaError("non_finite")
    return result


def _is_zero_literal(node: ast.AST) -> bool:
    """Whether an AST node is a literal numeric zero (``0`` / ``0.0``)."""
    if isinstance(node, ast.Expression):
        return _is_zero_literal(node.body)
    if isinstance(node, ast.Constant):
        value = getattr(node, "value", None)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        return value == 0
    return False


def _names_in_subtree(node: ast.AST) -> set[str]:
    """Collect every input name referenced inside an AST subtree."""
    found: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            found.add(child.id)
    return found


def _formula_combines_basis_by_add_sub(
    node: ast.AST,
    basis_kinds: Mapping[str, set[str]],
) -> bool:
    """Whether any Add/Sub node mixes consolidated and attributable inputs.

    A pure ratio such as ``attributable_net_income / consolidated_revenue``
    mixes accounting bases only through multiplication/division and is a
    legitimate financial ratio. Adding or subtracting a consolidated figure
    and an attributable figure ("归母净利 + 合并营收") is an accounting-basis
    conflict. An Add/Sub that only combines inputs of the same basis (for
    example ``(A1 + A2) / B1``) does not conflict. Returns True only when an
    Add/Sub subtree contains both accounting kinds.
    """
    if isinstance(node, ast.Expression):
        return _formula_combines_basis_by_add_sub(node.body, basis_kinds)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
        kinds: set[str] = set()
        for name in _names_in_subtree(node):
            kinds.update(basis_kinds.get(name, ()))
        if {"consolidated", "attributable"} <= kinds:
            return True
    return any(
        _formula_combines_basis_by_add_sub(child, basis_kinds)
        for child in ast.iter_child_nodes(node)
    )


def _eval_node(
    node: ast.AST,
    leaves: Mapping[str, tuple[float, dict[str, int]]],
) -> tuple[float, dict[str, int]]:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, leaves)
    if isinstance(node, ast.Constant):
        return _parse_tree_number(node), {}
    if isinstance(node, ast.Name):
        if node.id not in leaves:
            raise _FormulaError(f"missing:{node.id}")
        value, dims = leaves[node.id]
        return float(value), dict(dims)
    if isinstance(node, ast.UnaryOp):
        value, dims = _eval_node(node.operand, leaves)
        if isinstance(node.op, ast.USub):
            return -value, dims
        return value, dims
    if isinstance(node, ast.BinOp):
        left_value, left_dims = _eval_node(node.left, leaves)
        right_value, right_dims = _eval_node(node.right, leaves)
        if isinstance(node.op, (ast.Add, ast.Sub)):
            if left_dims != right_dims:
                # A literal zero is dimensionally neutral: "0 - amount" is
                # "-amount" and "amount - 0" is "amount". Only a zero constant
                # may adopt the other side's dimension; a non-zero
                # dimensionless constant added to a dimensioned value
                # ("5 - amount", "1 + ratio") is still rejected.
                if _is_zero_literal(node.left):
                    left_dims = right_dims
                elif _is_zero_literal(node.right):
                    right_dims = left_dims
                else:
                    raise _DimensionError("add_sub")
            if isinstance(node.op, ast.Add):
                return left_value + right_value, left_dims
            return left_value - right_value, left_dims
        if isinstance(node.op, ast.Mult):
            return left_value * right_value, _add_dims(left_dims, right_dims, 1)
        if isinstance(node.op, ast.Div):
            if right_value == 0:
                raise _FormulaError("division_by_zero")
            return left_value / right_value, _add_dims(left_dims, right_dims, -1)
    raise _FormulaError(type(node).__name__)


def _values_match(value: float, expected: float) -> bool:
    tolerance = max(abs(expected) * 1e-2, 0.01)
    return abs(value - expected) <= tolerance


def period_key(value: Any) -> str | None:
    """Return a comparable period token; range/TTM/text returns ``None``."""
    from tradingagents.evidence.record_dates import normalize_date

    text = str(value or "").strip().translate(_FULLWIDTH_TRANSLATION)
    if not text:
        return None
    lowered = text.casefold()
    if any(marker in lowered for marker in _TTM_MARKERS):
        return None
    if re.search(r"[~～至]|\bto\b", text):
        return None
    year_match = re.fullmatch(r"(\d{4})(?:年度|年|FY|fy)?", text)
    if year_match:
        return f"Y{year_match.group(1)}"
    quarter_match = re.fullmatch(
        r"(\d{4})\s*(?:年)?\s*(?:第?\s*([1-4一二三四])\s*季度|季度)?", text
    )
    if quarter_match and ("季度" in text or re.search(r"季度", text)):
        quarter_text = quarter_match.group(2) or ""
        quarter = {"一": 1, "二": 2, "三": 3, "四": 4}.get(quarter_text, quarter_text)
        if str(quarter).isdigit():
            return f"{quarter_match.group(1)}Q{quarter}"
    q_match = re.fullmatch(r"(\d{4})\s*[Qq]\s*([1-4])", text)
    if q_match:
        return f"{q_match.group(1)}Q{q_match.group(2)}"
    date = normalize_date(text)
    if date:
        # Only accept compact single-period spellings; normalize_date searches
        # substrings, so require the text itself to be one period token.
        compact = re.fullmatch(
            r"(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{8}"
            r"|\d{4}年\d{1,2}月(?:份)?(?:\d{1,2}[日号]?)?|\d{4}[-/.]\d{1,2})",
            text,
        )
        if compact:
            if re.fullmatch(r"\d{4}[-/.]\d{1,2}", text):
                return date[:6]
            if re.fullmatch(r"\d{4}年\d{1,2}月(?:份)?", text):
                return date[:6]
            y, m, d = date[:4], date[4:6], date[6:8]
            quarter = {
                "0331": "Q1",
                "0630": "Q2",
                "0930": "Q3",
                "1231": "Q4",
            }.get(f"{m}{d}")
            if quarter:
                return f"{y}{quarter}"
            return date
    return None


def _normalize_basis(value: Any) -> str:
    return re.sub(r"[\s_\-]+", "", str(value or "").strip().casefold())


def _is_derived_basis(value: Any) -> bool:
    key = _normalize_basis(value)
    return not key or key in _DERIVED_BASIS_VALUES


def _accounting_basis_kinds(value: Any) -> set[str]:
    """Classify a basis label into accounting-basis kinds.

    Source-category labels (``major_holders`` / ``share_capital`` /
    ``holder_record`` etc.) return an empty set so they do not conflict with
    each other in same-period share-count formulas. Accounting conflicts such
    as consolidated vs attributable still produce both kinds.
    """
    key = _normalize_basis(value)
    if not key:
        return set()
    kinds: set[str] = set()
    if any(marker in key for marker in _ACCOUNTING_CONSOLIDATED_MARKERS):
        kinds.add("consolidated")
    if any(marker in key for marker in _ACCOUNTING_ATTRIBUTABLE_MARKERS):
        kinds.add("attributable")
    return kinds


def _ref_looks_approximate(ref: Mapping[str, Any]) -> bool:
    # Only quote/metric/note wording counts as an approximation marker: basis
    # values like "estimated" may leak into every derived ref in a role output
    # and would otherwise mask every precision failure.
    haystack = " ".join(
        str(ref.get(key) or "")
        for key in ("quote", "metric", "note")
    ).casefold()
    if any(marker in haystack for marker in _APPROX_MARKERS):
        return True
    return bool(_APPROX_PATTERN.search(haystack))


def _failure(
    reason_code: str,
    *,
    detail: str = "",
    context: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "ok": False,
        "status": "rejected",
        "reason_code": reason_code,
        "detail": detail,
        "context": dict(context or {}),
    }


def evaluate_derived_ref(
    ref: Mapping[str, Any],
    spec: Mapping[str, Any],
    resolved_inputs: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Evaluate a parsed derived ref using already-validated inputs.

    ``resolved_inputs`` maps input ref_id to ``value/unit/period/basis/status/
    approximate`` metadata produced by ``data_refs.validate_data_refs``.
    """
    if not spec.get("ok"):
        return _failure(
            str(spec.get("reason_code") or REASON_FORMULA_INVALID),
            detail=str(spec.get("detail") or ""),
            context={
                "missing_names": spec.get("missing_input_bindings") or [],
                "inputs": spec.get("inputs") or [],
            },
        )

    input_names: list[str] = list(spec.get("input_ref_names") or [])
    missing = [name for name in input_names if name not in resolved_inputs]
    if missing:
        return _failure(
            REASON_INPUT_MISSING,
            detail="missing_refs",
            context={"missing_refs": missing},
        )
    rejected_inputs = [
        name
        for name in input_names
        if str(resolved_inputs[name].get("status") or "") == "rejected"
    ]
    if rejected_inputs:
        return _failure(
            REASON_INPUT_MISSING,
            detail="rejected_inputs",
            context={"rejected_inputs": rejected_inputs},
        )

    leaves: dict[str, tuple[float, dict[str, int]]] = {}
    for name in input_names:
        item = resolved_inputs[name]
        unit_info = unit_spec(item.get("unit"))
        try:
            numeric = float(item.get("value"))
        except (TypeError, ValueError):
            return _failure(
                REASON_INPUT_MISSING,
                detail="non_numeric_input",
                context={"input": name},
            )
        if not unit_info["known"]:
            # Unknown units are only usable when they cancel in the formula
            # (same unit divided by itself). Track them symbolically.
            dims = _dim_vector(unit_info)
            leaves[name] = (numeric, dims)
            continue
        multiplier = float(unit_info["multiplier"])
        if unit_info["percent_like"]:
            # Percent-like inputs are ratios (10% -> 0.1) for dimension algebra.
            numeric = numeric / 100.0
            multiplier = 1.0
        leaves[name] = (numeric * multiplier, _dim_vector(unit_info))

    for index, constant in enumerate(spec.get("numeric_input_values") or []):
        leaves[f"__const_{index}"] = (float(constant), {})

    # "name=value" constants bound by name (dimensionless, no unit).
    for name, constant in (spec.get("input_constants") or {}).items():
        try:
            leaves[name] = (float(constant), {})
        except (TypeError, ValueError):
            return _failure(
                REASON_INPUT_MISSING,
                detail="non_numeric_constant",
                context={"input": name},
            )

    tree = spec.get("tree")
    try:
        result_value, result_dims = _eval_node(tree, leaves)
    except _DimensionError as exc:
        return _failure(REASON_DIMENSION_MISMATCH, detail=str(exc))
    except _UnknownUnitError as exc:
        return _failure(REASON_UNKNOWN_UNIT, detail=str(exc))
    except _FormulaError as exc:
        return _failure(REASON_FORMULA_INVALID, detail=str(exc))

    unknown_keys = [key for key in result_dims if key.startswith("unknown:")]
    if unknown_keys:
        return _failure(
            REASON_UNKNOWN_UNIT,
            detail="unknown_input_unit",
            context={"unknown_units": unknown_keys},
        )

    output_unit = unit_spec(ref.get("unit"))
    if not output_unit["known"]:
        return _failure(
            REASON_UNKNOWN_UNIT,
            detail="unknown_output_unit",
            context={
                "unit": str(ref.get("unit") or ""),
                "result_dimensions": sorted(
                    key for key in result_dims if not key.startswith("unknown:")
                ),
                "computed": result_value,
            },
        )
    output_dims = _dim_vector(output_unit)
    if result_dims != output_dims:
        return _failure(
            REASON_DIMENSION_MISMATCH,
            detail="output_unit",
            context={
                "result_dimensions": sorted(result_dims),
                "output_dimensions": sorted(output_dims),
                "unit": str(ref.get("unit") or ""),
            },
        )

    normalized_formula = str(spec.get("normalized_formula") or "")
    has_hundred = bool(re.search(r"(?<!\d)100(?!\d)", normalized_formula))
    candidates: list[float] = []
    if not result_dims:
        if output_unit["percent_like"]:
            candidates = [result_value, result_value * 100.0]
            if has_hundred or abs(result_value) > 2.0:
                primary = result_value
            else:
                primary = result_value * 100.0
        else:
            candidates = [result_value]
            primary = result_value
    else:
        multiplier = float(output_unit["multiplier"]) or 1.0
        primary = result_value / multiplier
        candidates = [primary]

    try:
        reported_value = float(ref.get("value"))
    except (TypeError, ValueError):
        reported_value = float("nan")
    matched = any(_values_match(reported_value, candidate) for candidate in candidates)
    if not matched:
        return _failure(
            REASON_VALUE_MISMATCH,
            detail="value_mismatch",
            context={
                "computed": primary,
                "candidates": candidates,
                "formula": spec.get("formula"),
                "inputs": spec.get("inputs"),
            },
        )

    # Period and basis checks happen after formula/dimension/value so a wrong
    # formula is reported as such, while otherwise-valid values with a period
    # or basis mismatch get the specific reason code.
    periods: list[tuple[str, str]] = []
    for name in input_names:
        raw_period = str(resolved_inputs[name].get("period") or "").strip()
        key = period_key(raw_period)
        if key:
            periods.append((name, raw_period))
    output_period_raw = str(ref.get("period") or "").strip()
    output_period_key = period_key(output_period_raw)
    range_like_output = bool(
        re.search(r"[~～至]|\bto\b", output_period_raw)
        or any(marker in output_period_raw.casefold() for marker in _TTM_MARKERS)
    )
    if output_period_key and periods and not range_like_output:
        input_period_keys = {period_key(raw_period) for _name, raw_period in periods if period_key(raw_period)}
        match_found = output_period_key in input_period_keys
        if not match_found and output_period_key.startswith("Y"):
            out_year = output_period_key[1:]
            match_found = all(str(raw_p).startswith(out_year) for _name, raw_p in periods)
        if not match_found and re.fullmatch(r"\d{4}", output_period_key):
            match_found = all(str(raw_p).startswith(output_period_key) for _name, raw_p in periods)

        if not match_found:
            unique_inputs = sorted({raw_period for _name, raw_period in periods})
            return _failure(
                REASON_PERIOD_MISMATCH,
                detail="period_mismatch",
                context={
                    "output_period": output_period_raw,
                    "input_periods": unique_inputs,
                    "expected_period": unique_inputs[0] if len(unique_inputs) == 1 else "",
                },
            )

    output_basis_wild = _is_derived_basis(ref.get("basis"))
    input_basis_values: list[tuple[str, str, str]] = []
    input_accounting_kinds: set[str] = set()
    for name in input_names:
        raw_basis = str(resolved_inputs[name].get("basis") or "").strip()
        if _is_derived_basis(raw_basis):
            continue
        input_basis_values.append((name, raw_basis, _normalize_basis(raw_basis)))
        input_accounting_kinds.update(_accounting_basis_kinds(raw_basis))
    raw_input_bases = [raw for _name, raw, _key in input_basis_values]
    if {"consolidated", "attributable"} <= input_accounting_kinds:
        # A pure ratio (attributable net income / consolidated revenue,
        # FCF / attributable net income) legitimately mixes accounting bases
        # through multiplication/division. Only an Add/Sub that combines the
        # two bases ("归母净利 + 合并营收") is an accounting-basis conflict.
        basis_kinds = {
            name: _accounting_basis_kinds(raw)
            for name, raw, _key in input_basis_values
            if _accounting_basis_kinds(raw)
        }
        tree = spec.get("tree")
        mixes_bases_by_add_sub = (
            _formula_combines_basis_by_add_sub(tree, basis_kinds)
            if tree is not None
            else True
        )
        if mixes_bases_by_add_sub:
            return _failure(
                REASON_BASIS_MISMATCH,
                detail="input_basis_mismatch",
                context={
                    "input_bases": raw_input_bases,
                    "output_basis": str(ref.get("basis") or ""),
                },
            )
        # Ratio across bases: the output basis may be either input basis (or a
        # derived/wild label). Keep the existing output-basis check below for
        # same-basis formulas, but skip the "expected one basis" requirement
        # because both bases are legitimately present.
        output_basis_wild = True
    output_accounting_kinds = _accounting_basis_kinds(ref.get("basis"))
    if not output_basis_wild and output_accounting_kinds:
        accounting_conflict = (
            {"consolidated", "attributable"} <= output_accounting_kinds
            or bool(
                input_accounting_kinds
                and not (output_accounting_kinds & input_accounting_kinds)
            )
        )
        if accounting_conflict:
            expected_basis = ""
            for _name, raw, _key in input_basis_values:
                if _accounting_basis_kinds(raw) & input_accounting_kinds:
                    expected_basis = raw
                    break
            if not expected_basis and input_basis_values:
                expected_basis = input_basis_values[0][1]
            return _failure(
                REASON_BASIS_MISMATCH,
                detail="output_basis_mismatch",
                context={
                    "input_bases": raw_input_bases,
                    "output_basis": str(ref.get("basis") or ""),
                    "expected_basis": expected_basis,
                },
            )

    warnings: list[str] = []
    approximate_inputs = [
        name
        for name in input_names
        if bool(resolved_inputs[name].get("approximate"))
    ]
    if approximate_inputs:
        if not _ref_looks_approximate(ref):
            return _failure(
                REASON_PRECISION_UNVERIFIED,
                detail="approximate_input",
                context={
                    "approximate_inputs": approximate_inputs,
                    "computed": primary,
                },
            )
        warnings.append("approximate_input")

    partial_inputs = [
        name
        for name in input_names
        if str(resolved_inputs[name].get("status") or "") != "verified"
    ]
    status = "verified"
    if approximate_inputs or partial_inputs:
        status = "partial"
        if partial_inputs and "partial_input" not in warnings:
            warnings.append("partial_input")

    return {
        "ok": True,
        "status": status,
        "reason_code": "",
        "detail": "",
        "computed": primary,
        "candidates": candidates,
        "warnings": warnings,
        "inputs": list(input_names),
    }
