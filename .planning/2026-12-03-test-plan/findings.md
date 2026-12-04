# Findings & Decisions

## Requirements
- 会话级自动笔记：随对话增量更新，无需显式触发
- 存储在会话目录（而非项目级 `.planning/`）
- 格式自由、低噪音、可检索
- 类似 GitHub Copilot 的自动 plan.md 体验

## Research Findings
- `opencode-planning-with-files@1.2.0` 设计为**项目级结构化规划**：
  - 输出目录：`.planning/YYYY-MM-DD-slug/`
  - 三文件固定结构：`task_plan.md`、`findings.md`、`progress.md`
  - 需显式 `pwf_init` 触发
  - 适合多阶段任务规划，不适合会话级自由笔记
- OpenCode Automation 可能支持事件触发，但 `session.message` 事件是否存在未确认
- 当前会话目录位于 `.opencode/`（项目本地），可直接写入

## Technical Decisions
| Decision | Rationale |
|----------|-----------|
| 采用 Agent 主动维护 `.opencode/session-notes.md` (方案 C) | 零配置、即时可用、格式完全可控、演示成本最低 |
| 格式：时间轴 + 主题标签 + 决策/待办/发现 | 可 grep、可人工阅读、低噪音、支持增量追加 |
| 更新触发：关键节点/话题切换/用户显式要求 | 避免每轮都写入产生噪音，平衡实时性与整洁度 |

## Issues Encountered
| Issue | Resolution |
|-------|------------|
| 插件默认写项目级目录，非会话级 | 另建 `session-notes.md`，不依赖插件自动化 |
| 无法直接获取当前 session ID | 使用项目本地 `.opencode/` 目录作为替代 |

## Resources
- 插件源码/文档：待查阅 GitHub 确认是否支持 `outputDir` 配置
- OpenCode Automation 事件列表：需查 `/api/events` 或文档