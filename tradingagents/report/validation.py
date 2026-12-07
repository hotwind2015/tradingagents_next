"""报告确定性校验与章节补丁应用。

该模块只做可由代码稳定判断的检查：章节、证据引用、禁止交易建议词、
必需披露项。语义层面的客观性与一致性由 PM review 的 LLM 审核负责。
"""

from __future__ import annotations

import re
from typing import Iterable, Mapping, Sequence

_CITATION_PATTERN = re.compile(r"\b(ev-[A-Za-z0-9_-]+)\b")
_CITATION_RANGE_PATTERN = re.compile(r"^ev-(\d+)-(\d+)$")
_HEADING_PATTERN = re.compile(r"(?m)^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_CLAUSE_SPLIT_PATTERN = re.compile(r"[。！？!?;；\n]")

_NEGATION_MARKERS = (
    "不",
    "无",
    "未",
    "禁止",
    "避免",
    "不得",
    "not ",
    "no ",
    "without ",
    "avoid ",
    "does not ",
    "doesn't ",
    "do not ",
    "don't ",
)


class ReportValidationError(RuntimeError):
    """Raised when a report remains invalid after review."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("Report validation failed: " + "; ".join(errors))


def _is_negated(text: str, start: int, window: int = 40) -> bool:
    """Return True when a negation marker governs the term in its clause."""
    prefix = text[max(0, start - window) : start]
    clause = _CLAUSE_SPLIT_PATTERN.split(prefix)[-1].casefold()
    return any(marker in clause for marker in _NEGATION_MARKERS)


def _flatten_forbidden_terms(
    forbidden_terms: Mapping[str, Sequence[str]] | Sequence[str] | None,
) -> list[str]:
    if not forbidden_terms:
        return []
    if isinstance(forbidden_terms, Mapping):
        terms: list[str] = []
        for values in forbidden_terms.values():
            if isinstance(values, str):
                terms.append(values)
            else:
                terms.extend(str(value) for value in values)
        return terms
    return [str(term) for term in forbidden_terms]


def find_forbidden_terms(
    report: str,
    forbidden_terms: Mapping[str, Sequence[str]] | Sequence[str] | None,
) -> list[str]:
    """Return forbidden trading-advice terms that are not negated."""
    text = report or ""
    hits: list[str] = []
    for term in _flatten_forbidden_terms(forbidden_terms):
        if not term.strip():
            continue
        if term.isascii():
            # All-uppercase tokens (BUY/SELL/HOLD) are rating labels and should
            # match case-sensitively so ordinary words like "hold" do not trip.
            flags = 0 if term.isupper() else re.I
            pattern = re.compile(
                rf"(?<![A-Za-z]){re.escape(term)}(?![A-Za-z])", flags
            )
            matches = list(pattern.finditer(text))
        else:
            matches = [
                match
                for match in re.finditer(re.escape(term), text)
            ]
        for match in matches:
            if not _is_negated(text, match.start()):
                hits.append(term)
                break
    return sorted(set(hits))


def _expand_citation_token(token: str) -> list[str]:
    """Expand a numeric range like ``ev-0014-0024`` into individual IDs."""
    match = _CITATION_RANGE_PATTERN.match(token)
    if not match:
        return [token]
    start_text, end_text = match.groups()
    start = int(start_text)
    end = int(end_text)
    if start > end:
        start, end = end, start
    width = max(len(start_text), len(end_text))
    if end - start > 100:
        return [f"ev-{start:0{width}d}", f"ev-{end:0{width}d}"]
    return [f"ev-{value:0{width}d}" for value in range(start, end + 1)]


def extract_citation_ids(text: str) -> list[str]:
    """Return evidence IDs cited in ``text``, in first-seen order."""
    seen: dict[str, None] = {}
    for token in _CITATION_PATTERN.findall(text or ""):
        for evidence_id in _expand_citation_token(token):
            seen.setdefault(evidence_id, None)
    return list(seen)


def validate_report(
    report: str,
    required_sections: Iterable[str],
    evidence_ids: Iterable[str],
    forbidden_terms: Mapping[str, Sequence[str]] | Sequence[str] | None = None,
    disclosure_groups: Sequence[Sequence[str]] | None = None,
) -> list[str]:
    """Return deterministic validation errors for a report draft or final report."""
    errors: list[str] = []
    text = report or ""
    if not text.strip():
        return ["report is empty"]

    headings = [
        heading.strip().casefold()
        for _, heading in _HEADING_PATTERN.findall(text)
    ]
    for title in required_sections:
        alternatives = [
            part.strip() for part in str(title).split("|") if part.strip()
        ]
        if not any(
            alternative.casefold() in heading
            for alternative in alternatives
            for heading in headings
        ):
            errors.append(f"missing required section: {title}")

    valid_ids = set(evidence_ids)
    citations = set(extract_citation_ids(text))
    invalid_citations = sorted(citations - valid_ids)
    if invalid_citations:
        errors.append("unknown evidence citations: " + ", ".join(invalid_citations))
    if valid_ids and not citations:
        errors.append("report has no evidence citations")

    forbidden_hits = find_forbidden_terms(text, forbidden_terms)
    if forbidden_hits:
        errors.append(
            "report contains trading-advice language: " + ", ".join(forbidden_hits)
        )

    for alternatives in disclosure_groups or ():
        if not alternatives:
            continue
        folded = text.casefold()
        if not any(alternative.casefold() in folded for alternative in alternatives):
            errors.append(
                "report is missing required disclosure: " + " / ".join(alternatives)
            )

    return errors


def apply_section_patches(
    report: str,
    patches: Sequence[Mapping[str, object]],
) -> str:
    """Apply section replacement patches produced by the PM review.

    Each patch must contain ``section`` and ``replacement_markdown``. The
    replacement replaces the body under the matching heading; if the heading
    does not exist, the section is appended.
    """
    updated = report or ""
    for patch in patches:
        if not isinstance(patch, Mapping):
            raise ValueError("section_patches entries must be objects")
        section = patch.get("section")
        replacement = patch.get("replacement_markdown")
        if not isinstance(section, str) or not section.strip():
            raise ValueError("section_patches entry is missing a section title")
        section = section.strip().lstrip("#").strip()
        if not isinstance(replacement, str):
            raise ValueError(
                f"section_patches entry for {section!r} is missing replacement_markdown"
            )

        headings = list(_HEADING_PATTERN.finditer(updated))
        section_alternatives = [
            part.strip().casefold()
            for part in section.split("|")
            if part.strip()
        ]
        target_index = None
        for index, match in enumerate(headings):
            heading_text = match.group(2).strip().casefold()
            if any(
                heading_text == alternative
                or alternative in heading_text
                for alternative in section_alternatives
            ):
                target_index = index
                break

        if target_index is None:
            updated = (
                updated.rstrip()
                + f"\n\n## {section.strip()}\n\n{replacement.strip()}\n"
            )
            continue

        match = headings[target_index]
        level = len(match.group(1))
        end = len(updated)
        for next_match in headings[target_index + 1 :]:
            if len(next_match.group(1)) <= level:
                end = next_match.start()
                break

        updated = (
            updated[: match.end()]
            + "\n\n"
            + replacement.strip()
            + "\n\n"
            + updated[end:].lstrip("\n")
        )

    return updated
