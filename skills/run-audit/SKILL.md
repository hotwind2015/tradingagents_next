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

3. Report:
   - `phase` and `status`
   - missing analyst roles or blocked downstream roles
   - reporter / PM review / final report readiness
   - attempt count and latest error
   - `next_action`

4. Only read `outputs/`, `report/`, `raw/`, and `run.log` when the status is
   insufficient. Do not edit the run.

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
