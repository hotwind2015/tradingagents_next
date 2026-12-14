# v1.0 Round 03 测试矩阵（发版候选回归）

> 状态图例：`pending` / `running` / `passed` / `failed` / `blocked` /
> `unsupported`。本轮回跑前两轮代表标的，不扩新范围。

| ID | Market | Ticker | Lang | Preset | Config | Run ID | Status | Bugs | Final report |
|---|---|---|---|---|---|---|---|---|---|
| R03-US-01 | US | NVDA | en-US | default | `config/default.yaml` | - | pending | - | - |
| R03-US-02 | US | JPM | en-US | default | `config/default.yaml` | - | pending | - | - |
| R03-CN-01 | A-share | 600036 | zh-CN | default | `config/default_cn.yaml` | - | pending | - | - |
| R03-CN-02 | A-share | 600519 | zh-CN | default | `config/default_cn.yaml` | - | pending | - | - |

## 计数

- 美股完成：0 / 2
- A 股完成：0 / 2
- en-US 报告完成：0 / 1
- 回归 bug：0 open / 0 fixed
- 已知限制：待记录

## 备注

- 本轮的 run ID 必须是新的；不复用 Round 01/02 的 run。
- 如果某个标的发生回归，记录 bug 并停止，不通过修改测试预期来“通过”。
- Round 03 通过后，`v1.0/README.md` 更新最终状态。
