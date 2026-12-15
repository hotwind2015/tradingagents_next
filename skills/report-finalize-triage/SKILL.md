---
name: Report Finalize Triage
description: Diagnose final-report validation errors and generate a dry-run draft correction file for text-only citation, label, and literal-replacement issues.
---

# Report Finalize Triage

Use this skill when `tradingagents status` reports
`next_action=inspect_finalize_error`, when PM review/approval is blocked by
literal replacements, or when the final report fails citation/text validation.

This skill handles **text-only final report corrections**. It does not rewrite
analysis conclusions, apply section patches, or bypass `impact=analysis` gates.

## Workflow

### 1. Inspect the run

```bash
tradingagents status --run-id <run_id> --format json
tradingagents validation --run-id <run_id> --format json
```

If `next_action` is not `inspect_finalize_error` or `finalize`, stop and use
`run-audit` or `validation-triage` instead.

### 2. Audit the latest report attempt

```bash
.venv/Scripts/python.exe skills/report-finalize-triage/scripts/audit_report_finalize.py \
  runs/<run_id> \
  --output-dir runs/<run_id>
```

The script reads the latest `report/attempts/<NNN>/review.json` and the actual
`outputs/report_generator.json` draft, counts every literal replacement against
the draft, and writes:

- `report_fix_audit_<timestamp>.json`
- `fix_report_<timestamp>.json`

It does not modify the run.

### 3. Classify the audit status

- `fixable`: text-only literal replacements/citations can be corrected through
  `adjust --field draft_report`.
- `manual_review`: missing sections, unrecognized citations, forbidden wording,
  or missing disclosures. Do not auto-fix; explain the required structural or
  semantic change to the user.
- `needs_reanalysis`: PM review has an `impact=analysis` issue. Stop and tell
  the user to decide whether to re-run analysts; do not paper over it with text
  replacements.

### 4. Check the proposed corrections

For each `fix_report_*.json` adjustment, verify:

- `old_text` exists in the current `report_generator.draft_report`;
- the replacement count matches the audit (`count_in_output_draft`);
- the same `old_text` does not map to multiple different `new_value`s;
- the replacement is text-only: citation range expansion, label correction,
  wrong ID/name, or copied number.

`adjust --field draft_report` replaces **all** occurrences in the draft, so the
audit deliberately ignores PM section scopes and uses global replacements for
text that appears in multiple sections.

### 5. Preview and ask for confirmation

```bash
tradingagents adjust --run-id <run_id> \
  --file runs/<run_id>/fix_report_<timestamp>.json --dry-run
```

Show the user the old/new text, occurrence count, and affected issues. Apply
only after explicit confirmation:

```bash
tradingagents adjust --run-id <run_id> \
  --file runs/<run_id>/fix_report_<timestamp>.json
```

### 6. Re-review and finalize

```bash
tradingagents validation --run-id <run_id>
.venv/Scripts/python.exe skills/run-audit/scripts/assess_resume.py \
  runs/<run_id> --format json
```

Resume only when `resume_allowed=true` and the user agrees:

```bash
tradingagents run --resume <run_id> --config <original config>
```

If `recommended_action` is `stop_data_unavailable`, `stop_empty_evidence`, or
`stop_validation_override`, do not resume. Report the blocking reason and
recommend switching the provider chain, restoring blocking mode, or marking the
ticker unsupported.

`adjust` invalidates the PM/report review cache; resume starts a new report
review attempt and finalize pass.

## Rules

- Never auto-apply; always `--dry-run` and ask the user.
- Do not use this skill for `impact=analysis` issues or semantic rewrites.
- Do not apply section patches directly; they belong to PM review.
- Do not edit `outputs/` or `report/attempts/*/draft.md` directly; use `adjust`
  on `draft_report` so the audit is preserved.
- Do not invent evidence IDs or corrected numbers.
- Only propose a copied-number correction when the evidence value and unit are
  unambiguous. If the correct scale or unit is unclear, mark it for human
  review instead of guessing.
- After two failed correction attempts on the same text or number, or when
  `adjust` would need `--allow-unverified`, stop and hand the item to the user.
- Never use `--allow-unverified` to save a value that contradicts the evidence.
- If `old_text` is missing from the current draft, skip it and explain; do not
  force a replacement.
- Do not overwrite an existing fix/audit file; create a new timestamped file.
- Preserve evidence IDs and keep replacement scope global only for text that is
  safe to change everywhere.
- Never set `TRADINGAGENTS_VALIDATION_BLOCKING=0`, edit `.env`, or pass a
  validation-only override to bypass a gate.
- If required evidence is unavailable, stop instead of resuming; resume cannot
  create data that the provider does not return.
- Run the resume gate before applying corrections. If it returns
  `stop_data_unavailable`, `stop_empty_evidence`, or `stop_validation_override`,
  do not apply or resume; report the blocking reason.
- At most one resume per correction batch. If the same failure recurs, stop and
  report instead of looping.

## References

- `docs/manual-review.zh-CN.md`: adjust workflow and report finalize errors
- `docs/validation-guide.zh-CN.md`: citation and report validation rules
- `AGENTS.md` §11: literal replacement and PM review boundaries

## Acceptance example

`20261212_055653_ab052b` attempt `002` failed with:

```text
literal replacement fix-citation-1 left 1 occurrence(s) of 'ev-0019-0021' outside its scope
literal replacement fix-citation-3 failed: old text not found in the target scope
```

The audit should find `ev-0019-0021` twice in the actual draft and
`ev-0001-0004, ev-0006-0007` once, then propose two global `draft_report`
adjustments. A dry-run must pass before the user applies them.
