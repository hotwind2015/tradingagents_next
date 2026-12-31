"""报告确定性校验与章节补丁应用。

该模块只做可由代码稳定判断的检查：章节、证据引用、禁止交易建议词、
必需披露项。语义层面的客观性与一致性由 PM review 的 LLM 审核负责。
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Iterable, Mapping, Sequence

from tradingagents.report.adjustment_log import strip_adjustment_log

# 证据引用可能写成 ``ev-0001``、``ev-0008-14``（范围）或
# ``ev-0002/03``（斜杠简写）。``\b`` 会把紧贴中文的 ``ev-0008-14仅...``
# 截断成 ``ev-0008-``，因此改用显式边界：只排除 ASCII 字母数字和下划线。
_CITATION_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_])(ev-[A-Za-z0-9]+(?:[/-][A-Za-z0-9]+)*)(?![A-Za-z0-9])"
)
# 模型可能把证据引用的 ASCII 连字符输出为 Unicode 变体（如 U+2011
# NON-BREAKING HYPHEN），导致全部 ev-XXXX 漏识别。只在引用解析时归一化，
# 不改写报告正文。
_CITATION_TEXT_TRANSLATION = str.maketrans(
    {
        "\u2010": "-",  # hyphen
        "\u2011": "-",  # non-breaking hyphen
        "\u2012": "-",  # figure dash
        "\u2013": "-",  # en dash
        "\u2014": "-",  # em dash
        "\u2015": "-",  # horizontal bar
        "\u2212": "-",  # minus sign
        "\ufe63": "-",  # small hyphen-minus
        "\uff0d": "-",  # fullwidth hyphen-minus
        "\u202f": " ",  # narrow no-break space
    }
)
# 报告正文中的 shorthand 会重复 ev- 前缀（ev-0001-ev-0003 / ev-0001/ev-0002）。
_REPEATED_EV_PREFIX_PATTERN = re.compile(r"(?i)([/-])ev-")


def _citation_tokens(text: str) -> list[str]:
    """归一化 Unicode 连字符后提取引用 token，不修改原文。"""
    normalized = (text or "").translate(_CITATION_TEXT_TRANSLATION)
    return _CITATION_PATTERN.findall(normalized)


def _strip_repeated_ev_prefixes(token: str) -> str:
    """把 ``ev-0001-ev-0003`` 归一为 ``ev-0001-0003``，斜杠列表同理。"""
    body = token[3:] if token.lower().startswith("ev-") else token
    body = _REPEATED_EV_PREFIX_PATTERN.sub(r"\1", body)
    return "ev-" + body


_CITATION_ID_PATTERN = re.compile(r"^ev-\d+$")
_CITATION_RANGE_PATTERN = re.compile(r"^(\d+)-(\d+)$")
_PLACEHOLDER_SEGMENT_PATTERN = re.compile(
    r"^(?:[Xx*?]{2,}|[Nn]{2,}|0+[Xx]+|[Xx]+0+)$"
)
_MAX_CITATION_RANGE = 200
_HEADING_PATTERN = re.compile(r"(?m)^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_CLAUSE_SPLIT_PATTERN = re.compile(r"[。！？!?;；\n]")
_SECTION_NUMBER_PATTERN = re.compile(r"(?<![\d.])(\d+(?:\.\d+)+)(?![\d.])")
_HEADING_NUMBER_PATTERN = re.compile(r"^\s*(\d+(?:\.\d+)+)")
_HEADING_SECTION_NUMBER_PATTERN = re.compile(
    r"^\s*(\d+(?:\.\d+)*)(?:[.、:：)）\-\s]|$)"
)
_REQUIRED_SECTION_NUMBER_PATTERN = re.compile(r"^\d+(?:\.\d+)*$")

_LITERAL_SCOPES = {"section", "context", "report"}
_LITERAL_OCCURRENCES = {"all", "first"}
_SECTION_PATCH_MIN_BODY_CHARS = 400
_SECTION_PATCH_MIN_RETENTION = 0.5
# Models often emit ASCII spaces or omit Markdown emphasis when quoting the
# draft. Normalize these presentation-only differences while locating `old`,
# then map matches back to the original text so replacements preserve the
# report's actual characters.
_LITERAL_SPACE_TRANSLATION = str.maketrans(
    {
        "\u00a0": " ",  # no-break space
        "\u2000": " ",
        "\u2001": " ",
        "\u2002": " ",
        "\u2003": " ",
        "\u2004": " ",
        "\u2005": " ",
        "\u2006": " ",
        "\u2007": " ",
        "\u2008": " ",
        "\u2009": " ",
        "\u200a": " ",
        "\u202f": " ",  # narrow no-break space
        "\u205f": " ",
        "\u3000": " ",
    }
)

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


def _expand_numeric_range(start_text: str, end_text: str) -> list[str]:
    start = int(start_text)
    end = int(end_text)
    if start > end:
        start, end = end, start
    width = max(len(start_text), len(end_text))
    if end - start > _MAX_CITATION_RANGE:
        return []
    return [f"ev-{value:0{width}d}" for value in range(start, end + 1)]


def _expand_citation_cluster(token: str) -> list[str]:
    """Expand one citation token or shorthand cluster into evidence IDs.

    Supported forms:

    - ``ev-0001`` — a single ID.
    - ``ev-0008-14`` / ``ev-0008-0014`` — a numeric range.
    - ``ev-0002/03`` / ``ev-0015/16/17/24/25`` — slash shorthand, where the
      first segment defines the ID width and the rest are relative numbers.
    - ``ev-0001-ev-0003`` / ``ev-0001/ev-0002/ev-0003`` — repeated ``ev-``
      prefixes (also after Unicode hyphen normalization) are stripped first.

    Tokens that cannot be expanded are returned unchanged so that
    ``validate_report`` reports them instead of silently dropping citations.
    """
    token = _strip_repeated_ev_prefixes(token)
    body = token[3:]
    head, _, tail = body.partition("/")
    rest = tail.split("/") if tail else []

    range_match = _CITATION_RANGE_PATTERN.fullmatch(head)
    if range_match and not rest:
        expanded = _expand_numeric_range(*range_match.groups())
        return expanded or [token]

    if not head.isdigit():
        return [token]
    width = len(head)
    ids = [f"ev-{int(head):0{width}d}"]
    for part in rest:
        if not part.isdigit():
            return [token]
        ids.append(f"ev-{int(part):0{width}d}")
    return ids


def _is_citation_placeholder(token: str) -> bool:
    """Return True for template placeholders such as ``ev-XXXX``.

    Reports sometimes explain the citation convention with a literal
    placeholder (``证据引用采用 ev-XXXX 逐条标注``). That is not a citation and
    must not be reported as a malformed evidence ID.
    """
    body = token[3:] if token.startswith("ev-") else token
    return any(
        _PLACEHOLDER_SEGMENT_PATTERN.fullmatch(segment)
        for segment in re.split(r"[/-]", body)
        if segment
    )


def find_malformed_citation_tokens(text: str) -> list[str]:
    """Return citation tokens that are neither ``ev-<digits>`` nor expandable."""
    malformed: list[str] = []
    for token in _citation_tokens(text):
        if _is_citation_placeholder(token):
            continue
        expanded = _expand_citation_cluster(token)
        if len(expanded) == 1 and expanded[0] == token and not _CITATION_ID_PATTERN.match(token):
            if token not in malformed:
                malformed.append(token)
    return malformed


def find_placeholder_citation_tokens(text: str) -> list[str]:
    """Return template placeholders such as ``ev-XXXX`` used in writing notes.

    These are not evidence IDs, but they are also not hard citation errors.
    Callers surface them as manual-review notes so a human can confirm the
    report is only explaining its citation convention.
    """
    return [
        token
        for token in _citation_tokens(text)
        if _is_citation_placeholder(token)
    ]


def citation_review_notes(text: str) -> list[str]:
    """Return non-blocking manual-review notes for citation placeholders."""
    placeholders = sorted(
        set(find_placeholder_citation_tokens(strip_adjustment_log(text)))
    )
    if not placeholders:
        return []
    return [
        "manual review: template citation placeholder(s) "
        + ", ".join(placeholders)
        + " appear in the report; confirm they are writing notes rather than "
        "missing evidence IDs"
    ]


def extract_citation_ids(text: str) -> list[str]:
    """Return evidence IDs cited in ``text``, in first-seen order."""
    seen: dict[str, None] = {}
    for token in _citation_tokens(text):
        if _is_citation_placeholder(token):
            continue
        for evidence_id in _expand_citation_cluster(token):
            seen.setdefault(evidence_id, None)
    return list(seen)


def report_fixes_from_rule_issues(
    rule_validation: Mapping[str, Any] | None,
    report_text: str | None = None,
) -> list[dict[str, Any]]:
    """Turn report-stage rule ``details`` into literal-replacement fixes.

    The resulting records use the same schema as PM ``literal_replacements`` so
    the CLI and a later UI can review or apply them without a second format.
    When ``report_text`` is supplied, ``expected_occurrences`` is recomputed
    against the actual text; a suggestion whose old value no longer exists is
    skipped instead of asking the applier to fail.
    """
    fixes: list[dict[str, Any]] = []
    for index, issue in enumerate(
        (rule_validation or {}).get("issues") or [], start=1
    ):
        details = issue.get("details") or {}
        old = str(details.get("old") or "")
        new = str(details.get("new") or "")
        if not old or not new or old == new:
            continue
        context_before = str(details.get("context_before") or "")
        context_after = str(details.get("context_after") or "")
        if context_before or context_after:
            scope: dict[str, Any] = {
                "mode": "context",
                "context_before": context_before,
                "context_after": context_after,
                "occurrence": "all",
            }
        else:
            scope = {"mode": "report", "occurrence": "all"}
        expected = details.get("occurrences")
        expected = int(expected) if expected else None
        if report_text is not None:
            matches = _find_scope_matches(report_text, old, scope)
            if expected is None or len(matches) != expected:
                # The stored context only covered part of the occurrences;
                # fall back to a report-wide fix so every bad value is covered.
                scope = {"mode": "report", "occurrence": "all"}
                matches = _find_scope_matches(report_text, old, scope)
            if not matches:
                continue
            expected = len(matches)
        fixes.append(
            {
                "id": f"fix-report-{index:03d}",
                "source_rule": issue.get("rule_id"),
                "scope": scope,
                "old": old,
                "new": new,
                "expected_occurrences": expected,
                "evidence_ids": list(details.get("evidence_ids") or []),
                "reason": issue.get("message"),
                "fixes_issues": [],
            }
        )
    return fixes


def _heading_section_number_matches(required: str, heading: str) -> bool:
    match = _HEADING_SECTION_NUMBER_PATTERN.match(heading or "")
    return bool(match and match.group(1) == required)


def validate_report(
    report: str,
    required_sections: Iterable[str],
    evidence_ids: Iterable[str],
    forbidden_terms: Mapping[str, Sequence[str]] | Sequence[str] | None = None,
    disclosure_groups: Sequence[Sequence[str]] | None = None,
) -> list[str]:
    """Return deterministic validation errors for a report draft or final report."""
    errors: list[str] = []
    text = strip_adjustment_log(report or "")
    if not text.strip():
        return ["report is empty"]

    heading_texts = [
        heading.strip() for _, heading in _HEADING_PATTERN.findall(text)
    ]
    headings = [heading.casefold() for heading in heading_texts]
    for title in required_sections:
        required = str(title).strip()
        if _REQUIRED_SECTION_NUMBER_PATTERN.fullmatch(required):
            if not any(
                _heading_section_number_matches(required, heading)
                for heading in heading_texts
            ):
                errors.append(f"missing required section: {title}")
            continue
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
    malformed = find_malformed_citation_tokens(text)
    if malformed:
        errors.append(
            "unrecognized citation format: " + ", ".join(sorted(malformed))
        )
    invalid_citations = sorted(citations - valid_ids - set(malformed))
    if invalid_citations:
        errors.append("unknown evidence citations: " + ", ".join(invalid_citations))
    if valid_ids and not (citations - set(malformed)):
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


def _sha256(text: str) -> str:
    """Return the hex digest used in the review audit record."""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def extract_section_numbers(text: str) -> set[str]:
    """Return dotted section numbers such as ``4.1`` or ``4.1.2``."""
    return set(_SECTION_NUMBER_PATTERN.findall(text or ""))


def section_matches(section: str, heading: str) -> bool:
    """Match a review section to a heading by leading number, then title."""
    target_numbers = extract_section_numbers(section)
    heading_number = _HEADING_NUMBER_PATTERN.match(heading or "")
    if target_numbers and heading_number is not None:
        return heading_number.group(1) in target_numbers
    target = section.strip().lstrip("#").strip().casefold()
    head = (heading or "").strip().casefold()
    if not target or not head:
        return False
    return target in head or head in target


def sections_overlap(first: str, second: str) -> bool:
    """Return True when two free-form location strings point at one section."""
    first_numbers = extract_section_numbers(first)
    second_numbers = extract_section_numbers(second)
    if first_numbers and second_numbers:
        return bool(first_numbers & second_numbers)
    left = first.strip().lstrip("#").strip().casefold()
    right = second.strip().lstrip("#").strip().casefold()
    if not left or not right:
        return False
    return left in right or right in left


def _section_bounds(
    report: str,
    section: str,
) -> tuple[int, int, re.Match[str]] | None:
    """Return ``(start, end, heading_match)`` for the best matching section."""
    headings = list(_HEADING_PATTERN.finditer(report))
    target_index = None
    for index, match in enumerate(headings):
        if section_matches(section, match.group(2)):
            target_index = index
            break
    if target_index is None:
        return None

    match = headings[target_index]
    level = len(match.group(1))
    end = len(report)
    for next_match in headings[target_index + 1 :]:
        if len(next_match.group(1)) <= level:
            end = next_match.start()
            break
    return match.start(), end, match


def _section_subheadings(text: str) -> set[str]:
    """Return normalized heading titles inside a section body."""
    return {
        heading.strip().casefold()
        for _, heading in _HEADING_PATTERN.findall(text or "")
        if heading.strip()
    }


def _section_patch_destructive_reason(old_body: str, new_body: str) -> str:
    """Explain why a section replacement would drop too much content.

    A PM section patch replaces the whole body under a heading. Models sometimes
    return only the subsection they meant to edit, which silently deletes the
    rest of the section. Reject such patches so finalize cannot publish a
    truncated report; the review must resend the full section or use a literal
    replacement for a small edit.
    """
    old_text = (old_body or "").strip()
    new_text = (new_body or "").strip()
    old_length = len(old_text)
    new_length = len(new_text)
    if old_length >= _SECTION_PATCH_MIN_BODY_CHARS and (
        new_length < old_length * _SECTION_PATCH_MIN_RETENTION
    ):
        return (
            f"replacement keeps {new_length} of {old_length} characters "
            f"(< {int(_SECTION_PATCH_MIN_RETENTION * 100)}%)"
        )
    lost = sorted(_section_subheadings(old_text) - _section_subheadings(new_text))
    if len(lost) >= 2:
        return "replacement drops subsections: " + ", ".join(lost[:5])
    return ""


def apply_section_patches_detailed(
    report: str,
    patches: Sequence[Mapping[str, object]],
    *,
    strict: bool = True,
) -> tuple[str, list[dict[str, object]]]:
    """Apply section patches and return per-patch audit details.

    In strict mode a destructive patch raises ``ValueError`` so a caller cannot
    publish a truncated section. With ``strict=False`` the patch is recorded as
    ``rejected`` and the section is left unchanged, which lets finalize keep the
    audit trail and fail with a normal validation error instead of aborting
    before attempt history is written.
    """
    updated = report or ""
    results: list[dict[str, object]] = []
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

        before_digest = _sha256(updated)
        bounds = _section_bounds(updated, section)
        if bounds is None:
            updated = (
                updated.rstrip()
                + f"\n\n## {section.strip()}\n\n{replacement.strip()}\n"
            )
            results.append(
                {
                    "section": section,
                    "status": "appended",
                    "old_excerpt": "",
                    "new_excerpt": replacement.strip()[:200],
                    "before_sha256": before_digest,
                    "after_sha256": _sha256(updated),
                }
            )
            continue

        _, end, match = bounds
        old_body = updated[match.end() : end].strip()
        destructive = _section_patch_destructive_reason(old_body, replacement)
        if destructive:
            message = (
                f"section patch for {section!r} is too destructive: {destructive}. "
                "Return the complete corrected section body, or use a literal "
                "replacement for a small edit."
            )
            if strict:
                raise ValueError(message)
            results.append(
                {
                    "section": section,
                    "status": "rejected",
                    "error": message,
                    "old_excerpt": old_body[:200],
                    "new_excerpt": replacement.strip()[:200],
                    "before_sha256": before_digest,
                    "after_sha256": before_digest,
                }
            )
            continue
        updated = (
            updated[: match.end()]
            + "\n\n"
            + replacement.strip()
            + "\n\n"
            + updated[end:].lstrip("\n")
        )
        results.append(
            {
                "section": section,
                "status": "applied",
                "old_excerpt": old_body[:200],
                "new_excerpt": replacement.strip()[:200],
                "before_sha256": before_digest,
                "after_sha256": _sha256(updated),
            }
        )

    return updated, results


def apply_section_patches(
    report: str,
    patches: Sequence[Mapping[str, object]],
) -> str:
    """Apply section replacement patches produced by the PM review.

    Each patch must contain ``section`` and ``replacement_markdown``. The
    replacement replaces the body under the matching heading; if the heading
    does not exist, the section is appended.
    """
    updated, _ = apply_section_patches_detailed(report, patches)
    return updated


def normalize_literal_replacements(
    replacements: Sequence[Mapping[str, object]] | None,
) -> list[dict[str, object]]:
    """Validate and normalize PM ``literal_replacements`` entries."""
    if replacements is None:
        return []
    if not isinstance(replacements, (list, tuple)):
        raise ValueError("literal_replacements must be a list")

    normalized: list[dict[str, object]] = []
    for index, item in enumerate(replacements, start=1):
        if not isinstance(item, Mapping):
            raise ValueError("literal_replacements entries must be objects")
        old = item.get("old")
        new = item.get("new")
        if not isinstance(old, str) or not old.strip():
            raise ValueError(
                f"literal replacement #{index} is missing non-empty old text"
            )
        if not isinstance(new, str) or not new.strip():
            raise ValueError(
                f"literal replacement #{index} is missing non-empty new text"
            )
        if old == new:
            raise ValueError(
                f"literal replacement #{index} has identical old and new text"
            )
        if old in new:
            raise ValueError(
                f"literal replacement #{index} new text contains the old text; "
                "replace the old line instead of duplicating it"
            )

        scope_raw = item.get("scope")
        if isinstance(scope_raw, str):
            scope: dict[str, object] = {"mode": scope_raw}
        elif isinstance(scope_raw, Mapping):
            scope = dict(scope_raw)
        elif scope_raw is None:
            scope = {}
        else:
            raise ValueError(
                f"literal replacement #{index} scope must be an object or string"
            )

        mode = str(scope.get("mode") or "report").strip().casefold()
        if mode not in _LITERAL_SCOPES:
            raise ValueError(
                f"literal replacement #{index} scope.mode must be one of "
                "section, context, report"
            )
        occurrence = str(scope.get("occurrence") or "all").strip().casefold()
        if occurrence not in _LITERAL_OCCURRENCES:
            raise ValueError(
                f"literal replacement #{index} scope.occurrence must be all or first"
            )

        section = scope.get("section", item.get("section"))
        context_before = scope.get("context_before", item.get("context_before"))
        context_after = scope.get("context_after", item.get("context_after"))
        if mode == "section":
            if not isinstance(section, str) or not section.strip():
                raise ValueError(
                    f"literal replacement #{index} section scope requires a section"
                )
            section = section.strip()
        if mode == "context":
            has_before = isinstance(context_before, str) and bool(context_before.strip())
            has_after = isinstance(context_after, str) and bool(context_after.strip())
            if not has_before and not has_after:
                raise ValueError(
                    f"literal replacement #{index} context scope requires "
                    "context_before or context_after"
                )

        expected = item.get("expected_occurrences")
        if expected is not None:
            if (
                isinstance(expected, bool)
                or not isinstance(expected, int)
                or expected < 1
            ):
                raise ValueError(
                    f"literal replacement #{index} expected_occurrences must be "
                    "a positive integer"
                )
        elif mode == "report":
            raise ValueError(
                f"literal replacement #{index} report scope requires "
                "expected_occurrences"
            )

        fixes_issues = item.get("fixes_issues") or []
        if not isinstance(fixes_issues, list) or not all(
            isinstance(value, str) for value in fixes_issues
        ):
            raise ValueError(
                f"literal replacement #{index} fixes_issues must be a string list"
            )
        evidence_ids = item.get("evidence_ids") or []
        if not isinstance(evidence_ids, list) or not all(
            isinstance(value, str) for value in evidence_ids
        ):
            raise ValueError(
                f"literal replacement #{index} evidence_ids must be a string list"
            )

        normalized.append(
            {
                "id": str(item.get("id") or f"lr-{index:04d}"),
                "scope": {
                    "mode": mode,
                    "section": section.strip() if isinstance(section, str) else "",
                    "context_before": (
                        context_before if isinstance(context_before, str) else ""
                    ),
                    "context_after": (
                        context_after if isinstance(context_after, str) else ""
                    ),
                    "occurrence": occurrence,
                },
                "old": old,
                "new": new,
                "expected_occurrences": expected,
                "fixes_issues": list(fixes_issues),
                "evidence_ids": list(evidence_ids),
                "reason": str(item.get("reason") or "").strip(),
            }
        )

    return normalized


def _replacement_scope(replacement: Mapping[str, object]) -> dict[str, object]:
    scope = replacement.get("scope")
    if isinstance(scope, Mapping):
        return dict(scope)
    return {"mode": "report", "occurrence": "all"}


class _LiteralMatch:
    """Match span mapped back to the original report text."""

    __slots__ = ("_start", "_end", "norm_start", "norm_end")

    def __init__(
        self,
        start: int,
        end: int,
        norm_start: int,
        norm_end: int,
    ) -> None:
        self._start = start
        self._end = end
        self.norm_start = norm_start
        self.norm_end = norm_end

    def start(self) -> int:
        return self._start

    def end(self) -> int:
        return self._end


def _is_literal_emphasis_marker(text: str, index: int) -> bool:
    char = text[index]
    if char == "*":
        return True
    if char != "_":
        return False
    previous = text[index - 1] if index > 0 else ""
    following = text[index + 1] if index + 1 < len(text) else ""
    if previous == "_" or following == "_":
        return True
    # Preserve underscores inside identifiers such as ``foo_bar``.
    return not (previous.isalnum() and following.isalnum())


def _normalize_literal_match_text(
    text: str,
) -> tuple[str, list[int], set[int]]:
    """Normalize presentation-only differences for literal matching.

    Returns the normalized text, a mapping from normalized character index to
    original character index, and the original indices dropped as Markdown
    emphasis markers. Spaces are translated one-to-one, so their indices stay
    aligned.
    """
    translated = text.translate(_LITERAL_SPACE_TRANSLATION)
    chars: list[str] = []
    positions: list[int] = []
    dropped: set[int] = set()
    for index, char in enumerate(translated):
        if char in {"*", "_"} and _is_literal_emphasis_marker(text, index):
            dropped.add(index)
            continue
        chars.append(char)
        positions.append(index)
    return "".join(chars), positions, dropped


def _find_literal_matches(text: str, old: str) -> list[_LiteralMatch]:
    """Find ``old`` in ``text`` ignoring Unicode spaces and Markdown emphasis."""
    if not text or not old:
        return []
    normalized_text, positions, dropped = _normalize_literal_match_text(text)
    normalized_old, _, _ = _normalize_literal_match_text(old)
    if not normalized_old:
        return []
    matches: list[_LiteralMatch] = []
    for match in re.finditer(re.escape(normalized_old), normalized_text):
        norm_start, norm_end = match.start(), match.end()
        if norm_end <= norm_start:
            continue
        start = positions[norm_start]
        end = positions[norm_end - 1] + 1
        # Include emphasis markers immediately wrapping the matched span so a
        # replacement does not leave unbalanced ``**`` markers behind.
        while start > 0 and (start - 1) in dropped:
            start -= 1
        while end < len(text) and end in dropped:
            end += 1
        matches.append(_LiteralMatch(start, end, norm_start, norm_end))
    return matches


def literal_text_contains(text: str, old: str) -> bool:
    """Return whether ``old`` occurs in ``text`` under literal-match rules."""
    return bool(_find_literal_matches(text or "", old or ""))


def _find_scope_matches(
    text: str,
    old: str,
    scope: Mapping[str, object],
) -> list[_LiteralMatch]:
    matches = _find_literal_matches(text, old)
    if str(scope.get("mode") or "report") != "context":
        return matches
    normalized_text, _, _ = _normalize_literal_match_text(text)
    before = _normalize_literal_match_text(
        str(scope.get("context_before") or "")
    )[0]
    after = _normalize_literal_match_text(
        str(scope.get("context_after") or "")
    )[0]
    filtered: list[_LiteralMatch] = []
    for match in matches:
        if before and not normalized_text[
            max(0, match.norm_start - len(before)) : match.norm_start
        ].endswith(before):
            continue
        if after and not normalized_text[
            match.norm_end : match.norm_end + len(after)
        ].startswith(after):
            continue
        filtered.append(match)
    return filtered


def _count_scope_matches(
    report: str,
    old: str,
    scope: Mapping[str, object],
) -> int:
    mode = str(scope.get("mode") or "report")
    if mode == "section":
        bounds = _section_bounds(report, str(scope.get("section") or ""))
        if bounds is None:
            return 0
        text = report[bounds[0] : bounds[1]]
    else:
        text = report
    return len(_find_scope_matches(text, old, scope))


def apply_literal_replacements(
    report: str,
    replacements: Sequence[Mapping[str, object]],
) -> tuple[str, list[dict[str, object]]]:
    """Apply scoped literal replacements and return per-entry audit details."""
    updated = report or ""
    results: list[dict[str, object]] = []
    for index, replacement in enumerate(replacements, start=1):
        updated, result = _apply_literal_replacement(updated, replacement, index)
        results.append(result)
    # ``occurrence="all"`` leftovers must be judged on the final report after
    # every replacement has been applied: a PM review may cover the same old
    # text with one section-scoped replacement per containing section, and an
    # earlier step must not be failed for copies a later step removes.
    for result in results:
        if result.get("status") == "applied" and result.get("occurrence") == "all":
            old = str(result.get("old") or "")
            result["remaining_outside_scope"] = len(
                _find_literal_matches(updated, old)
            )
    return updated, results


def _apply_literal_replacement(
    report: str,
    replacement: Mapping[str, object],
    index: int,
) -> tuple[str, dict[str, object]]:
    replacement_id = str(replacement.get("id") or f"lr-{index:04d}")
    old = str(replacement.get("old") or "")
    new = str(replacement.get("new") or "")
    scope = _replacement_scope(replacement)
    mode = str(scope.get("mode") or "report")
    occurrence = str(scope.get("occurrence") or "all")
    expected = replacement.get("expected_occurrences")

    result: dict[str, object] = {
        "id": replacement_id,
        "scope": mode,
        "section": scope.get("section"),
        "occurrence": occurrence,
        "old": old,
        "new": new,
        "expected_occurrences": expected,
        "matched_occurrences": 0,
        "replaced_occurrences": 0,
        "status": "failed",
        "fixes_issues": list(replacement.get("fixes_issues") or []),
        "evidence_ids": list(replacement.get("evidence_ids") or []),
        "reason": str(replacement.get("reason") or ""),
    }

    if mode == "section":
        bounds = _section_bounds(report, str(scope.get("section") or ""))
        if bounds is None:
            result["error"] = f"section not found: {scope.get('section')}"
            return report, result
        start, end = bounds[0], bounds[1]
    else:
        start, end = 0, len(report)

    scope_text = report[start:end]
    matches = _find_scope_matches(scope_text, old, scope)
    result["matched_occurrences"] = len(matches)
    if not matches:
        result["error"] = "old text not found in the target scope"
        return report, result
    if expected is not None and len(matches) != expected:
        result["error"] = (
            f"expected {expected} occurrence(s) but found {len(matches)}"
        )
        return report, result

    selected = matches[:1] if occurrence == "first" else matches
    updated_scope = scope_text
    for match in reversed(selected):
        updated_scope = (
            updated_scope[: match.start()] + new + updated_scope[match.end() :]
        )
    updated = report[:start] + updated_scope + report[end:]
    result["replaced_occurrences"] = len(selected)

    remaining = _count_scope_matches(updated, old, scope)
    expected_remaining = len(matches) - 1 if occurrence == "first" else 0
    if remaining != expected_remaining:
        result["error"] = (
            f"{remaining} occurrence(s) of old text remain in the target scope"
        )
        return updated, result

    result["status"] = "applied"
    if occurrence == "all":
        result["remaining_outside_scope"] = max(
            0,
            len(_find_literal_matches(updated, old)) - remaining,
        )
    return updated, result
