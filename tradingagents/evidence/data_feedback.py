"""聚合分析师 data_suggestions，形成可追踪的数据反馈闭环。"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from tradingagents.evidence.context.tools import (
    EvidenceTypeDefinition,
    default_evidence_type_config_dir,
    load_evidence_type_definitions,
)

_PRIORITY_RANK = {"high": 3, "medium": 2, "low": 1}
_STATUS_RANK = {
    "missing_capability": 3,
    "insufficient_fields": 2,
    "unread_existing": 1,
}
_REPORTABLE_STATUSES = {"missing_capability", "insufficient_fields"}

# 仅用于把模型常见的 category 文本映射到当前证据类型；不是 provider 元数据。
_CATEGORY_TYPE_HINTS = {
    "income_statement": "fundamentals_raw_income",
    "balance_sheet": "fundamentals_raw_balance",
    "cash_flow": "fundamentals_raw_cashflow",
    "cashflow": "fundamentals_raw_cashflow",
    "insider_transactions": "fundamentals_raw_insider",
    "insider": "fundamentals_raw_insider",
    "technical_indicators": "market_raw_indicators",
    "technical": "market_raw_indicators",
    "market_raw_kline": "market_raw_kline",
    "price_history": "market_raw_kline",
    "market_raw_snapshot": "market_raw_snapshot",
    "market_verified_snapshot": "market_raw_snapshot",
    "macro_raw": "macro_raw",
    "macro_indicators": "macro_raw",
    "global_news_raw": "global_news_raw",
    "news_raw_company": "news_raw",
    "news_raw": "news_raw",
    "social_sentiment": "social_sentiment",
}

# 当模型使用自然语言 category 时，用这些关键词做保守映射；未匹配项保持为新增能力。
_TEXT_TYPE_HINTS = (
    ("stocktwits", "sentiment_social_stocktwits"),
    ("reddit", "sentiment_social_reddit"),
    ("form 4", "fundamentals_raw_insider"),
    ("insider", "fundamentals_raw_insider"),
    ("roic", "fundamentals_raw_ratios"),
    ("valuation multiple", "fundamentals_raw_ratios"),
    ("segment", "fundamentals_raw_income"),
    ("macro", "macro_raw"),
    ("fed ", "macro_raw"),
    ("cpi", "macro_raw"),
    ("yield curve", "macro_raw"),
    ("全球宏观新闻", "news_raw_global"),
    ("全球新闻", "news_raw_global"),
    ("海外新闻", "news_raw_global"),
    ("宏观", "macro_raw"),
    ("gdp", "macro_raw"),
    ("ppi", "macro_raw"),
    ("pmi", "macro_raw"),
    ("社融", "macro_raw"),
    ("货币供应", "macro_raw"),
    ("利润表", "fundamentals_raw_income"),
    ("资产负债表", "fundamentals_raw_balance"),
    ("现金流量表", "fundamentals_raw_cashflow"),
    ("股东名册", "fundamentals_raw_insider"),
    ("股东结构", "fundamentals_raw_insider"),
    ("主要股东", "fundamentals_raw_insider"),
    ("k线", "market_raw_kline"),
    ("收盘价", "market_raw_kline"),
    ("技术指标", "market_raw_indicators"),
    ("intraday", "market_raw_kline"),
    ("higher-frequency", "market_raw_kline"),
    ("volume profile", "market_raw_kline"),
)

# 这些诉求通常需要新增数据源或新增证据类型，不能被宽泛 category 误映射到现有类型。
_NEW_CAPABILITY_KEYWORDS = (
    "options flow",
    "open interest",
    "short interest",
    "institutional ownership",
    "peer comparison",
    "sector/peer",
    "earnings call",
    "transcript",
    "sec filing",
    "8-k",
    "10-q",
    "regulatory news",
    "byd",
)


def normalize_data_suggestions(
    items: Any,
    source_role: str,
) -> list[dict[str, Any]]:
    """把字符串或对象形式的 data_suggestions 统一为稳定结构。"""
    if not isinstance(items, list):
        return []
    normalized: list[dict[str, Any]] = []
    for item in items:
        entry = _normalize_item(item, source_role)
        if entry is not None:
            normalized.append(entry)
    return normalized


def _normalize_item(item: Any, source_role: str) -> dict[str, Any] | None:
    if isinstance(item, str):
        suggestion = item.strip()
        if not suggestion:
            return None
        return _make_item(
            category="other",
            suggested_evidence_type=None,
            fields=[],
            coverage=None,
            suggestion=suggestion,
            reason="",
            impact=None,
            priority="medium",
            source_role=source_role,
        )
    if not isinstance(item, dict):
        return None

    suggestion = _first_text(
        item,
        "suggestion",
        "recommendation",
        "data_suggestion",
        "description",
    )
    if not suggestion:
        return None
    fields = item.get("fields")
    if not isinstance(fields, list):
        fields = []
    fields = [str(field).strip() for field in fields if str(field).strip()]

    return _make_item(
        category=_first_text(item, "category", "data_category") or "other",
        suggested_evidence_type=_first_text(
            item,
            "suggested_evidence_type",
            "evidence_type",
            "data_type",
        ),
        fields=fields,
        coverage=_first_text(item, "coverage", "frequency", "period", "granularity"),
        suggestion=suggestion,
        reason=_first_text(item, "reason", "rationale", "expected_benefit") or "",
        impact=_first_text(item, "impact", "expected_impact"),
        priority=_normalize_priority(item.get("priority")),
        source_role=source_role,
    )


def _make_item(
    *,
    category: str,
    suggested_evidence_type: str | None,
    fields: list[str],
    coverage: str | None,
    suggestion: str,
    reason: str,
    impact: str | None,
    priority: str,
    source_role: str,
) -> dict[str, Any]:
    return {
        "category": category,
        "suggested_evidence_type": suggested_evidence_type,
        "fields": fields,
        "coverage": coverage,
        "suggestion": suggestion,
        "reason": reason,
        "impact": impact,
        "priority": priority,
        "source_roles": [source_role],
    }


def aggregate_data_feedback(
    outputs: Mapping[str, Any],
    evidence_items: Iterable[Any],
    run_id: str,
    type_definitions: list[EvidenceTypeDefinition] | None = None,
) -> dict[str, Any]:
    """合并、去重并分类所有角色的 data_suggestions。"""
    if type_definitions is None:
        type_definitions = load_evidence_type_definitions(
            default_evidence_type_config_dir()
        )
    evidence_items = list(evidence_items)

    available_source_types = {
        str(_evidence_type(item))
        for item in evidence_items
        if _evidence_type(item)
    }
    known_names, source_to_canonicals = _type_maps(
        type_definitions,
        available_source_types,
    )
    available_canonical = _available_canonical_types(
        evidence_items,
        type_definitions,
    )
    unread_by_role = _unread_types_by_role(outputs)
    evidence_types_by_id = {
        str(_evidence_value(item, "evidence_id")).casefold(): _evidence_type(item)
        for item in evidence_items
        if _evidence_value(item, "evidence_id") and _evidence_type(item)
    }

    merged: dict[tuple[Any, ...], dict[str, Any]] = {}
    for role_id, output in outputs.items():
        fields = getattr(output, "fields", {}) or {}
        for item in normalize_data_suggestions(
            fields.get("data_suggestions"),
            role_id,
        ):
            item["resolved_evidence_type"] = _resolve_evidence_type(
                item,
                known_names,
                evidence_types_by_id,
            )
            key = _dedupe_key(item)
            existing = merged.get(key)
            if existing is None:
                merged[key] = item
                continue
            existing["source_roles"] = sorted(
                set(existing["source_roles"]) | set(item["source_roles"])
            )
            if _PRIORITY_RANK[item["priority"]] > _PRIORITY_RANK[existing["priority"]]:
                existing["priority"] = item["priority"]
            if len(item["reason"]) > len(existing["reason"]):
                existing["reason"] = item["reason"]
            if item.get("impact") and not existing.get("impact"):
                existing["impact"] = item["impact"]

    feedback_items = []
    for item in merged.values():
        item["status"] = _classify_status(
            item,
            available_source_types,
            available_canonical,
            unread_by_role,
            source_to_canonicals,
        )
        feedback_items.append(item)

    feedback_items.sort(
        key=lambda item: (
            -_STATUS_RANK[item["status"]],
            -_PRIORITY_RANK[item["priority"]],
            item["suggestion"].casefold(),
        )
    )
    for index, item in enumerate(feedback_items, start=1):
        item["feedback_id"] = f"df-{index:04d}"

    summary = {
        "total": len(feedback_items),
        "by_status": _count_by(feedback_items, "status"),
        "by_priority": _count_by(feedback_items, "priority"),
    }
    return {
        "run_id": run_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": summary,
        "items": feedback_items,
    }


def _evidence_type(item: Any) -> str | None:
    if isinstance(item, Mapping):
        value = item.get("evidence_type") or item.get("type")
    else:
        value = getattr(item, "evidence_type", None)
    return str(value) if value else None


def _type_maps(
    type_definitions: list[EvidenceTypeDefinition],
    available_source_types: set[str],
) -> tuple[dict[str, str], dict[str, set[str]]]:
    """返回 casefold 名称映射，以及来源类型可对应的 canonical type 集合。"""
    known: dict[str, str] = {}
    source_to_canonicals: dict[str, set[str]] = defaultdict(set)
    for name in available_source_types:
        known.setdefault(name.casefold(), name)
    for definition in type_definitions:
        canonical = definition.canonical_type
        known.setdefault(canonical.casefold(), canonical)
        source_to_canonicals[canonical].add(canonical)
        for alias in definition.aliases:
            known.setdefault(alias.evidence_type.casefold(), alias.evidence_type)
            source_to_canonicals[alias.evidence_type].add(canonical)
    return known, dict(source_to_canonicals)


def _available_canonical_types(
    evidence_items: list[Any],
    type_definitions: list[EvidenceTypeDefinition],
) -> set[str]:
    """按每条证据的 source type + provider + method 解析实际存在的 canonical type。"""
    result: set[str] = set()
    for item in evidence_items:
        source = _evidence_type(item)
        if not source:
            continue
        provider = _evidence_value(item, "provider")
        method = _evidence_value(item, "method")
        matches: list[tuple[int, str]] = []
        for definition in type_definitions:
            canonical = definition.canonical_type
            if not definition.aliases and source == canonical:
                matches.append((0, canonical))
            for alias in definition.aliases:
                if (
                    alias.evidence_type == source
                    and (alias.provider_id is None or alias.provider_id == provider)
                    and (alias.method is None or alias.method == method)
                ):
                    matches.append((alias.specificity, canonical))
        if matches:
            max_specificity = max(specificity for specificity, _ in matches)
            result.update(
                canonical
                for specificity, canonical in matches
                if specificity == max_specificity
            )
        else:
            result.add(source)
    return result


def _evidence_value(item: Any, key: str) -> str | None:
    if isinstance(item, Mapping):
        value = item.get(key)
    else:
        value = getattr(item, key, None)
    return str(value) if value else None


def _unread_types_by_role(outputs: Mapping[str, Any]) -> dict[str, set[str]]:
    result: dict[str, set[str]] = defaultdict(set)
    for role_id, output in outputs.items():
        fields = getattr(output, "fields", {}) or {}
        coverage = fields.get("evidence_coverage")
        if not isinstance(coverage, dict):
            continue
        missing_by_type = coverage.get("missing_by_type")
        if not isinstance(missing_by_type, dict):
            continue
        for type_key in missing_by_type:
            for part in str(type_key).split(","):
                part = part.strip()
                if part:
                    result[role_id].add(part)
    return result


def _resolve_evidence_type(
    item: dict[str, Any],
    known_names: Mapping[str, str],
    evidence_types_by_id: Mapping[str, str] | None = None,
) -> str | None:
    explicit = item.get("suggested_evidence_type")
    if isinstance(explicit, str) and explicit.strip():
        resolved = known_names.get(explicit.strip().casefold())
        if resolved:
            return resolved

    category = str(item.get("category") or "").casefold()
    text = f"{category} {item.get('suggestion', '')}".casefold()
    if any(keyword in text for keyword in _NEW_CAPABILITY_KEYWORDS):
        return None

    hint = _CATEGORY_TYPE_HINTS.get(category)
    if hint:
        resolved = known_names.get(hint.casefold())
        if resolved:
            return resolved

    if evidence_types_by_id:
        referenced: dict[str, int] = defaultdict(int)
        for ref_id in re.findall(r"\bev-\d+\b", text):
            target = evidence_types_by_id.get(ref_id.casefold())
            if not target:
                continue
            resolved = known_names.get(target.casefold())
            if resolved:
                referenced[resolved] += 1
        if referenced:
            return max(
                referenced.items(),
                key=lambda pair: (pair[1], -len(pair[0])),
            )[0]

    for keyword, target in _TEXT_TYPE_HINTS:
        if keyword in text:
            resolved = known_names.get(target.casefold())
            if resolved:
                return resolved

    candidates = [
        name
        for folded, name in known_names.items()
        if len(name) >= 4 and folded in text
    ]
    if not candidates:
        return None
    # 优先匹配更长、更具体的证据类型名称。
    return max(candidates, key=len)


def _classify_status(
    item: dict[str, Any],
    available_source_types: set[str],
    available_canonical: set[str],
    unread_by_role: Mapping[str, set[str]],
    source_to_canonicals: Mapping[str, set[str]],
) -> str:
    resolved = item.get("resolved_evidence_type")
    if not resolved:
        return "missing_capability"

    canonical_candidates = {resolved} | set(
        source_to_canonicals.get(resolved, set())
    )
    source_roles = item.get("source_roles") or []
    if any(
        canonical_candidates & unread_by_role.get(role_id, set())
        for role_id in source_roles
    ):
        return "unread_existing"

    if resolved in available_source_types or (
        canonical_candidates & available_canonical
    ):
        return "insufficient_fields"
    # A source type may be available while its canonical aliases are not
    # resolved through provider/method (e.g. AKShare financials_raw).
    source_canonicals = set()
    for source in available_source_types:
        source_canonicals.update(source_to_canonicals.get(source, set()))
    if canonical_candidates & source_canonicals:
        return "insufficient_fields"
    return "missing_capability"


def _dedupe_key(item: dict[str, Any]) -> tuple[Any, ...]:
    return (
        str(item.get("resolved_evidence_type") or "").casefold(),
        _text_key(item.get("suggestion", "")),
        tuple(sorted(field.casefold() for field in item.get("fields", []))),
    )


def _text_key(value: Any) -> str:
    text = " ".join(str(value or "").casefold().split())
    return text.rstrip(".;。！？!?")


def _normalize_priority(value: Any) -> str:
    text = str(value or "medium").strip().casefold()
    return text if text in _PRIORITY_RANK else "medium"


def _first_text(item: Mapping[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _count_by(items: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[str(item.get(key) or "unknown")] += 1
    return dict(counts)


def write_data_feedback(run_dir: str | Path, feedback: dict[str, Any]) -> Path:
    path = Path(run_dir) / "outputs" / "data_feedback.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(feedback, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return path


def report_data_feedback(
    feedback: Mapping[str, Any] | None,
    limit: int = 5,
) -> dict[str, Any]:
    """只保留适合报告展示的真实数据缺口，过滤未读已有证据。"""
    if not isinstance(feedback, Mapping):
        return {"summary": {}, "items": []}
    items = [
        item
        for item in feedback.get("items", [])
        if isinstance(item, dict)
        and item.get("status") in _REPORTABLE_STATUSES
        and item.get("priority") in {"high", "medium"}
    ]
    items.sort(
        key=lambda item: (
            -_PRIORITY_RANK.get(item.get("priority", "medium"), 2),
            -_STATUS_RANK.get(item.get("status", "missing_capability"), 0),
            str(item.get("suggestion", "")).casefold(),
        )
    )
    return {
        "summary": feedback.get("summary", {}),
        "items": items[:limit],
    }
