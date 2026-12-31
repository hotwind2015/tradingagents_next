# Round 02 Test Matrix

| ID | Ticker | Lang | Preset | Config | Status | Run ID | Report Path | Bugs |
|----|--------|------|--------|--------|--------|--------|-------------|------|
| R02-US-01 | JPM | en-US | default | config/default.yaml | passed | 20261215_055219_89b897 | runs/20261215_055219_89b897/report/JPM_default_en-US_20261215_055219_89b897.md | - |
| R02-US-02 | JNJ | en-US | default | config/default.yaml | passed | 20261215_063744_325343 | runs/20261215_063744_325343/report/JNJ_default_en-US_20261215_063744_325343.md | - |
| R02-CN-01 | 600519 | zh-CN | default | config/default_cn.yaml | **retest passed** | 20261216_045935_3ac949 | runs/20261216_045935_3ac949/report/600519_default_zh-CN_20261216_045935_3ac949.md | Original run 20261215_072351_0f6c9f report invalid (wrong /10 scale). Retest: 营收1310亿、归母净利645亿、存货614亿、OCF841亿、FCF826亿 — 全部正确量级 |
| R02-CN-02 | 300750 | zh-CN | default | config/default_cn.yaml | **retest passed** | 20261216_062720_02d04b | runs/20261216_062720_02d04b/report/300750_default_zh-CN_20261216_062720_02d04b.md | Fixed: fundamentals_analyst (holder concentration), market_analyst (boll_ub). Retest: 归母净利645.3亿、OCF616.3亿、FCF194.6亿 — 全部正确量级 |
| R02-HK-01 | 0700.HK | en-US | default | config/default.yaml | unsupported (expected) | 20261215_094527_569dc7 | - | Data unavailable: no cash flow, Reddit 422, StockTwits 404. Provider returns empty list, no placeholder evidence. |

## Environment
- opencode_client: 2.4.2
- opencode_server: 2.5.1
- test_session: ses_d87c15cdbffe5mgQ5KOHWit2jj
- test_agent: build
- test_agent_model: nvidia/nemotron-3-ultra-550b-a55b
- analysis_model: openai/nvidia/nemotron-3-ultra-550b-a55b
- program_session: ses_d9aa6bb86ffeB2jmd791hLvfEc
- program_model: opencode/deepseek-v4.1-flash
- python: 3.12.9
- os: Windows
- repo_commit: 69730e3
- validation_blocking: 1
- run_args: --set models.deep.request_timeout=600

## Notes
- Run exactly one ticker at a time
- On new bug: pause round, write bug YAML, wait for [PROGRAM_FIXED], then resume/retest same ticker
- After 3 consecutive connection timeouts, pause and wait for user instruction
- Stop on impact=analysis and ask user before re-analysis
- Do not loop resume when required evidence is unavailable
- HK ticker is optional; expected to stop with data_unavailable or empty_evidence