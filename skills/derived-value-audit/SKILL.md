---
name: Derived Value Audit
description: Find derived data_ref value/formula/dependency mismatches, trace narrative restatements, and generate a dry-run correction file for human confirmation.
---

# Derived Value Audit

Use this skill when a run has derived values whose `formula` / `inputs` look
correct but whose stored `value` is stale, when a downstream derived value
reuses the wrong result, or when the PM review reports an internal arithmetic
conflict.

This skill is intentionally read-only until the user confirms a correction. It
does **not** change runtime validation rules and does **not** edit role outputs
directly.

## Workflow

### 1. Inspect the run

```bash
tradingagents status --run-id <run_id> --format json
tradingagents validation --run-id <run_id>
```

Read `outputs/<role>.json` for roles that have `data_refs` with a non-empty
`formula`/`inputs`, or where validation reports `derived_unverified` (for example
`formula_invalid`, `input_missing`, `dimension_mismatch`, `period_mismatch`,
`basis_mismatch`, `value_mismatch`, `unit_mismatch`, `unknown_unit`,
`precision_unverified`, or `cycle`).

### 2. Run the deterministic audit

```bash
.venv/Scripts/python.exe skills/derived-value-audit/scripts/audit_derived.py \
  runs/<run_id> \
  --output runs/<run_id>/derived_audit_<timestamp>.json
```

The script reuses `tradingagents/evidence/derived_refs.py` — the same strict
evaluator used by runtime `data_refs` validation — so the audit and runtime
cannot drift apart. It:

- builds a per-role `ref_id -> formula/inputs/value` graph;
- evaluates plain arithmetic (`+ - * /`, unary minus, parentheses, numbers and
  input ref names; `×`/`÷` and full-width operators normalized);
- recursively recomputes nested formulas in dependency order and detects cycles;
- enforces the shared unit/dimension algebra (registered units only; unknown
  units may only appear as cancelling same-unit ratios), period/basis
  alignment, and approximate-input precision rules;
- compares the computed result with the stored value using the shared
  tolerance (relative 1% / percent absolute 0.01, so 10x errors never pass);
- reports `reason_code`, `detail`, `context`, dependents, and possible
  narrative mentions.

It does not guess formulas, invent inputs, convert unregistered units, or write
role outputs.

### 3. Interpret findings with the LLM

For each finding:

1. Confirm the formula and inputs really describe the intended metric.
2. Check units, periods, and basis. A numeric mismatch can also mean a wrong
   formula, not just a stale value.
3. Follow the dependency order:
   - fix the base derived ref first;
   - then fix dependent derived refs;
   - then fix narrative/report sentences that restate the numbers.
4. If the formula is not simple arithmetic, inputs are missing, units are
   mixed, or the PM review marks the issue `impact=analysis`, mark it
   `needs_human` and do not invent a correction.

### 4. Generate a candidate correction file

Write a new file; never overwrite `suggestions_*.json`:

```text
runs/<run_id>/fix_derived_<timestamp>.json
```

Use the existing `adjust --file` schema:

```json
{
  "adjustments": [
    {
      "role": "fundamentals_analyst",
      "ref_id": "interest_bearing_debt_2026q3",
      "field": "value",
      "new_value": "4328604198.65",
      "reason": "短借 22.07 亿 + 长借 3.27 亿 + 租赁负债 17.94 亿 = 43.28 亿元"
    },
    {
      "role": "fundamentals_analyst",
      "ref_id": "net_cash_2026q3",
      "field": "value",
      "new_value": "6294732504.11",
      "reason": "货币资金 106.23 亿元 - 有息负债 43.28 亿元 = 62.95 亿元"
    },
    {
      "role": "fundamentals_analyst",
      "field": "narrative",
      "old_text": "有息负债仅25.4亿元（短借22.1亿+长借3.3亿+租赁负债17.9亿），净现金80.8亿元",
      "new_value": "有息负债合计43.28亿元（短借22.07亿+长借3.27亿+租赁负债17.94亿），净现金62.95亿元",
      "reason": "有息负债合计应为三项之和，净现金同步修正"
    }
  ]
}
```

