[TEST_PLAN]
round: v1.0/round-01
date: 2026-12-14

environment:
  opencode_client: 2.4.2
  opencode_server: 2.5.1
  test_session: ses_d8cf2166effeIaSih4y9oEE2Lv
  test_agent: build
  test_agent_model: nvidia/nemotron-3-ultra-550b-a55b
  analysis_model: openai/nvidia/nemotron-3-ultra-550b-a55b  # quick/deep runtime model from effective_config / run.log
  program_session: ses_d9aa6bb86ffeB2jmd791hLvfEc
  program_model: opencode/deepseek-v4.1-flash
  python: 3.12.9
  os: Windows
  repo_commit: 8174961
  workspace: clean
  config_us: config/default.yaml
  config_cn: config/default_cn.yaml
  report_preset: default
  providers_us: yfinance + FRED
  providers_cn: AKShare
  validation_blocking: 1

matrix:
  - id: US-01
    ticker: NVDA
    lang: en-US
    preset: default
    config: config/default.yaml
  - id: US-02
    ticker: AAPL
    lang: en-US
    preset: default
    config: config/default.yaml
  - id: US-03
    ticker: TSLA
    lang: en-US
    preset: default
    config: config/default.yaml
    optional: true
  - id: CN-01
    ticker: "600036"
    lang: zh-CN
    preset: default
    config: config/default_cn.yaml
  - id: CN-02
    ticker: "002011"
    lang: zh-CN
    preset: default
    config: config/default_cn.yaml
  - id: HK-01
    ticker: "0700.HK"
    lang: en-US
    preset: default
    config: config/default.yaml
    optional: true
    expected: stop_data_unavailable or stop_empty_evidence; do not resume

rules:
  - Follow this matrix exactly. Do not change tickers, language, or preset on your own.
  - Run exactly one ticker at a time. Do not start multiple ticker runs in parallel; parallel runs cause 429 errors and interfere with each other.
  - On a new bug: pause the round, write the bug YAML, wait for [PROGRAM_FIXED], then resume/retest the same ticker. Do not start the next ticker while a bug is open.
  - Do not edit source, config, templates, AGENTS.md, or docs outside the round directory.
  - Use validation/adjust/resume for run data issues.
  - Stop and report a program/config issue when it is not fixable with adjust/resume.
  - Keep test scripts under tests/manual/round-01/ or runs/<run_id>/test_scripts/.
  - Never create scripts or temporary files in the repository root.
  - Do not hand-edit outputs/, report/, or raw/.
  - Do not use TRADINGAGENTS_VALIDATION_BLOCKING=0 or edit .env.
  - Stop after 3 consecutive connection timeouts: pause the round and wait for explicit user instruction before resuming. Do not auto-retry after the pause.
  - Stop on impact=analysis and ask the user before re-analysis.
  - Do not loop resume when required evidence is unavailable.

reporting:
  round_dir: docs/test-reports/v1.0/round-01/
  matrix: docs/test-reports/v1.0/round-01/matrix.md
  bug_template: docs/test-reports/v1.0/round-01/bugs/BUG-TEMPLATE.yaml
  bug_dir: docs/test-reports/v1.0/round-01/bugs/
  write_allowlist:
    - docs/test-reports/v1.0/round-01/
    - tests/manual/round-01/
    - runs/<run_id>/test_scripts/

handoff:
  program_session: ses_d9aa6bb86ffeB2jmd791hLvfEc
  issue_command: python skills/session-bridge/scripts/session_bridge.py issue --to ses_d9aa6bb86ffeB2jmd791hLvfEc --from-session ses_d8cf2166effeIaSih4y9oEE2Lv --run-id <run_id> --log runs/<run_id>/run.log --severity fixable --summary "<symptom>" --expected "<expected>"
  reply_expected: "[PROGRAM_FIXED] with summary, changed_files, verification, next"
  when_passed: "[TEST_PASSED] with run_id and final_report path"
  when_new_issue: "[TEST_ISSUE] with a new handoff_id"

acceptance:
  - 2 US + 2 CN runs have a clear outcome
  - at least 1 en-US report is complete
  - all bugs are fixed / wontfix / retest with a conclusion
  - matrix.md is complete and traceable to run IDs and report paths
  - environment record is complete
  - the round README can be cited by release notes
