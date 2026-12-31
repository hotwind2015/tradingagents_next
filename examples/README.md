# Examples

这些示例用于展示平台扩展能力，重点在**输入/输出流**和插件接口，不强制使用产品内部的 LangChain/LangGraph 分析角色实现。

## 设计原则

- 分析角色可以用最简单的方式实现：`RoleBase` + `.j2` 模板 + `llm_client.invoke()` 的普通消息调用
- 流程管理由平台负责；角色内部是否使用工具、LangChain 或 LangGraph 由角色自己决定
- 示例优先使用 mock provider / mock LLM，离线可运行，不依赖 API Key
- 产品完整代码是最深层级的参考；示例不复制整套产品实现

## 版本适配

示例跟随当前主分支，不单独按版本维护。v1.0 发版准备期间已在当前代码上复核 `plan` 和示例运行命令（`01`/`03` smoke 通过，`02`/`04` 离线 run 通过，结果见 [`../docs/release-checklist.zh-CN.md`](../docs/release-checklist.zh-CN.md)）。如果以后需要多个版本并存，再按版本拆分目录。

## 计划中的示例

| 目录 | 展示内容 | 状态 |
|---|---|---|
| `01_minimal_provider/` | 最小 DataProvider，静态/mock 数据 | 可用 |
| `02_custom_role/` | 自定义 role + `.j2` 模板 + plain LLM message | 可用 |
| `03_validation_rule/` | YAML/Python 确定性校验规则 | 可用 |
| `04_full_team_simple/` | 简单完整团队：3 个分析角色 + PM + mock provider/LLM | 可用 |
| `legacy_plugin_architecture/` | 迁移前代码基线，用于架构对照 | 历史参考 |

## 快速验证

使用 `uv` 时可在 `tradingagents` 命令前加 `uv run`；安装方式见 [`../README.zh-CN.md`](../README.zh-CN.md)。

```bash
python examples/01_minimal_provider/smoke.py
python examples/03_validation_rule/smoke.py

tradingagents run --ticker DEMO \
  --config examples/02_custom_role/config.yaml \
  --plugin-dir examples/02_custom_role

tradingagents run --ticker DEMO \
  --config examples/04_full_team_simple/config.yaml \
  --plugin-dir examples/04_full_team_simple
```

## 当前可用

`01` 和 `03` 是纯离线 smoke；`02` 和 `04` 使用 mock provider/LLM 跑完整平台流程，不需要 API Key。`02`/`04` 的 simple PM 只做基础调度和报告汇总，不包含产品内置的 Reporter、PM 审核和 finalize。

`legacy_plugin_architecture/` 保留为旧代码基线，用于查看简单角色、模板、provider 和配置的组织方式，以及和当前产品实现对比。

## 运行约定

```bash
# 只读检查配置和插件发现
tradingagents plan --config <example-config> --plugin-dir <example-dir>

# 离线回归
tradingagents selftest --suite flow
```

示例 smoke 命令会写入各示例的 README，并与 `selftest` 一起作为 v1.0 的回归入口。
