=== 项目文档与协作规范（所有 Agent/会话必读、自动遵守）===

## 1. 权威文档（唯一执行依据，按顺序阅读）
1. `AGENTS.md`：开发规范、架构边界、提交要求
2. `docs/README.md`：文档索引与当前阶段
3. `docs/analysis-roadmap.zh-CN.md`：分析能力演进路线图
4. `docs/plugin-development.zh-CN.md` / `docs/validation-guide.zh-CN.md`：按任务类型选读
5. `plan.md`（根目录，本地工作稿，不入 Git）：当前任务快照、决策和待办

## 2. 非依据文档
- `.opencode/` 下的计划、归档和会话笔记属于历史草稿，**不作为执行依据**，不要据此推进工作。
- `.planning/` 由 `pwf_*` 工具自动管理，不手动干预。

## 3. 文档维护
- 阶段目标、优先级或架构决策变化时，同步更新 `AGENTS.md` §0、`docs/README.md` 和 `docs/analysis-roadmap.zh-CN.md`。
- 复杂任务的计划写入根目录 `plan.md`（按 `AGENTS.md` §14 维护），不要新建散落的计划文件。
- 不自动执行 `git commit`，提交需用户确认；提交信息用英文 Conventional Commits。

---
当前阶段：阶段二 · Risk Manager 三方风险辩论。详见 `docs/README.md` 与 `docs/analysis-roadmap.zh-CN.md`。