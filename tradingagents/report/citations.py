"""报告证据引用收集与校验。"""

from __future__ import annotations

from typing import Iterable

from tradingagents.report.validation import extract_citation_ids


def _expand_evidence_ids(ids: Iterable[str]) -> list[str]:
    """Expand range tokens such as ``ev-0014-0024`` into individual IDs."""
    expanded: list[str] = []
    for item in ids:
        token = str(item)
        expanded.extend(extract_citation_ids(token) or [token])
    return expanded


def collect_citation_records(
    pm_output,
    reporter_outputs: Iterable,
    valid_evidence_ids: set[str],
    logger,
    i18n,
    final_report: str | None = None,
) -> list[tuple[str, str]]:
    """Collect validated ``(evidence_id, section)`` citations.

    PM review citations are recorded under ``conclusion``. Each reporter's
    draft-report citations are recorded under that reporter's role ID.
    When ``final_report`` is supplied, reporter citations are extracted from
    the final report text (after PM section patches / literal replacements)
    instead of the draft-stage cached ``report_validation`` so manifest
    citations stay consistent with the delivered report. Unknown evidence IDs
    are removed and reported as warnings.
    """
    citations: list[tuple[str, str]] = []
    if pm_output and pm_output.cited_evidence:
        pm_ids = _expand_evidence_ids(pm_output.cited_evidence)
        valid_citations = [
            evidence_id
            for evidence_id in pm_ids
            if evidence_id in valid_evidence_ids
        ]
        if len(valid_citations) < len(pm_ids):
            fake_ids = set(pm_ids) - set(valid_citations)
            logger.warning(
                i18n.t("run.hallucinated_citations", fake_ids=str(fake_ids))
            )
            pm_output.cited_evidence = valid_citations
        citations.extend(
            (evidence_id, "conclusion") for evidence_id in valid_citations
        )

    for reporter_output in reporter_outputs:
        if final_report is not None:
            cited_ids = extract_citation_ids(final_report)
        else:
            report_metadata = reporter_output.fields.get("report_metadata") or {}
            if not isinstance(report_metadata, dict):
                raise TypeError("Reporter report_metadata must be a mapping")
            validation = report_metadata.get("report_validation")
            if validation is None:
                continue
            if not isinstance(validation, dict):
                raise TypeError("Reporter report_validation must be a mapping")
            cited_ids = validation.get("cited_evidence_ids", [])
            if not isinstance(cited_ids, list) or not all(
                isinstance(evidence_id, str) for evidence_id in cited_ids
            ):
                raise TypeError(
                    "Reporter cited_evidence_ids must be a list of strings"
                )
            cited_ids = _expand_evidence_ids(cited_ids)

        valid_citations = [
            evidence_id
            for evidence_id in cited_ids
            if evidence_id in valid_evidence_ids
        ]
        if len(valid_citations) < len(cited_ids):
            fake_ids = set(cited_ids) - set(valid_citations)
            logger.warning(
                i18n.t("run.hallucinated_citations", fake_ids=str(fake_ids))
            )
        citations.extend(
            (evidence_id, reporter_output.role_id)
            for evidence_id in valid_citations
        )
    return citations
