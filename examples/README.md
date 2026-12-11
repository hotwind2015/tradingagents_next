# Examples

这些示例用于展示平台扩展能力，重点在**输入/输出流**和插件接口，不强制使用产品内部的 LangChain/LangGraph 分析角色实现。

## 设计原则

- 分析角色可以用最简单的方式实现：`RoleBase` + `.j2` 模板 + `llm_client.invoke()` 的普通消息调用
- 流程管理由平台负责；角色内部是否使用工具、LangChain 或 LangGraph 由角色自己决定
- 示例优先使用 mock provider / mock LLM，离线可运行，不依赖 API Key
- 产品完整代码是最深层级的参考；示例不复制整套产品实现

## 版本适配

示例跟随当前主分支，不单独按版本维护。v1.0 发版前需要在 v1.0 代码上重新执行 `plan` 和示例 smoke，确认命令、配置和插件接口仍然可用。如果以后需要多个版本并存，再按版本拆分目录。

## 计划中的示例

| 目录 | 展示内容 | 状态 |
|---|---|---|
| `01_minimal_provider/` | 最小 DataProvider，静态/mock 数据 | 待补充 |
| `02_custom_role/` | 自定义 role + `.j2` 模板 + plain LLM message | 待补充 |
| `03_validation_rule/` | YAML/Python 确定性校验规则 | 待补充 |
| `04_full_team_simple/` | 简单完整团队：多角色 + mock provider/LLM（从 legacy 复制/清理） | 待补充 |
| `legacy_plugin_architecture/` | 迁移前代码基线，用于架构对照 | 现有 |

## 当前可用

`legacy_plugin_architecture/` 可以用于：

- 查看简单角色、模板、provider 和配置的组织方式
- 用 `plan` 检查配置与插件发现
- 对比迁移后的产品实现

离线完整运行所需的 mock provider/LLM 配置正在补充，完成后会迁入 `04_full_team_simple/`。

## 运行约定

```bash
# 只读检查配置和插件发现
tradingagents plan --config <example-config> --plugin-dir <example-dir>

# 离线回归
tradingagents selftest --suite flow
```

示例 smoke 命令会写入各示例的 README，并与 `selftest` 一起作为 v1.0 的回归入口。
