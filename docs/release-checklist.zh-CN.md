# v1.0 发版检查清单

> 状态：准备中。产品功能冻结，按本清单完成质量、文档、示例和发版核验。

## 1. 代码与版本

- [ ] 确定正式版本号（建议 `v1.0.0`）
- [ ] `pyproject.toml` 版本号与 tag 一致
- [ ] 工作区干净，无未提交的临时文件
- [ ] `.env` 不含 `TRADINGAGENTS_VALIDATION_BLOCKING=0`
- [ ] 无真实 API Key、cookie、私有数据进入仓库
- [ ] `git ls-files` 中无本地工作稿：`git ls-files | Select-String -Pattern '(^|/)plan[^/]*\.md$|^\.planning/'` 输出为空

## 2. 质量验证

- [ ] `tradingagents selftest --suite flow` 全绿
- [ ] `tradingagents status` 在成功 run 和失败 run 上输出正确
- [ ] `examples/01_minimal_provider/smoke.py` 通过
- [ ] `examples/03_validation_rule/smoke.py` 通过
- [ ] `examples/02_custom_role` 离线 run 通过
- [ ] `examples/04_full_team_simple` 离线 run 通过
- [ ] 至少 2 个美股真实 run 完成，或有明确失败/修正路径
- [ ] 至少 2 个 A 股真实 run 完成，或有明确失败/修正路径
- [ ] 默认阻断模式下没有未处理的高影响校验/报告错误

## 3. 文档

- [ ] 用户文档：`user-guide` / `manual-review` / `configuration` / `user-faq`
- [ ] `skills.zh-CN.md` 与 `skills/README.md` 一致
- [ ] 开发文档：`plugin-development` / `flow-architecture` / `validation-guide` / `analysis-roadmap`
- [ ] 开发文档中的命令、配置和插件 API 与 v1.0 一致
- [ ] `examples/README.md` 的版本说明和运行命令可用
- [ ] `README` / `README.zh-CN` 的安装、运行、项目结构一致
- [ ] `AGENTS.md` 的阶段、命令和架构边界同步

## 4. 发版说明

- [ ] 中英文 release notes 成对存在
- [ ] 章节、统计口径、命令和数字一致
- [ ] 明确预览版/正式版状态
- [ ] 已知限制与 roadmap 延后项一致
- [ ] 迁移/配置变更说明完整（如 `.j2` 移除、配置键变化）
- [ ] release body 使用英文，附中文说明链接

## 5. 发布流程

- [ ] 文件落盘并人工预览
- [ ] 打 tag
- [ ] 创建 GitHub Release（预览版加 `--prerelease`）
- [ ] 发布后核对 tag、Release body、文档链接和安装命令
- [ ] 记录发布结果和后续修复计划

## 当前已知状态（2026-12-11）

- 已提交 flow status、selftest、skills、AKShare 快照增强和 v1.0 用户文档
- `selftest --suite flow`：9/9 通过
- examples 01-04 已提供；01/03 smoke 通过，02/04 离线 run 通过
- 尚未完成：正式版本号、默认阻断真实 run 矩阵、双语 v1.0 release notes、tag
- 本地 `.env` 已为 `TRADINGAGENTS_VALIDATION_BLOCKING=1`（默认拦截开启），发版前复核未被改成 `0`
