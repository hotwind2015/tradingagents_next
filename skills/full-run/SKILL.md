---
name: Full Run
description: Drive one ticker from market/config/language confirmation through run, validation triage, audited corrections and final report delivery by reusing existing CLI commands and audit scripts.
---

# Full Run

Use this skill when the user wants one ticker analysed end to end in an
agent environment: "run AAPL", "帮我分析 600519", "跑完整流程", or
"full run with corrections". The skill is a thin orchestration layer over
existing commands; it does not contain analysis, validation or report logic.

## Inputs to confirm before running

1. **Ticker and market** — infer from the user input, ask if ambiguous:
   - 6 digits (or `.SH`/`.SZ`/`.BJ`) → A-share, `config/default_cn.yaml`,
     `zh-CN`.
   - letters (or ticker with a dot/class suffix like `BRK.B`) → US,
     `config/default.yaml`, `en-US`.
   - 4–5 digits or `.HK` → HK/Yahoo; v1.0 marks HK `unsupported` — stop and
     explain instead of running.
2. **Config and language** — default to the same-language combination above.
   Cross-language reports (A-share ticker in English, or US ticker in Chinese)
   are allowed only after the user explicitly confirms; the pipeline warns
   about them.
3. **Extra `--set` overrides** — only pass `--set` values the user confirmed
   (for example `models.deep.request_timeout=600`); never override the model
   with an unconfirmed provider/model.
4. **Local guard** — never set `TRADINGAGENTS_VALIDATION_BLOCKING=0`, never
   edit `.env`, and never use `--allow-unverified` in this flow.

## Script

All commands run from the project root:

```bash
.venv/Scripts/python.exe skills/full-run/scripts/full_pipeline.py <command> ...
```

### 1. Plan / preflight (read-only)

```bash
.venv/Scripts/python.exe skills/full-run/scripts/full_pipeline.py prepare \
  --ticker <TICKER> --json
```

Shows the suggested `market`, `config`, `lang`, the exact `run` command, any
cross-language warnings, the validation-blocking preflight, and whether the
ticker is supported. Ask the user to confirm anything marked unknown/unsupported
or warned before proceeding.

### 2. Run with confirmation gates (default)

```bash
.venv/Scripts/python.exe skills/full-run/scripts/full_pipeline.py run \
  --ticker <TICKER>
```

The script executes `tradingagents run`, then loops:

- `status` via `tradingagents.run.flow_status.inspect_run`
- resume gate via `skills/run-audit/scripts/assess_resume.py`
- for `adjust_then_resume`: `tradingagents validation --suggest-corrections`
  and stops with `confirmation_required`, writing `suggestions_*.json`
- for `inspect_finalize_error`: `skills/report-finalize-triage/scripts/
  audit_report_finalize.py` and stops with `confirmation_required`, writing
  `report_fix_audit_*.json` and `fix_report_*.json`
- for `resume` / `fix_report_then_resume` / `resume_fetch_evidence`: resumes
  only when `assess_resume.py` returns `resume_allowed=true`, at most one
  fetch-evidence resume
- hard stops: `stop_data_unavailable`, `stop_empty_evidence`,
  `ask_user_reanalysis` (impact=analysis), `stop_validation_override`

Default mode never applies corrections; it writes a JSON + Markdown summary
under the run directory (`full_run_summary_<timestamp>.json/.md`) and tells
the user which candidate file to review.

### 3. Run with unambiguous auto-apply (after user approval)

```bash
.venv/Scripts/python.exe skills/full-run/scripts/full_pipeline.py run \
  --ticker <TICKER> --auto-apply
```

In addition to the steps above, the script writes an
`full_run_adjust_<timestamp>.json` containing only unambiguous items:

- each item has a role, a reason, and either a `fields` map with a `ref_id`
  or a single `field` + `new_value` (text fields also need `old_text`),
- no item carries `allow_unverified: true` or `confirmed: false`.

It previews with `adjust --file --dry-run`, applies with
`adjust --file --author full-run-skill`, then re-evaluates. `manual_review`
items and report-finalize errors that are not text-only still stop the
pipeline and are written to the summary for the user.

## Classification rule for stopped items

When the pipeline stops with `manual_review_required` or
`no_automatic_adjustments`, classify each item per `AGENTS.md` §6.0.1 before
changing anything:

- **model error** (value/unit/quote/metric disagree with evidence) → correct
  with `adjust --file` (prefer atomic `fields`), preview and get user
  confirmation, then resume.
- **validator false reject** that a manual fix can work around → manual fix;
  otherwise register a bug (`docs/test-reports/v1.0/round-XX/bugs/`) with
  `classification` + `manual_adjustment_feasible` and wait for a program fix.
- **heuristic candidates** (`requires_confirmation: true`, e.g.
  `narrative_amount_scale`) → never auto-applied; present them to the user.
- **V-005 exemption** (`confirmed: true` + `allow_unverified: true`) → only for
  evidence the user explicitly confirms is unreadable/missing; never for
  values that contradict evidence or formula/dimension/period errors.

After a manual fix, resume with the original `--config`/`--lang`/`--set`
values (no `--ticker`), or re-run the pipeline with `--auto-apply` if the
remaining items are automatic.

## Output contract

- Terminal and artifacts use Markdown + JSON (`full_run_summary_*.json/.md`).
- Summary fields: `status`, `reason`, `ticker`, `market`, `config`, `lang`,
  `run_id`, `run_dir`, `report_path`, `cycles`, `adjustments_applied`,
  `manual_review`, `artifacts`, `stats` (data_refs verified/partial/rejected/
  exempted and warning count), `next_steps`.
- Never report success unless `status=completed` and the final report path
  exists. Never claim a run succeeded when the resume gate stopped it.

## Other flows

- `--dry-run` prints the resolved plan without executing `run`.
- `--max-cycles N` bounds the run/adjust/resume loop (default 3).
- If the user asks only for analysis without automatic corrections, use the
  default (no `--auto-apply`).

## Boundaries

- No direct provider or LLM calls; no duplicate validation or report logic.
- No `git commit/push/tag`, no edits to `.env` or historical run artifacts.
- No `TRADINGAGENTS_VALIDATION_BLOCKING=0`, no validation-only bypass.
- When the ticker has missing critical evidence (`stop_data_unavailable` /
  `stop_empty_evidence`), report missing types and stop; do not loop resume.
