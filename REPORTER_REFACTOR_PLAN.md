# Reporter 重构计划与复盘记录

## 问题与目标

将报告生成从 PM 内部移至 ReportRole (LangGraph 节点)，实现：
- PM 纯决策者，不生成报告
- ReportRole 作为 LangGraph 节点，消费 PM 决策 + 分析师输出 + 证据
- EvidenceIndexer 自动推导 schema，Tools 提供字段级访问
- ReportSpec 定义章节，支持 required_roles 动态包含
- Orchestrator 只跑 Analysts → PM，Reporter 由 PM 内部触发或独立节点
- 所有旧 reporter/processor 代码删除

---

## 核心架构决策

| 决策点 | 方案 | 说明 |
|--------|------|------|
| Evidence 语义三层模型 | Provider 基础描述 + Analyst 配置注入 + 运行时融合 | 分层解耦 |
| 配置组织 | 主配置引用 + 约定路径 `configs/analysts/{role_id}_enrichment.yaml` + aliases 多 Provider 映射 | 文件不存在静默跳过 |
| LLM 偷懒应对 | `tool_rounds` + `max_tool_rounds=8` + `WRAP_UP` 强制收尾 |  |
| 强制串行工具调用 | 每轮仅执行 1 个 tool_call，修剪 `response.tool_calls` |  |
| 阶段化强制推进 | 4 阶段强制顺序 + 最小工具调用要求 + 动态指引注入 |  |
| SafeToolNode | 捕获工具异常回填错误让 LLM 重试 |  |
| ReportRole 注册 | 作为独立角色注册在 `pyproject.toml` |  |

---

## 已完成工作 (按时间序)

### Phase 1: 基础设施 ✅
- [x] RPM 限流器 (`tradingagents/llm/rate_limiter.py` + `openai_client.py` 集成)
- [x] `LangGraphReportGenerator` 重写：单节点 + tool_rounds + WRAP_UP + SafeToolNode + 强制串行 + 阶段化引导
- [x] `ReportGenerator` 角色新建 (`tradingagents/roles/report_generator.py`)，注册 `pyproject.toml`
- [x] Orchestrator 支持 `report_generator` 节点，DAG 包含 Reporter 节点
- [x] Recipe `TeamSpec` 新增 `report_generator` 字段
- [x] PM 瘦身：删 `_run_reporter_graph` 等报表代码，`analyze()` 只返回决策数据
- [x] `SafeToolNode` 错误兜底，`WRAP_UP` 强制收尾
- [x] `_build_phase_guidance` 4 阶段强制顺序 + 最小工具调用要求 + 动态指引
- [x] 工具调用记忆防重复 + 强制串行执行
- [x] 单分析师测试 `test_quick_report.yaml` 跑通，生成 7.9KB 报告
- [x] 7 分析师完整测试 `single_reporter_test.yaml` 跑通
- [x] 独立测试 `tests/reporter_prototype/test_llm_driven_report.py` 通过

### Phase 2: 结构性修复 ✅ (基于外部专家复盘建议)
- [x] State 定义加 `add_messages` reducer
- [x] `should_continue` 强制切断 (轮次耗尽 → END)
- [x] 批量工具调用支持 (保留所有非重复 tool_calls)
- [x] `_count_evidence_reads` 缩进修复
- [x] `get_analyst_output` 兼容 `role` / `role_id` 双参数
- [x] 详细日志：`[PHASE]` `[WRAP_UP]` `[REPORT]` `was_truncated`

### Phase 3: 验证通过 ✅
- [x] `--resume` 复用缓存跑通 ReportGenerator (20261201_050244_0f838a)
- [x] 生成完整中文报告 (MD/HTML，~11KB/8KB)
- [x] 报告包含：执行摘要、技术面、基本面、情绪面、宏观、风险、催化剂
- [x] 所有关键数据标注证据 ID `[ev-XXXX]`
- [x] 引用分析师观点：`news_analyst`、`research_manager`、`risk_manager`、`sentiment_analyst`

---

