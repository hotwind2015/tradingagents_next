# v1.0 Round 01 测试矩阵

> 状态图例：`pending` / `running` / `passed` / `failed` / `blocked` /
> `unsupported`。正式开测时由测试 session 填写 run ID、结果、bug 和报告路径。

| ID | Market | Ticker | Lang | Preset | Config | Run ID | Status | Bugs | Final report |
|---|---|---|---|---|---|---|---|---|---|
| US-01 | US | NVDA | en-US | default | `config/default.yaml` | 20261214_054650_281017 | passed | R01-BUG-001 (fixed), R01-BUG-005 (fixed) | runs/20261214_054650_281017/report/NVDA_default_en-US_20261214_054650_281017.md |
| US-02 | US | AAPL | en-US | default | `config/default.yaml` | 20261214_063131_5d1bbc | passed | R01-BUG-005 (fixed) | runs/20261214_063131_5d1bbc/report/AAPL_default_en-US_20261214_063131_5d1bbc.md |
| US-03 | US | TSLA | en-US | default | `config/default.yaml` | 20261215_013345_ba318f | passed (attempt 7, blocking on) | R01-BUG-008 (rate limit, proxy used), R01-BUG-009 (fixed), R01-BUG-010 (fixed), R01-BUG-011 (process, wontfix), DR-052 formula fix | runs/20261215_013345_ba318f/report/TSLA_default_en-US_20261215_013345_ba318f.md |
| CN-01 | A-share | 600036 | zh-CN | default | `config/default_cn.yaml` | 20261214_071722_ab2918 | passed | R01-BUG-002 (fixed), R01-BUG-006 (fixed) | runs/20261214_071722_ab2918/report/600036_default_zh-CN_20261214_071722_ab2918.md |
| CN-02 | A-share | 002011 | zh-CN | default | `config/default_cn.yaml` | 20261214_073727_2ae1c2 | passed (retest, `request_timeout=600`) | R01-BUG-003 (fixed), R01-BUG-007 (fixed via runtime timeout override) | runs/20261214_073727_2ae1c2/report/002011_default_zh-CN_20261214_073727_2ae1c2.md |
| HK-01 | HK | 0700.HK | en-US | default | `config/default.yaml` | 20261214_075003_506c9e | unsupported | R01-BUG-004 (known limitation) | - |

## 计数

- 美股完成：3 / 3 (all passed)
- A 股完成：2 / 2 (all passed)
- en-US 报告完成：3 / 3
- 程序 bug：0 open / 8 fixed / 0 retest / 3 wontfix
- 已知限制：HK 数据不可用 (R01-BUG-004), US-03 yfinance 限流 (R01-BUG-008, resolved with proxy), 慢速 provider 默认 300s deep 超时不足 (CN-02 使用 600s)

## 备注

- HK-01 为可选覆盖，不计入 2+2 的最低要求；CN-02 已通过（retest，`--set models.deep.request_timeout=600`）。
- HK-01 只用于验证数据不可用止损；本 run 标记 `unsupported`，不循环 resume。HK/Yahoo 数据缺口可能以 validation rejected 形式出现，属于 v1.0 已知限制。
- 连接超时止损：连续 3 次连接超时（读取/生成超时）自动停止，不再 resume。CN-02 初始 3 次 300s 超时触发止损，retest 使用 `--set models.deep.request_timeout=600` 成功通过 risk_manager judge。
- CN-02 retest（2026-12-15 13:04–13:21）以默认阻断模式完成：审核 attempt 1 `approved`、0 issues、`validation_only=false`、`validation.before/after/suppressed` 全空；全部角色 `data_refs` rejected 0。报告保留 1 项人工复核：正文“报告撰写说明”出现字面占位符 `ev-XXXX`（说明性文字，非缺失引用），不影响通过，但属于报告文字瑕疵。
- CN-02 默认 300s 不足的原因：A 股证据体量较大，risk_manager judge 单次请求常超过 300s；`models.deep.request_timeout=600` 为运行时覆盖，不修改 `config/default_cn.yaml` 默认值。
- US-03 (TSLA) 初始 run 遇到 yfinance 限流（R01-BUG-008），使用代理后证据采集成功；后续 research_manager judge 阶段连续 3 次超时触发止损，修正 DR-052 公式后继续。
- US-03 的 attempt 1-6 不可作为通过依据：attempt 1-5 因 PM 复核复用旧审核结果（R01-BUG-009）反复命中草稿中已不存在的 "December 20" 问题；attempt 6 又用 `TRADINGAGENTS_VALIDATION_BLOCKING=0` 定稿（R01-BUG-011），且应用的章节补丁把第 3 节截成单一子章节（R01-BUG-010）。
- R01-BUG-009/010 修复后以默认阻断模式重新 finalize：12:17 检出缓存审核过期并重跑审核，attempt 7 `approved`、0 issues、`validation_only=false`、第 3 节 6 个子章节完整恢复、无 "December 20" 引用，方记为 passed。
- 正式 run ID 写入后，不要覆盖历史行；修正/复跑使用新的 run ID 或在 Bugs
  列记录关联 bug。
