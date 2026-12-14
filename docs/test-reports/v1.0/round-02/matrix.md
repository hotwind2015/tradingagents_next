# v1.0 Round 02 测试矩阵

> 状态图例：`pending` / `running` / `passed` / `failed` / `blocked` /
> `unsupported`。Round 01 关闭后开始。

| ID | Market | Ticker | Lang | Preset | Config | Run ID | Status | Bugs | Final report |
|---|---|---|---|---|---|---|---|---|---|
| R02-US-01 | US | JPM | en-US | default | `config/default.yaml` | - | pending | - | - |
| R02-US-02 | US | JNJ | en-US | default | `config/default.yaml` | - | pending | - | - |
| R02-CN-01 | A-share | 600519 | zh-CN | default | `config/default_cn.yaml` | - | pending | - | - |
| R02-CN-02 | A-share | 300750 | zh-CN | default | `config/default_cn.yaml` | - | pending | - | - |
| R02-HK-01 | HK | 0700.HK | en-US | default | `config/default.yaml` | - | pending (gate) | - | - |

## 计数

- 美股完成：0 / 2
- A 股完成：0 / 2
- en-US 报告完成：0 / 1
- 程序 bug：0 open / 0 fixed
- 已知限制：待记录

## 备注

- R02-HK-01 只用于验证数据不可用止损，不计入 2+2。
- 如果 300750 的 AKShare 覆盖不足，记录为 `unsupported` 或数据缺口，不循环
  resume；由用户决定是否替换为 000333 / 600276。
