---
name: Run Audit
description: Inspect a tradingagents run's phase, artifacts, validation state, failure point, and suggested next action without modifying the run.
---

# Run Audit

Use this skill when the user asks "where is this run stuck", "why did it fail",
"can I resume", or wants a read-only summary of a run.

## Workflow

1. Get the structured flow status:

   ```bash
   tradingagents status --run-id <run_id> --format json
   ```

2. If validation is relevant, summarize it:

   ```bash
   tradingagents validation --run-id <run_id>
   ```

3. Assess whether resume is safe:

   ```bash
   .venv/Scripts/python.exe skills/run-audit/scripts/assess_resume.py \
     runs/<run_id> --format json
   ```

   Read `resume_allowed`, `recommended_action`, `reasons`, and
   `evidence.missing_required`. Do not run `run --resume` when
   `resume_allowed=false`. Also check `data_ref_validation`: `partial` items
   are non-blocking (approximate/threshold wording, direction-inferred sign,
   equivalent units, recovered `source_path`, derived inputs that are partial,
   or human-confirmed exemptions) and keep their warnings; `exempted` items
   are human-confirmed, not machine-verified; only `rejected` blocks.

4. Only read `outputs/`, `report/`, `raw/`, and `run.log` when the status is
   insufficient. Do not edit the run.

## Resume gate

| `recommended_action` | Meaning |
|---|---|
| `none` | Run is already complete; no resume needed |
| `resume` | Resume is safe |
| `resume_fetch_evidence` | Missing required types will be fetched on resume; retry once, then stop |
| `adjust_then_resume` | Fix rejected data refs first, then resume |
| `fix_report_then_resume` | Fix the report layer first, then resume |
| `stop_data_unavailable` | Required evidence providers failed; rerunning will not create data |
| `stop_empty_evidence` | Required evidence returned empty; do not loop resume |
| `stop_validation_override` | `TRADINGAGENTS_VALIDATION_BLOCKING=0` is active; restore blocking mode first |
| `ask_user_reanalysis` | PM review has an `impact=analysis` issue; the user must decide |

Hard stops:

- Never set `TRADINGAGENTS_VALIDATION_BLOCKING=0`, edit `.env`, or pass a
  validation-only override to bypass a gate. Use `adjust` or ask the user.
- For `stop_data_unavailable` / `stop_empty_evidence`, report the missing
  evidence types and recommend switching the provider chain or marking the
  ticker unsupported for v1.0. Do not retry resume.
- Only critical types (`market_raw_kline`, `market_verified_snapshot`,
  `market_indicators`, `news_raw`, `fundamentals_raw`, `financials_raw`) block
  resume. Insider, social, and other secondary gaps should be disclosed in the
  report instead of blocking the run.
- HK tickers on Yahoo frequently have incomplete fundamentals/news. Treat
  missing required evidence as a data-availability problem, not an analysis bug.
- At most one resume per correction batch. If the same failure recurs, stop and
  report instead of looping.
- When recommending `adjust_then_resume`, state that the corrected value must be
  unambiguous. If the evidence supports multiple values/units, recommend a human
  decision instead of a forced correction.
- Never recommend `--allow-unverified` for a value that contradicts the
  evidence; after two failed corrections on the same ref, recommend human
  intervention. Per-item human exemptions appear as `data_ref_validation.exempted`
  (role status `partial`, `downstream_allowed=true`); report them as
  human-confirmed, not machine-verified, and never exempt `unknown_evidence`.

## Next-action mapping

| `next_action` | Meaning |
|---|---|
| `fetch_evidence` | Evidence is missing or incomplete |
| `run_analysts` | Some expected analyst outputs are missing |
| `adjust` | A role has `downstream_allowed=false` |
| `run_reporter` | Analyst stage is complete but the draft is missing |
| `run_review` | Draft exists but PM review is missing or invalid |
| `finalize` | Review exists but no final report yet |
| `inspect_finalize_error` | Finalize failed; read `validation_errors` and the attempt history |
| `complete` | Final report exists |

Do not claim a run succeeded unless `phase=completed` and the final report file exists.
