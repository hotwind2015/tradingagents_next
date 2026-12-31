---
name: Session Bridge
description: Send structured handoff messages between OpenCode sessions (test and implementation) through the local server API, without a plugin.
---

# Session Bridge

Use this skill when one OpenCode session finds a program-side issue and another
session must fix it, then hand control back. It is designed for a **test
session** and an **implementation session** working on the same project.

This uses the running OpenCode service through `opencode api`. It does not
create a second agent and does not need a plugin or extra configuration.

## Commands

All commands run from the project root:

```bash
python skills/session-bridge/scripts/session_bridge.py <command> ...
```

### Test session reports an issue

```bash
python skills/session-bridge/scripts/session_bridge.py issue \
  --to <program-session-id> \
  --from-session <test-session-id> \
  --run-id <run_id> \
  --log runs/<run_id>/run.log \
  --report runs/<run_id>/report/<final-or-draft>.md \
  --severity fixable \
  --summary "English report fails on the Analytical Bias disclosure" \
  --expected "PM review accepts Analysis Tendency or the prompt requires Analytical Bias"
```

### Implementation session replies

```bash
python skills/session-bridge/scripts/session_bridge.py fixed \
  --to <test-session-id> \
  --from-session <program-session-id> \
  --summary "Sections validate by number; disclosure aliases and replacement guard added" \
  --changed-files "templates/report/default/report_spec.yaml, tradingagents/report/validation.py" \
  --verification "227 tests passed; selftest --suite flow passed" \
  --next "Remove the stale PM review cache and resume run <run_id>"
```

### Bug watcher

The implementation session can watch a bug directory and forward new YAML files
automatically:

```bash
python skills/session-bridge/scripts/session_bridge.py watch-bugs \
  --to <program-session-id> \
  --from-session <test-session-id> \
  --dir docs/test-reports/v1.0/round-01/bugs \
  --interval 5 \
  --skip-existing
```

`--skip-existing` marks current files as already handled and only forwards new
bug IDs. The watcher ignores `BUG-TEMPLATE.yaml` and closed statuses. Use
`--once --dry-run` to preview without sending. The state file is persistent, so
`--skip-existing` only suppresses the first scan of a new state file; later
`--once` invocations still forward newly created bugs.

For a round that lasts longer than one shell budget, create an automation with
a one-minute interval and a shell action that runs `watch-bugs --once
--skip-existing`. This avoids relying on a single long-lived shell process,
which can be stopped by the shell timeout.

### Raw operations

```bash
python skills/session-bridge/scripts/session_bridge.py send --to <session-id> --text "..."
python skills/session-bridge/scripts/session_bridge.py send --to <session-id> --text-file docs/test-reports/v1.0/round-01/TEST_PLAN.md
python skills/session-bridge/scripts/session_bridge.py wait --session <session-id>
python skills/session-bridge/scripts/session_bridge.py read --session <session-id>
```

`send` queues the message and returns by default. Add `--wait` only when you
intentionally want to block until the target session becomes idle. Do not use
`--wait` on both sides of a handoff; it can deadlock both sessions.

## Protocol

1. The test session sends `[TEST_ISSUE]` only when a program change is needed.
   Include the run ID, log path, symptom, and expected behavior.
2. The implementation session fixes the code, runs targeted tests, and sends
   `[PROGRAM_FIXED]` with changed files, verification, and the next command.
3. The test session resumes the test and replies with `[TEST_PASSED]` or a new
   `[TEST_ISSUE]`.
4. Reuse the same `handoff_id` in replies so both sessions can correlate.
5. Do not send secrets, tokens, or full report bodies; use file paths.
6. Do not edit `runs/` outputs directly from the bridge. Use `validation`,
   `adjust`, and `run --resume` as usual.

## Test mode

When using the bridge for a formal test round, follow
`docs/test-reports/README.md` and the current round under
`docs/test-reports/<version>/<round>/`.

- The test session may write only the current round directory and
  `tests/manual/<round>/`; it must not edit source, config, templates,
  `AGENTS.md`, or other docs.
- Run exactly one ticker at a time. Parallel ticker runs cause 429 errors and
  interfere with each other.
- On a new bug, pause the round, write the bug YAML, wait for
  `[PROGRAM_FIXED]`, then resume/retest the same ticker. Do not start the next
  ticker while a bug is open.
- Test scripts go under `tests/manual/<round>/` or
  `runs/<run_id>/test_scripts/`, never the repository root.
- Program issues use `[TEST_ISSUE]` plus a bug YAML from
  `docs/test-reports/<version>/<round>/bugs/`.
- Model-side data errors are not program bugs. Auto-adjust only when the evidence
  value is unambiguous; after two failed attempts on the same ref, or when
  `--allow-unverified` would be needed, send `[TEST_PAUSED]` with the ref
  details (role, ref_id, evidence value/quote, attempted corrections) and wait
  for a human decision. Per-item exemption requires explicit user confirmation
  (`confirmed: true` + `allow_unverified: true`, or CLI `--allow-unverified`
  for one ref) and must not be used for `unknown_evidence` or values that
  contradict the evidence.
- The implementation session replies with `[PROGRAM_FIXED]`, including
  changed files, verification, and the next command.
- Record the test environment (OpenCode versions, sessions, models, Python/OS,
  commit, config, providers, validation blocking) in the round README.

## Notes

- Session IDs start with `ses_`. The current session ID is available as
  `$env:OPENCODE_SESSION_ID` (PowerShell) in the shell.
- The target session may already be running; the prompt is queued and the
  agent starts or resumes when it can. Sends return immediately by default;
  use `wait` or `--wait` only for an intentional synchronous check.
- Do not use `--wait` on both sides of a handoff. Let each session finish its
  turn and reply; the reply starts the other session.
- `read` prints the latest assistant text message, not tool output.
- The bridge relies on `opencode api` being on `PATH` and the background
  service being healthy. Check with `opencode service status` or
  `opencode api get /api/info` if a command fails.
- This is coordination tooling, not a replacement for the user's approval:
  program changes still follow the normal review and commit rules.

## Example handoff

```text
[TEST_ISSUE]
handoff_id: ho-20261214-01
from_session: ses_test...
run_id: 20261214_025628_030030
severity: fixable
log: runs/20261214_025628_030030/run.log
symptom: English report fails on Analytical Bias disclosure
expected: PM review accepts Analysis Tendency or prompt requires Analytical Bias
```

```text
[PROGRAM_FIXED]
handoff_id: ho-20261214-01
from_session: ses_program...
summary: Numeric section checks and language-aware disclosures added
verification: 227 tests passed; selftest --suite flow passed
next: Resume run 20261214_025628_030030 after clearing the stale PM review
```
