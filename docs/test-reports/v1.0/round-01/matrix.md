# v1.0 Round 01 测试矩阵

> 状态图例：`pending` / `running` / `passed` / `failed` / `blocked` /
> `unsupported`。正式开测时由测试 session 填写 run ID、结果、bug 和报告路径。

| ID | Market | Ticker | Lang | Preset | Config | Run ID | Status | Bugs | Final report |
|---|---|---|---|---|---|---|---|---|---|
| US-01 | US | NVDA | en-US | default | `config/default.yaml` | 20261214_054650_281017 | passed | R01-BUG-001 (fixed) | runs/20261214_054650_281017/report/NVDA_default_en-US_20261214_054650_281017.md |
| US-02 | US | AAPL | en-US | default | `config/default.yaml` | 20261214_063131_5d1bbc | running | - | - |
| US-03 | US | TSLA | en-US | default | `config/default.yaml` | - | pending (optional) | - | - |
| CN-01 | A-share | 600036 | zh-CN | default | `config/default_cn.yaml` | - | pending | - | - |
| CN-02 | A-share | 002011 | zh-CN | default | `config/default_cn.yaml` | - | pending | - | - |
| HK-01 | HK | 0700.HK | en-US | default | `config/default.yaml` | - | pending (gate) | - | - |

## 计数

- 美股完成：1 / 2
- A 股完成：0 / 2
- en-US 报告完成：1 / 1
- 程序 bug：0 open / 1 fixed
- 已知限制：待记录

## 备注

- US-03 和 HK-01 为可选覆盖，不计入 2+2 的最低要求。
- HK-01 只用于验证数据不可用止损，预期输出
  `stop_data_unavailable` / `stop_empty_evidence`，不执行 resume。
- 正式 run ID 写入后，不要覆盖历史行；修正/复跑使用新的 run ID 或在 Bugs
  列记录关联 bug。
