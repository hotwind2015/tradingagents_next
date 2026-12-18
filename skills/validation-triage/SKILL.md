---
name: Validation Triage
description: Summarize data-ref and rule validation failures for a run, generate correction suggestions, and preview adjustments before applying them.
---

# Validation Triage

Use this skill when a run has rejected data refs, rule failures, or the user asks
what to fix before resuming.

## Workflow

1. Summarize validation:

   ```bash
   tradingagents validation --run-id <run_id>
   ```

2. Generate correction suggestions:

   ```bash
   tradingagents validation --run-id <run_id> --suggest-corrections runs/<run_id>/suggestions.json
   ```

3. Read `suggestions.json` and separate:
   - `adjustments`: safe, verifiable corrections
   - `manual_review`: items that need a human decision (unit, basis, period, formula, ambiguous 10x); each item defaults to `allow_unverified: false`

4. Preview, do not apply immediately:

   ```bash
   tradingagents adjust --run-id <run_id> --file runs/<run_id>/suggestions.json --dry-run
   ```

5. Ask the user before applying. Apply only confirmed corrections:

   ```bash
   tradingagents adjust --run-id <run_id> --file runs/<run_id>/suggestions.json
   ```

6. Before any resume, run the resume gate:

   ```bash
   .venv/Scripts/python.exe skills/run-audit/scripts/assess_resume.py \
     runs/<run_id> --format json
   ```

   Resume only when `resume_allowed=true` and the user agrees:

   ```bash
   tradingagents run --resume <run_id> --config <original config>
   ```

   If `recommended_action` is `stop_data_unavailable`, `stop_empty_evidence`, or
   `stop_validation_override`, do not resume. Report the blocking reason and
   recommend switching the provider chain, restoring blocking mode, or marking
   the ticker unsupported.

## Rules

- Never set `TRADINGAGENTS_VALIDATION_BLOCKING=0`, edit `.env`, or pass a
  validation-only override to bypass a gate.
- Never invent a corrected value.
- Never convert `manual_review` to `confirmed: true` without the user's explicit decision.
- Only auto-apply a correction when the evidence value is unambiguous. After
  two failed adjustment attempts on the same ref, or when `adjust` would need
  `--allow-unverified`, stop and hand that ref to the user (value, unit,
  evidence quote, attempted corrections, remaining validation error).
- Never use `--allow-unverified` to save a value that contradicts the evidence;
  it is a per-item human exemption only for evidence that is unreadable/missing
  or parser-limited but confirmed by the user.
- When the user explicitly confirms such a ref, set `confirmed: true` and
  `allow_unverified: true` on that one `manual_review` item only, keep the
  original value/evidence_ids, fill `reason`, preview with `--dry-run`, then
  apply. Never set `allow_unverified` without `confirmed: true`. CLI
  `--allow-unverified` is treated as explicit confirmation for that one ref.
- `unknown_evidence` cannot be exempted; fix `evidence_ids` instead. Exemption
  only applies to `data_refs`; it does not bypass other validation rules, PM
  review, or finalize checks.
- After applying an exemption, confirm `data_ref_validation.status=partial`,
  the item appears in `exempted`, and no other rejected refs remain before
  resuming.
- When the correct unit or scale is unclear, keep the evidence value and unit
  (for example `-48888.61 万元`) instead of converting to 亿元.
- Do not treat `unread_existing` feedback as missing data.
- Keep the original evidence IDs in the correction.
- If required evidence is unavailable, stop instead of resuming; resume cannot
  create data that the provider does not return.
- Run the resume gate before applying adjustments. If it returns
  `stop_data_unavailable`, `stop_empty_evidence`, or `stop_validation_override`,
  do not adjust or resume; report the blocking reason.
- At most one resume per correction batch. If the same failure recurs, stop and
  report instead of looping.
