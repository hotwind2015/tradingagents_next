[TEST_PLAN]
round: v1.0/round-01
date: <YYYY-MM-DD>

environment:
  opencode_client: <opencode --version>
  opencode_server: <opencode api get /api/info version>
  test_session: <test-session-id>
  test_agent: build
  test_agent_model: <providerID/modelID>
  analysis_model: <providerID/modelID>  # quick/deep runtime model from effective_config / run.log
  program_session: <program-session-id>
  program_model: <providerID/modelID>
  python: <python --version>
  os: <Windows/macOS/Linux>
  repo_commit: <git rev-parse --short HEAD>
  workspace: <clean / pending changes>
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
  - Do not edit source, config, templates, AGENTS.md, or docs outside the round directory.
  - Use validation/adjust/resume for run data issues.
  - Stop and report a program/config issue when it is not fixable with adjust/resume.
  - Keep test scripts under tests/manual/round-01/ or runs/<run_id>/test_scripts/.
  - Never create scripts or temporary files in the repository root.
  - Do not hand-edit outputs/, report/, or raw/.
  - Do not use TRADINGAGENTS_VALIDATION_BLOCKING=0 or edit .env.
  - Stop after 3 consecutive network timeouts.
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
  program_session: <program-session-id>
  issue_command: python skills/session-bridge/scripts/session_bridge.py issue --to <program-session-id> --from-session <test-session-id> --run-id <run_id> --log runs/<run_id>/run.log --severity fixable --summary "<symptom>" --expected "<expected>"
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
