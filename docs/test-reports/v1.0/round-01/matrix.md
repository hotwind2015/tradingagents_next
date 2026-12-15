# v1.0 Round 01 测试矩阵

> 状态图例：`pending` / `running` / `passed` / `failed` / `blocked` /
> `unsupported`。正式开测时由测试 session 填写 run ID、结果、bug 和报告路径。

| ID | Market | Ticker | Lang | Preset | Config | Run ID | Status | Bugs | Final report |
|---|---|---|---|---|---|---|---|---|---|
| US-01 | US | NVDA | en-US | default | `config/default.yaml` | 20261214_054650_281017 | passed | R01-BUG-001 (fixed), R01-BUG-005 (fixed) | runs/20261214_054650_281017/report/NVDA_default_en-US_20261214_054650_281017.md |
| US-02 | US | AAPL | en-US | default | `config/default.yaml` | 20261214_063131_5d1bbc | passed | R01-BUG-005 (fixed) | runs/20261214_063131_5d1bbc/report/AAPL_default_en-US_20261214_063131_5d1bbc.md |
| US-03 | US | TSLA | en-US | default | `config/default.yaml` | - | pending (optional) | - | - |
| CN-01 | A-share | 600036 | zh-CN | default | `config/default_cn.yaml` | 20261214_071722_ab2918 | passed | R01-BUG-002 (fixed), R01-BUG-006 (fixed) | runs/20261214_071722_ab2918/report/600036_default_zh-CN_20261214_071722_ab2918.md |
| CN-02 | A-share | 002011 | zh-CN | default | `config/default_cn.yaml` | 20261214_073727_2ae1c2 | running | R01-BUG-003 | - |
| HK-01 | HK | 0700.HK | en-US | default | `config/default.yaml` | 20261214_075003_506c9e | unsupported | R01-BUG-004 (known limitation) | - |

## 计数

- 美股完成：2 / 2
- A 股完成：1 / 2
- en-US 报告完成：2 / 1
- 程序 bug：0 open / 4 fixed / 1 retest / 1 wontfix
- 已知限制：待记录

## 备注

- US-03 和 HK-01 为可选覆盖，不计入 2+2 的最低要求。
- HK-01 只用于验证数据不可用止损；本 run 标记 `unsupported`，不循环 resume。HK/Yahoo 数据缺口可能以 validation rejected 形式出现，属于 v1.0 已知限制。
- 正式 run ID 写入后，不要覆盖历史行；修正/复跑使用新的 run ID 或在 Bugs
  列记录关联 bug。
