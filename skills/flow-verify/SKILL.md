---
name: Flow Verify
description: Run the offline flow regression matrix and review the formatted report after changes to run, resume, review, finalize, or report-status logic.
---

# Flow Verify

Use this skill when a change touches the run pipeline, resume/caching, PM review,
finalize, or `tradingagents status`.

## Workflow

1. Run the flow suite:

   ```bash
   tradingagents selftest --suite flow --format markdown --output runs/_selftest/flow-report.md
   ```

   If the `tradingagents` entrypoint is not on PATH, use:

   ```bash
   .venv/Scripts/python.exe -m tradingagents.cli.main selftest --suite flow --format markdown --output runs/_selftest/flow-report.md
   ```

2. Read the report. Every scenario must pass, and `summary.failed` must be `0`.

3. For a failed scenario:
   - Open the `workdir` path from the report.
   - Inspect the scenario directory and its `run/` artifacts.
   - Re-run only the affected scenario logic if you add temporary debugging.
   - Do not weaken assertions to make the suite pass.

4. For machine-readable output:

   ```bash
   tradingagents selftest --suite flow --format json --output runs/_selftest/flow-report.json
   ```

## Notes

- The suite is offline: fixtures and fake LLM only.
- It must not require provider credentials or network access.
- Do not modify validation rules or report content just to make a scenario pass.
- Add new scenarios when a new flow phase or resume path becomes supported.
- The suite covers both direct-reference validation (including approximate,
  direction-inferred sign, and source_path recovery) and strict derived
  validation (correct formula and rejected formula/input/dimension/period
  errors); a failure there means the offline flow regression is no longer
  compatible with the current `data_refs` contract.
