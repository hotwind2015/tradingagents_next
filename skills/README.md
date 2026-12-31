# Project Skills

供 OpenCode 等 Agent 环境使用的项目级 skills。Skill 只封装现有 CLI 和产物读取，
不复制分析或校验业务逻辑。

| Skill ID | 用途 |
|---|---|
| `flow-verify` | 运行离线流程回归矩阵并审阅 Markdown/JSON 报告 |
| `run-audit` | 只读审计一次 run 的阶段、失败点、attempt、下一步，并判断能否安全 resume |
| `validation-triage` | 汇总校验失败、生成修正建议并预览 adjust |
| `derived-value-audit` | 审计派生值公式/依赖/narrative 不一致，生成候选修正文件并 dry-run |
| `report-finalize-triage` | 诊断最终报告校验错误，生成文本型 draft 修正文件并 dry-run |
| `session-bridge` | 在测试 session 与实现 session 之间发送结构化 handoff 消息，无需插件 |
| `full-run` | 一键串行一只标的的分析全流程：标的/配置/语言建议、`run`、审计校验、确认后修订、`run --resume`、最终报告交付 |

## 使用方式

在支持 skills 的 Agent 环境中，直接提及 skill ID，例如：

```text
@flow-verify 检查这次流程改动
@run-audit 看一下 20261211_024844_4b35e3
@validation-triage 汇总这个 run 的 rejected data_refs
@derived-value-audit 检查这个 run 的派生值公式和 narrative 是否一致
@report-finalize-triage 看一下这个 run 的最终报告校验错误
@session-bridge 把这个测试问题转给实现 session
@full-run 分析 600519（或 AAPL；可加 --auto-apply 应用无歧义修订）
```

或在 `opencode.json` 中注册本项目目录：

```json
{
  "skills": ["./skills"]
}
```

## 约定

- 先只读，再修改；apply 前必须得到用户确认
- 只有证据值明确且无歧义时才自动修正；同一对象连续 2 次修正失败或需要 `--allow-unverified` 时停止并请求人工确认，不强行保存与证据冲突的值
- 任何 `run --resume` 之前必须运行 `run-audit` 的 `assess_resume.py`；`resume_allowed=false` 时不得 resume
- 禁止设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`、修改 `.env` 或用 validation-only 绕过校验门禁
- 证据数据无法提供（`stop_data_unavailable` / `stop_empty_evidence`）时停止并报告，不循环 resume
- 不编造证据 ID、数值或修正值
- 报告统一输出到 `runs/_selftest/` 或用户指定路径
