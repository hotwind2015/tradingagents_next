# 项目文档索引

> 新会话或新成员从本页开始建立项目上下文。  
> 更新日期：2026-12-07

## 当前阶段

**阶段二：Research Manager 多空辩论**

推进顺序：

1. Research Manager 多空辩论：完成 2 轮 rebuttal，保留 3 轮配置能力
2. Risk Manager 风险辩论：aggressive / conservative / neutral 独立调用 + judge
3. 专业分析师扩展（估值、行业/竞争格局、政策/监管等）

当前优先级：先完成 Research Manager 多轮辩论并验证，再把同一套辩论与引用约束复用到 Risk Manager；两者都坚持客观分析，不输出交易建议。PM 编排已支持 `sequential / parallel / auto`，默认保持 `sequential`。

## 推荐阅读顺序

1. [`AGENTS.md`](../AGENTS.md)：开发规范、提交要求、PM/角色/证据/LLM 边界
2. 本页：文档索引和当前阶段
3. [`analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md)：分析能力演进路线图
4. [`plugin-development.zh-CN.md`](plugin-development.zh-CN.md)：provider、role、LLM、模板开发
5. [`../README.zh-CN.md`](../README.zh-CN.md)：安装、运行、配置和产物说明

英文文档：

- [`plugin-development.md`](plugin-development.md)
- [`../README.md`](../README.md)

## 文档清单

| 文档 | 用途 | 何时阅读 |
|---|---|---|
| [`analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md) | PM 编排、Researcher 辩论、专业分析师扩展的长期路线 | 开始分析/编排相关任务前 |
| [`plugin-development.zh-CN.md`](plugin-development.zh-CN.md) | provider / role / LLM 插件开发，YAML 提示词和 review 模板 | 新增或修改插件时 |
| [`plugin-development.md`](plugin-development.md) | 插件开发英文版 | 英文读者或对外文档维护时 |
| [`../README.zh-CN.md`](../README.zh-CN.md) | 项目安装、运行、配置、产物 | 首次运行或配置变更时 |
| [`../AGENTS.md`](../AGENTS.md) | Agent 开发规范和架构边界 | 所有代码修改前 |

## 当前已稳定能力

- PM 审核与 finalize 工作流
- YAML + Jinja2 分析师提示词
- Reporter 草稿 + PM 审核 + 确定性校验
- 引用格式兼容和免责声明校验
- 美股与 A 股配置分离
- A 股 AKShare 预置配置
- run-local 证据索引、批量取证和读取覆盖检查
- 分析师数据反馈聚合（`outputs/data_feedback.json`）与跨 run 汇总命令 `tradingagents feedback`
- PM 分析师编排配置 `sequential / parallel / auto`，支持 `max_parallel` 和依赖控制
- 只读编排计划命令 `tradingagents plan`
- 下游角色按 `evidence_access` 自动继承上游引用链，并在有界范围内只读核验
- Research Manager 最小多空辩论（Bull/Bear 独立生成 + Judge 综合，transcript 落盘）

## 编排亮点：生产/消费契约驱动

分析师通过 `produces` / `consumes` 声明数据契约，PM 只依赖这些契约推导拓扑层级，不在编排配置里重复维护依赖关系。`auto` 模式按层级分批并行，`parallel` 模式按 ready 集合动态调度，`sequential` 保持完全兼容。

运行前可以用只读命令查看实际编排，例如：

```bash
tradingagents plan --config config/default.yaml
```

输出会列出首批可执行角色、依赖层级和每个角色的上游依赖；运行日志和 `outputs/orchestration_plan.json` 使用同一份计划，避免“配置里看不出来”的问题。

## 已知延后项

- AKShare 东方财富接口限流、缓存和备用源策略
- A 股新闻、政策、行业和社交情绪数据覆盖
- 固定报告头部格式（暂不强制）
- 更多专业分析师及其数据 provider

## 维护约定

- 阶段目标、优先级或长期架构决策变化时，同步更新本页和 `analysis-roadmap.zh-CN.md`
- 新增长期文档时，在本页“文档清单”中登记
- `AGENTS.md` 的“项目阶段与必读入口”应始终指向本页和路线图
- 阶段完成后，在本页更新“当前阶段”和“当前已稳定能力”
