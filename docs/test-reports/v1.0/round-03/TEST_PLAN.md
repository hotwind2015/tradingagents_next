[TEST_PLAN]
round: v1.0/round-03
date: 2026-12-17

environment:
  opencode_client: 2.5.1
  opencode_server: 2.5.1
  test_session: ses_d7e94a5c7ffeD3RDsnhTAOb4JJ
  test_agent: build
  test_agent_model: WorkBuddyBridge/hy4flash-free
  analysis_model: openai/nvidia/nemotron-3-ultra-550b-a55b  # quick/deep runtime model from effective_config / run.log
  program_session: ses_d81a1b762ffeNdb5lVCjGv44ws
  program_model: WorkBuddyBridge/deepseek-v4.1-flash
  python: 3.12.9
  os: Windows
  repo_commit: e76e3e7
  workspace: clean
  config_us: config/default.yaml
  config_cn: config/default_cn.yaml
  report_preset: default
  providers_us: yfinance + FRED
  providers_cn: AKShare
  validation_blocking: 1
  run_args: --set models.deep.request_timeout=600  # Round 01 finding: slow provider deep requests can exceed default 300s; runtime override only

matrix:
  - id: R03-US-01
    ticker: NVDA
    lang: en-US
    preset: default
    config: config/default.yaml
  - id: R03-US-02
    ticker: JPM
    lang: en-US
    preset: default
    config: config/default.yaml
  - id: R03-CN-01
    ticker: "600036"
    lang: zh-CN
    preset: default
    config: config/default_cn.yaml
  - id: R03-CN-02
    ticker: "600519"
    lang: zh-CN
    preset: default
    config: config/default_cn.yaml

rules:
  - Follow this matrix exactly. Do not add new tickers or change language/preset.
  - This is a regression round: verify prior fixes and core flow, not new coverage.
  - Run exactly one ticker at a time. Do not start multiple ticker runs in parallel; parallel runs cause 429 errors and interfere with each other.
  - On a regression: pause the round, write the bug YAML, wait for [PROGRAM_FIXED], then retest the same ticker. Do not continue while a bug is open.
  - Do not edit source, config, templates, AGENTS.md, or docs outside the round directory.
  - Use validation/adjust/resume for run data issues.
  - Stop and report a program/config issue when it is not fixable with adjust/resume.
  - Keep test scripts under tests/manual/round-03/ or runs/<run_id>/test_scripts/.
  - Never create scripts or temporary files in the repository root.
  - Do not hand-edit outputs/, report/, or raw/.
  - Do not use TRADINGAGENTS_VALIDATION_BLOCKING=0 or edit .env.
  - For every run command add `--set models.deep.request_timeout=600` (Round 01 finding; runtime override only, does not bypass validation).
  - After 3 consecutive connection timeouts, pause the round and wait for explicit user instruction before resuming. Do not auto-retry after the pause.
  - Stop on impact=analysis and ask the user before re-analysis.
  - Do not loop resume when required evidence is unavailable.

reporting:
  round_dir: docs/test-reports/v1.0/round-03/
  matrix: docs/test-reports/v1.0/round-03/matrix.md
  bug_template: docs/test-reports/BUG-TEMPLATE.yaml
  bug_dir: docs/test-reports/v1.0/round-03/bugs/
  write_allowlist:
    - docs/test-reports/v1.0/round-03/
    - tests/manual/round-03/
    - runs/<run_id>/test_scripts/

handoff:
  program_session: ses_d81a1b762ffeNdb5lVCjGv44ws
  issue_command: python skills/session-bridge/scripts/session_bridge.py issue --to ses_d81a1b762ffeNdb5lVCjGv44ws --from-session ses_d7e94a5c7ffeD3RDsnhTAOb4JJ --run-id <run_id> --log runs/<run_id>/run.log --severity fixable --summary "<symptom>" --expected "<expected>"
  reply_expected: "[PROGRAM_FIXED] with summary, changed_files, verification, next"
  when_passed: "[TEST_PASSED] with run_id and final_report path"
  when_new_issue: "[TEST_ISSUE] with a new handoff_id"

acceptance:
  - 2 US + 2 CN runs complete or have a clear failure/fix path
  - at least 1 en-US report is complete
  - no regression from rounds 01 and 02
  - matrix.md is complete and traceable to run IDs and report paths
  - environment record is complete
  - the conclusion is recorded in v1.0/README.md for release notes