For a wrong formula, use `field: "formula"`, `field: "inputs"`, or
`field: "unit"` instead of `value` (for example fix an unregistered input unit
or mismatched output unit). Keep `evidence_ids` consistent with the original
refs. Formula, dimension, period, basis, and precision errors are corrected by
rewriting `formula`/`inputs`/`value`/`unit`; do not use `--allow-unverified`
(or a V-005 exemption) to bypass them.

### 5. Preview and ask for confirmation

```bash
tradingagents adjust --run-id <run_id> \
  --file runs/<run_id>/fix_derived_<timestamp>.json --dry-run
```

Show the user:

- ref_id / metric;
- stored value -> computed value;
- formula and inputs;
- dependent refs;
- narrative replacements;
- any `needs_human` items.

Apply only after explicit confirmation:

```bash
tradingagents adjust --run-id <run_id> \
  --file runs/<run_id>/fix_derived_<timestamp>.json
```

### 6. Revalidate and resume

```bash
tradingagents validation --run-id <run_id>
.venv/Scripts/python.exe skills/run-audit/scripts/assess_resume.py \
  runs/<run_id> --format json
```

Confirm that the target role has no rejected refs and that the derived values
now agree with their formulas. Resume only when `resume_allowed=true` and the
user agrees:

```bash
tradingagents run --resume <run_id> --config <original config>
```

If `recommended_action` is `stop_data_unavailable`, `stop_empty_evidence`, or
`stop_validation_override`, do not resume. Report the blocking reason and
recommend switching the provider chain, restoring blocking mode, or marking the
ticker unsupported.

## References

- `AGENTS.md` §9/§12: data_refs, validation, adjust/resume boundaries
- `docs/validation-guide.zh-CN.md` §5.2: strict derived validation semantics
- `tradingagents/evidence/derived_refs.py`: shared evaluator used by the script
- `docs/user-faq.zh-CN.md` Q13.1: derived value correction order
- `docs/manual-review.zh-CN.md`: adjust workflow and audit rules

## Rules

- Never invent a value; only use formula/inputs/evidence.
- Never auto-apply; always `--dry-run` and ask the user.
- Mark a derived value `needs_human` when the formula, inputs or unit cannot be
  determined unambiguously. Do not guess or force a correction.
- After two failed adjustment attempts on the same ref, or when `adjust` would
  need `--allow-unverified`, stop and hand the ref to the user with the evidence
  values, formula candidates and attempted corrections.
- Never use `--allow-unverified` to save a value that contradicts the evidence;
  that flag is only for unreadable/missing evidence confirmed by the user.
- Do not edit `outputs/` directly; all changes go through `adjust` so the
  `manual_adjustments` audit is preserved.
- Do not patch only the report when an upstream derived value is wrong.
- Do not treat a successful `adjust` as proof that every issue is fixed;
  re-run `validation` and check the target role's `rejected` list.
- Do not overwrite an existing suggestions/fix file; create a new timestamped
  file.
- If the issue is `impact=analysis` in PM review, explain that the user must
  decide whether to re-analyze; do not silently rewrite conclusions.
- Keep `unit`, `period`, `basis`, `evidence_ids`, and `source_path` unchanged
  unless the user explicitly asks to change them.
- Never set `TRADINGAGENTS_VALIDATION_BLOCKING=0`, edit `.env`, or pass a
  validation-only override to bypass a gate.
- If required evidence is unavailable, stop instead of resuming; resume cannot
  create data that the provider does not return.
- Run the resume gate before applying corrections. If it returns
  `stop_data_unavailable`, `stop_empty_evidence`, or `stop_validation_override`,
  do not apply or resume; report the blocking reason.
- At most one resume per correction batch. If the same failure recurs, stop and
  report instead of looping.

## Acceptance example

`20261212_055653_ab052b` is a working example:

- `interest_bearing_debt_2026q3` formula sums short/long/lease debt, but the
  stored value was an older 25.36 亿;
- `net_cash_2026q3` reused the wrong result;
- narrative repeated 25.4 亿 and 80.8 亿.

The audit should find the base mismatch, report `net_cash` as a dependent, and
the LLM should propose the three-level correction above. A dry-run must pass
before the user applies it.