## 关键文件变更清单

| 文件 | 变更类型 | 说明 |
|------|----------|------|
| `tradingagents/llm/rate_limiter.py` | 新建 | RPM 限流器 |
| `tradingagents/llm/openai_client.py` | 修改 | 集成限流 + 指数退避 |
| `tradingagents/report/langgraph_generator.py` | 重写 | 核心生成器 |
| `tradingagents/roles/report_generator.py` | 新建 | ReportRole |
| `tradingagents/run/orchestrator.py` | 修改 | 支持 report_generator 节点 |
| `tradingagents/models/recipe.py` | 修改 | TeamSpec 新增 report_generator |
| `tradingagents/models/graph.py` | 修改 | NodeIR.kind 新增 report_generator |
| `tradingagents/evidence/context/tools.py` | 修改 | get_analyst_output 双参数兼容 |
| `tradingagents/roles/project_manager.py` | 修改 | 删内部报表生成 |
| `pyproject.toml` | 修改 | 注册 report_generator |
| `templates/report_generator.j2` | 新建 | 占位模板 |

---

## 测试验证记录

| 测试 | 状态 | 产出 |
|------|------|------|
| `test_quick_report.yaml` (单分析师) | ✅ | 7.9KB 报告 |
| `single_reporter_test.yaml` (7分析师 + PM) | ✅ | 完整链路 |
| `--resume 20261201_050244_0f838a` | ✅ | 11KB MD + 8KB HTML |
| `tests/reporter_prototype/test_llm_driven_report.py` | ✅ | 独立单测 |

---

## 当前瓶颈与后续计划

### Phase 3: Analyst Enrichment 配置落地 (进行中)
- [ ] 实现 `configs/analysts/{role_id}_enrichment.yaml` 约定路径加载 + aliases 映射
- [ ] 改 `yfinance_kline` Provider 加 `description` + `field_descriptions` 样板
- [ ] 补充 7 个 Analyst 的 enrichment 配置文件
- [ ] 实现 `AnalystOutput` 结构化输出 (`summary` + `key_findings` + `Finding` model)

### Phase 4: 全量 Provider + Analyst 结构化输出
- [ ] 全部 Provider 补充 schema 描述
- [ ] 7 个 Analyst 输出结构化 (summary + key_findings)
- [ ] 端到端全流程不带 `--resume` 验证

### 优化项
- [ ] 调整 `DEFAULT_MAX_TOOL_ROUNDS` (当前 8，观察实际轮次)
- [ ] 优化阶段推进阈值 (`analyst_count >= 2` 等)
- [ ] NVIDIA 模型过度思考倾向的 prompt 调优
- [ ] 结构化日志替代 `print` (可选)

---

## 关键命令

```bash
# 单分析师快速测试
.venv/Scripts/python.exe -m tradingagents.cli.main run --config tests/report_configs/test_quick_report.yaml --ticker AAPL

# 7分析师完整测试 (带 resume 复用缓存)
.venv/Scripts/python.exe -m tradingagents.cli.main run --config tests/report_configs/single_reporter_test.yaml --ticker AAPL --resume 20261201_050244_0f838a

# 全流程端到端
.venv/Scripts/python.exe -m tradingagents.cli.main run --config tests/report_configs/single_reporter_test.yaml --ticker AAPL

# 独立原型测试
.venv/Scripts/python.exe tests/reporter_prototype/test_llm_driven_report.py
```

---

## 经验总结

> **长耗时先沿调用链看日志，区分前置角色耗时、工具轮次和模型请求次数；循环上限要在路由和执行逻辑里强制落实，不能只靠提示词要求模型停下来。**

核心修复点：
1. **State reducer** - 消息历史正确累积
2. **强制切断** - 路由层面终止，非靠提示词
3. **批量工具** - 一轮可发多个独立只读工具
4. **阶段计数修复** - 证据计数逻辑缩进错误导致提前推进
5. **日志可观测** - `[PHASE]`/`[WRAP_UP]`/`[REPORT]` 三类日志定位瓶颈