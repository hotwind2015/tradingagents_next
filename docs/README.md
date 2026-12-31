# 项目文档索引

> 新会话或新成员从本页开始建立项目上下文。  
> 更新日期：2026-12-31

## 当前阶段

**v1.0 稳定化：发版准备（功能冻结）**

v1.0 定位为“核心分析稳定版”：冻结新分析能力，集中稳定性、测试、文档和发版；专业分析师、A 股社交情绪等进入 v1.x。

当前进展（2026-12-31）：

- **全流程分析 skill `full-run` 落地（2026-12-31）**：`skills/full-run/SKILL.md` + `scripts/full_pipeline.py`，提供 `prepare`（市场/配置/语言建议、跨语言警告、blocking 预检、HK/未知标的拒绝）与 `run`（`run` → `status` → `assess_resume` 闸门 → `validation --suggest-corrections` → 确认后 `adjust --file` → `report-finalize-triage` → `run --resume` → 最终报告与 `full_run_summary_*.json/.md`）。默认不自动修改（停在 `confirmation_required` 并输出候选文件），`--auto-apply` 仅应用无歧义调整（不含 `allow_unverified` / `manual_review`）；不直接调用 provider/LLM、不改 `.env`/`runs/`、不使用 `--allow-unverified`、不循环 resume；新增 `tests/skills/test_full_pipeline.py`（11 cases）。
- **Round 13（2026-12-29~30）10 只标的 §6.8.9 校验方向回归全部通过（10/10 passed）**：5 旧（300432、600036、000973、JPM、XOM）+ 5 新（000333、600276、KO、CAT、PFE），A 股 `zh-CN` 5 只 + 美股 `en-US` 5 只；默认阻断、0 豁免、未用 `--allow-unverified`、未手改 `runs/`；累计 125 条 rejected 全部按 AGENTS.md §6.0.1 分类处理（`model_error` 走 `adjust --file`，校验器误拒/工具缺陷登记 BUG 由实现 session 最小修复）。BUG-R13-001..021 中 20 个 `fixed_verified`，BUG-R13-009 维持 `open`（observation：`units.yaml` ratio 维度与派生无量纲，归 §6.9）；涉及 `data_refs.py`（直接引用单位/计数/方向/窗口匹配）、`derived_refs.py`（字面 0 维度中性、纯比率跨口径、`name=value` 常量）、`record_dates.py`（累计季度/中文日期/财报期标签）、`adjustments.py`（`fields` 原子多字段、清空 `formula`/`inputs`）、`report/validation.py`（`occurrence=all` leftover 按最终报告判定）、i18n 与 `tests/`。详见 [`test-reports/v1.0/round-13/README.md`](test-reports/v1.0/round-13/README.md)；修复后修复批次全量 pytest 654 passed、flow selftest 11/11、i18n 755/755 对齐。
- **§6.8.9 校验方向调整已验收通过（2026-12-29）**：`record_dates.py`（日期归一化与视图排序）、`derived_refs.py`（严格派生求值器：AST 白名单、量纲代数、期间/口径、近似输入精度、容差）、`data_refs.py`（单一入口：绑定 → 情景假设 → 派生 → 直接引用；直接引用移除 `_unit_supported()` 门禁、未知单位字面匹配、近似/阈值/方向/路径恢复 `partial`、跨维度/精度/10x 拒绝、`reason_code` 与 `suggestion_adjustment`）、i18n 双语（`validation.data_refs.*` 41→69 key，全套 754/754 对齐）、CLI/内置规则/skills（`derived-value-audit` 复用 `derived_refs.py`）、5 个分析师模板与 Reporter/PM 提示词、`flow_selftest`（11 场景）均已同步；`report_numeric_scale._collect_refs` 保持仅 `verified`，无新增报告终检阻断规则。验证资产：`docs/test-reports/v1.0/data-refs-direction/`（分类验证矩阵 A/B/C、程序层回归报告）与 44 条正反例矩阵（归档前位于 `tests/manual/data-refs-direction/counterexamples.json`，现归档于 `.planning/archive/tests-pre-normalization-20261229/`）。验收结果：BUG-DRD-001..012 全部 `fixed_verified`；44/44 反例、flow selftest 11/11、pytest 380 passed、i18n 754/754 对齐；四只全新真实 run 全部通过报告审计且 `rejected=0`（300308 `20261228_113750_b33b0a`、600392 `20261228_151509_88f7b7`、002011 `20261229_015408_dc45f9`、AAPL 英文 `20261228_131648_8365a3`）。旧 run 丢弃不做迁移。非阻断观察项（AAPL 英文报告免责声明模板硬编码中文、`走低/走高` 与英文方向词、`计算方式` 标记、300308 表格行 `元/股` 裸数字路径）记录在 `docs/test-reports/v1.0/data-refs-direction/README.md`。用户文档（`README.zh-CN.md`、`README.md`、`docs/user-guide.zh-CN.md`、`docs/configuration.zh-CN.md`、`docs/user-faq.zh-CN.md`、`docs/manual-review.zh-CN.md`）已同步校验方向说明与默认同语言报告组合。
- **tests 规范化与纳入 Git（2026-12-29）**：原 `tests/` 整体归档至 `.planning/archive/tests-pre-normalization-20261229/`（独立仓库，不入主仓库）；主仓库重建规范 pytest 测试集并通过 `.gitignore` 取消整目录忽略，详见 `AGENTS.md` §6。规范化后 `pytest -q tests` 全量 **584 passed**；全部测试文件按语义命名（无版本号/BUG 编号文件名）并有模块级中文 docstring。
- **东财数据源修复（工作区）**：`tradingagents/providers/akshare/_em_client.py`（curl_cffi 直连、缓存与节流重试）及 `kline.py` / `news.py` / `fundamentals.py` 适配；新增依赖 `curl-cffi>=0.17.1`。
- **Round 11（2026-12-23~24）NVIDIA 模型 13/13 美股 `en-US` 真实 run 全部通过**：XOM 全新重跑 `20261224_114410_784e65` 定稿、V-064 引用幻觉未复发；BUG-R11-001..003 已修复（`e5249c4` 流式传输 + `request_timeout` 默认 600s、`01cba73` `assess_resume.py` 陈旧审核摘要检查、`fc915ff` 测试报告与文档）；失败样本 `20261224_085903_cacfc4` 原样保留；详见 [`test-reports/v1.0/round-11/README.md`](test-reports/v1.0/round-11/README.md)。
- **发版后重点攻坚专项已写入路线图 §6.9（2026-12-28 用户指定）**：**校验机制重新抽象 + validation rule 框架整合**——不再在 `data_refs.py` 上零星打补丁，以“共享内核 + 子规则 + 统一仲裁”重新抽象校验机制，并评估 `data_refs` 与独立 validation rule 两种机制的整合方案（内核+规则框架统一承载 / 保留聚合器+增量规则 / 完全并入规则框架）；同时把 §6.6/§6.7/§6.8 的零散校验内容（表达归一、报告数值审核、B 方案单位分域注册表）收敛为专项输入。
- **Round 12（2026-12-25~26）九只 A 股真实 run 全部通过（9/9 `passed`）**：Qwen 批 2 只（600519、300750）、混元批 4 只（600036、601138、300432、002959）、deepseek 批 3 只（301018、000973、000908）；过程中登记并修复 BUG-R12-001~004（V-066/V-070/V-071/V-072），审计独立发现 B-01/V-067、B-02/V-068 与 D-01/V-069（部分改进）；修复与文档已提交 `4bc6c00`、`5f6c27d`、`5b81731`、`1421cc4`。九只标的独立只读报告审计终版已落盘（合计 73 项：blocking 0 / analysis 2 / text_only 15 / low 56），见 [`test-reports/v1.0/round-12/`](test-reports/v1.0/round-12/README.md) 与 [`verification/round12-report-evidence-audit.md`](test-reports/v1.0/round-12/verification/round12-report-evidence-audit.md)。
- **2026-12-26 晚间用户线下新跑 3 只仅 1 只通过（1/3）**：`002645` 通过；`300308`（`value_not_found` 涨跌幅 `-6.38%`）、`600392`（`unsupported_unit` `万手`）、`002011`（`value_not_found` “千万级订单”、`source_path_mismatch` CPI/PPI）均在分析师阶段被校验阻断。用户决定**在 v1.0 发版前调整 `data_refs` 校验重点**：直接引用证据数据时报告值与单位只要能确认与证据内容一致即接受（不再要求单位进全局注册表）；派生计算继续由程序严格校验公式/量纲/结果；使用上推荐 AKShare+A 股→中文报告、Yahoo+美股→英文报告，不推荐跨语言报告（用户文档已同步更新）。详见 [`analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md) §6.8.9。
- 真实 run 测试矩阵 Round 01–08 已完成并通过（含 `--lang en-US`、交叉语言、V-005 逐项人工确认豁免、i18n 输出一致性复查和 XOM 新标的），0 open bug；HK/Yahoo 数据缺口记为 known limitation（`unsupported`）；详见 [`test-reports/v1.0/README.md`](test-reports/v1.0/README.md)。
- Round 09（ORCL 提示词数值规则加固效果验证）因网络中断（Connection error）停止，不属于程序 bug；用户 2026-12-19 决定放弃本次 run（不续跑、不标记通过），run `20261218_084016_af7fa7` 保留供复盘；Round 01–08 已通过，发版门禁不受影响。
- Round 10（followup5 V-011/V-012 + followup6 V-006/V-014 合并测试）阶段 A 离线复核与阶段 B AMZN `en-US` 真实 run 均通过，0 程序 bug；详见 [`test-reports/v1.0/round-10/README.md`](test-reports/v1.0/round-10/README.md)。
- 文档一致性审计、双语 `1.0.0` 正式发版说明（[`release-notes/1.0.0.md`](release-notes/1.0.0.md) / [`1.0.0.zh-CN.md`](release-notes/1.0.0.zh-CN.md)）和 [`release-notes/README.md`](release-notes/README.md) 索引已落盘；`v1.0.0` tag 与 GitHub Release 已于 2026-12-31 发布。
- i18n 输出一致性审计见 [`i18n-output-audit.zh-CN.md`](i18n-output-audit.zh-CN.md)。
- 12-22 真实 run 暴露的校验误报 V-043（`report_numeric_scale` 千分位/股价/阈值引用误报阻断 finalize）与 V-044（多日 `low=4.41` 重复观察 quote 被误判派生值）已修复并提交 `4e21e2d`；针对“几乎每个标的都遇单位问题”的反思、三方案比较（倾向 B：共享核心 + 中英文语言层）、降级校验不利影响及 B 的细化清单作为历史记录保留在 [`analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md) §6.8；其中“发版前不改相关代码”已被 §6.8.9 替代（v1.0 发版前直接引用不再要求单位注册表），B 方案与单位分域配置归入 §6.9 发版后专项。

推进顺序：

1. **v1.0 发版前校验调整（§6.8.9）已完成**：设计实现、反例矩阵、四只全新真实 run 报告审计与用户文档更新均已通过（2026-12-29）；Round 13 十只回归 10/10 passed（2026-12-30）
2. **v1.0 正式发版收尾**：已完成（2026-12-31，`v1.0.0` tag 与 GitHub Release 已发布）
3. **发版后首个重点攻坚专项（§6.9）**：校验机制重新抽象 + validation rule 框架整合——共享内核（日期/单位量纲/数值匹配/公式求值/锚点/路径解析）+ 子规则（binding/direct/derived/report_*/领域口径）+ 统一仲裁（同一 ref 单一主判定、同一 failure 单一 owner、冲突检测告警、集中配置），并评估 `data_refs` 聚合器与独立规则框架两种机制的整合方案；B 方案单位分域注册表（§6.8.8）与报告数值审核（§6.7）作为该专项的子系统/文本侧子项接入
4. 真实样本扩展：每轮增加不同行业/市场的标的；metric-aware 匹配作为候选方案记录、暂不排期（详见 [`analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md) §6.6）
5. 流程平台化收尾：流程状态、离线回归、skills、ralphflow 工作流（v1.0 已稳定）
6. AKShare 核心对齐：快照估值/公司身份已完成；限流、缓存、备用源后续专项
7. v1.0 稳定化：默认阻断策略、真实 run 验证、双语文档和 release notes

当前优先级：v1.0 发版准备收尾。§6.8.9 校验方向调整与 Round 13（10 只，5 旧 + 5 新，A 股 `zh-CN` + 美股 `en-US`，10/10 passed，BUG-R13 20 fixed_verified / 1 open observation）已于 2026-12-30 完成并提交；全流程分析 skill `full-run`（`skills/full-run/`，编排 `run`/`validation`/`adjust`/`assess_resume`/`report-finalize-triage`，默认确认门禁 + `--auto-apply` 仅应用无歧义修订）已于 2026-12-31 落地；`v1.0.0` tag 与 GitHub Release 已于 2026-12-31 发布。validation 规则只按真实 run 暴露的表达差异小幅迭代（新启发式先 warning，连续多轮无误报后再考虑阻断），不新增专业分析师。辩论属于**可复用的分析方法**（`tradingagents/roles/debate.py`），新增辩论式角色应复用它，不要复制实现。RM 多轮辩论、Risk 三方辩论与 PM 编排（`sequential / parallel / auto`）已稳定；README、user-guide、FAQ 和 configuration 已加入模型选择建议（含中英文报告语言匹配）与已知数值稳定性较弱的模型提醒。v1.0 范围冻结：`units.yaml` 保持内置配置，不暴露用户/插件覆盖；规则 options 和 profile 路由留到 v1.x/T3。v1.x 已记录独立优化方向：报告非结构化数值审核（§6.7）并入发版后首个重点攻坚专项——校验机制重构与 validation rule 框架整合（§6.9：共享内核 + 子规则 + 统一仲裁，并评估两种机制整合）。

## 推荐阅读顺序

使用项目：

1. [`../README.zh-CN.md`](../README.zh-CN.md)：安装和快速开始
2. [`user-guide.zh-CN.md`](user-guide.zh-CN.md)：完整使用流程
3. [`manual-review.zh-CN.md`](manual-review.zh-CN.md)：人工审核与修正
4. [`configuration.zh-CN.md`](configuration.zh-CN.md)：常用配置调整
5. [`user-faq.zh-CN.md`](user-faq.zh-CN.md)：常见问题
6. [`skills.zh-CN.md`](skills.zh-CN.md)：Agent 环境中的 skills

开发或维护项目：

1. [`AGENTS.md`](../AGENTS.md)：开发规范、提交要求、PM/角色/证据/LLM 边界
2. 本页：文档索引和当前阶段
3. [`flow-architecture.zh-CN.md`](flow-architecture.zh-CN.md)：端到端流程、状态、缓存、resume、校验门禁和失败重试
4. [`analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md)：分析能力演进路线图
5. [`plugin-development.zh-CN.md`](plugin-development.zh-CN.md)：provider、role、LLM、模板开发
6. [`validation-guide.zh-CN.md`](validation-guide.zh-CN.md)：校验失败后的定位、修正与恢复指南
7. [`release-checklist.zh-CN.md`](release-checklist.zh-CN.md)：v1.0 发版前质量、文档、示例和发布检查
8. [`test-reports/v1.0/README.md`](test-reports/v1.0/README.md)：v1.0 真实 run 测试轮次、bug 状态和已知限制
9. [`release-notes/README.md`](release-notes/README.md)：发版说明版本索引（含 `1.0.0` 双语正式发版说明）

英文文档：

- [`plugin-development.md`](plugin-development.md)
- [`../README.md`](../README.md)

## 文档清单

| 文档 | 用途 | 何时阅读 |
|---|---|---|
| [`user-guide.zh-CN.md`](user-guide.zh-CN.md) | 安装、运行、产物、人工审核概览、resume、status | 首次使用或日常分析时 |
| [`manual-review.zh-CN.md`](manual-review.zh-CN.md) | 人工审核与修正的逐步说明、示例和安全规则 | 出现 rejected、定稿失败或需要 adjust 时 |
| [`configuration.zh-CN.md`](configuration.zh-CN.md) | 模型、数据源、语言、编排、辩论、校验等常用配置 | 调整运行配置时 |
| [`user-faq.zh-CN.md`](user-faq.zh-CN.md) | 常见场景 Q/A | 遇到运行、数据、校验或报告问题时 |
| [`skills.zh-CN.md`](skills.zh-CN.md) | Agent 环境中的 skills 使用与边界 | 使用 flow-verify / run-audit / validation-triage / derived-value-audit / report-finalize-triage / session-bridge / full-run 时 |
| [`test-reports/README.md`](test-reports/README.md) | 测试模式、环境记录、bug 报告、handoff 和发版测试证据 | 组织发版前真实 run 测试时 |
| [`test-reports/v1.0/README.md`](test-reports/v1.0/README.md) | v1.0 真实 run 测试轮次汇总、bug 和已知限制 | 发版核验或复核 release notes 依据时 |
| [`i18n-output-audit.zh-CN.md`](i18n-output-audit.zh-CN.md) | v1.0 多语言输出一致性（i18n）审计记录 | 核对 CLI/日志/异常文案 i18n 覆盖时 |
| [`../examples/README.md`](../examples/README.md) | 可运行的 provider/role/validation rule/完整团队示例 | 学习插件开发或验证示例时 |
| [`flow-architecture.zh-CN.md`](flow-architecture.zh-CN.md) | 端到端流程、run 状态、缓存、resume、校验门禁和失败重试 | 修改 run/resume/PM workflow 或设计自动化测试前 |
| [`analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md) | PM 编排、Researcher 辩论、专业分析师扩展与校验机制的长期路线（含 §6.9 发版后校验机制重构/规则框架整合专项） | 开始分析/编排/校验相关任务前 |
| [`plugin-development.zh-CN.md`](plugin-development.zh-CN.md) | provider / role / LLM 插件开发，YAML 提示词和 review 模板 | 新增或修改插件时 |
| [`plugin-development.md`](plugin-development.md) | 插件开发英文版 | 英文读者或对外文档维护时 |
| [`validation-guide.zh-CN.md`](validation-guide.zh-CN.md) | 校验失败时的定位、raw 证据排查、adjust/resume 流程 | 出现 validation rejected 或需要理解 suggestions.json 时 |
| [`release-checklist.zh-CN.md`](release-checklist.zh-CN.md) | v1.0 发版前质量、文档、示例和发布检查 | 准备正式发版时 |
| [`release-notes/README.md`](release-notes/README.md) | 发版说明版本索引 | 查看各版本发版说明时 |
| [`release-notes/1.0.0.zh-CN.md`](release-notes/1.0.0.zh-CN.md) | v1.0.0 正式发版说明（中文） | 查看 v1.0 变更与迁移说明时 |
| [`long-report-contingency.zh-CN.md`](long-report-contingency.zh-CN.md) | 长报告输出截断的当前策略和后续章节生成预案 | 报告变长或出现 finish_reason=length 时 |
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
- 只读 run 流程状态命令 `tradingagents status`（阶段、角色、审核、失败点和下一步）
- 离线流程回归命令 `tradingagents selftest --suite flow`（Markdown/JSON 报告）
- 项目级 Agent skills：`skills/flow-verify`、`skills/run-audit`、`skills/validation-triage`、`skills/derived-value-audit`、`skills/report-finalize-triage`、`skills/session-bridge`、`skills/full-run`（见 [`../skills/README.md`](../skills/README.md)）
- PM 分析师编排配置 `sequential / parallel / auto`，支持 `max_parallel` 和依赖控制
- 只读编排计划命令 `tradingagents plan`
- 下游角色按 `evidence_access` 自动继承上游引用链，并在有界范围内只读核验
- Research Manager 多轮多空辩论（默认 2 轮，Bull/Bear 独立生成 + rebuttal + Judge 综合，transcript 落盘）
- Risk Manager 三方风险辩论（aggressive / conservative / neutral 独立生成 + Judge 综合，`outputs/risk_debate.json`）
- 统一的辩论式分析执行模块 `tradingagents/roles/debate.py`，新增辩论式角色复用
- 报告审核质量闸门：PM 审核 + 结构化补丁 + 字面替换 + 最终确定性校验
- 报告审核兼容摘要 `outputs/report_review.json` 与不可变审核历史 `report/attempts/<NNN>/`
- 校验失败 -> validation -> adjust -> resume 的修正闭环
- `data_refs` 新校验方向（§6.8.9）：直接引用按证据内容与单位一致接受、派生计算严格复算（`derived_refs.py`），`partial` 来源明确且不阻断，跨维度/10x/精度造假/派生错误仍阻断
- V-005 逐项人工确认豁免（`confirmed: true` + `allow_unverified: true`，仅作用于对应 `data_refs`，状态 `partial`，`unknown_evidence` 不可豁免）
- 最终报告默认追加由代码生成的“附：报告修订记录”表格（`report/adjustment_log.md` 与 `report_review.json.adjustment_log` 同步）
- 默认同语言报告组合：AKShare + A 股 → 中文报告（`zh-CN`）；Yahoo/yfinance + FRED 美股 → 英文报告（`--lang en-US`）；不推荐跨语言报告
- 报告关键证据类型的 canonical payload 归一化（kline、indicators、snapshot、news、macro）
- 有界工具循环使用 `trim_messages` 裁剪历史、确定性截断过大工具结果，并支持 provider 级 TPM 限流
- CLI/日志/异常用户可见文案 i18n（`zh-CN` / `en-US` key 对齐，见 [`i18n-output-audit.zh-CN.md`](i18n-output-audit.zh-CN.md)）

## 报告审核质量闸门

最终报告不会直接采用 Reporter 草稿，而是经过 PM 审核和确定性校验后才允许发布：

```text
Reporter 草稿
  -> PM 审核（问题清单、章节补丁、字面替换）
  -> 平台按范围应用补丁与替换
  -> 确定性校验（引用、章节、禁用词、披露项）
  -> 高风险问题是否真正解决
  -> 通过则落盘，否则保留审计记录并失败
```

字面替换用于精确修正错误数字、证据 ID 或名称，支持 `section / context / report` 三种范围，并可要求 `expected_occurrences`：

- `section`：只替换指定章节，适合定位明确的局部错误
- `context`：要求前后文同时匹配，避免同一字面量被误替换
- `report`：全文替换，必须声明预期出现次数，防止漏改或误改

平台会验证替换次数、替换后是否残留旧值，以及高风险审核问题是否被补丁或替换覆盖。即使最终校验失败，也会保留审核记录。

审核问题会区分影响范围：

- `text_only`：单纯抄错、引用 ID 或名称错误，不影响分析结论，允许确定性替换
- `analysis`：错误数据可能改变或已经影响分析结论、风险评估或情景设定，第一阶段会直接失败并提示用户决定是否重新分析，不自动重跑

每次审核尝试都保存在 `report/attempts/<NNN>/`：

```text
report/
  attempts/
    001/
      draft.md
      review.json
      final.md        # 通过时存在
    002/
      ...
  review_history.json
```

`outputs/report_review.json` 仅作为兼容入口，保存最新审核摘要和 `history_path`；不可变历史在 `report/attempts/` 中，因此后续重新生成报告不会覆盖之前的审核痕迹。

## 结构化数据引用与人工修正

分析师在文字结论之外输出 `data_refs`，把关键数值、单位、期间、口径和 evidence ID 绑定在一起：

```json
{
  "ref_id": "fund-001",
  "metric": "归属于母公司股东的净利润",
  "value": 6.45,
  "unit": "亿元",
  "period": "2026Q3",
  "basis": "attributable",
  "evidence_ids": ["ev-0004"],
  "quote": "归母净利润 644,782,963.88"
}
```

平台会对 `data_refs` 做确定性校验，结果写入角色输出的 `data_ref_validation`：

- `verified`：直接引用精确匹配（按证据内容与单位一致接受，不查全局单位注册表；同维度已注册单位可等价换算）或派生计算严格求值通过
- `partial`：近似/阈值/量级锚点、方向词推断符号、证据全文兜底、`source_path` 视图内唯一恢复、情景假设、近似输入派生或人工确认豁免；不阻断下游
- `rejected`：绑定失败、跨维度/10x/精度造假/路径或口径冲突，或派生公式/输入/量纲/期间/结果错误（`derived_unverified` + `reason_code`）
- `exempted`：V-005 逐项人工确认豁免的项（角色状态为 `partial`，不冒充 `verified`）
- `missing`：角色没有输出 `data_refs`

直接引用的匹配顺序为：逐字/映射 `quote` → `source_path`（含字符串字段检索）→ 证据全文兜底（`partial`）→ 近似/阈值/方向锚点 → 跨维度/10x/精度拒绝。派生值由 `tradingagents/evidence/derived_refs.py` 严格复算（四则算式、输入 `ref_id`、量纲代数、期间/口径、近似输入精度与容差）。

需要人工修正时使用：

```bash
tradingagents adjust --run-id <run_id> --role fundamentals_analyst \
  --ref-id fund-001 --field value --new-value 6.45 \
  --reason "归母净利润应为 6.45 亿" --evidence-id ev-0004
```

修正不会覆盖原始输出，而是追加 `manual_adjustments` 审计记录；默认要求修正值重新通过证据校验，修正后会删除下游角色缓存，避免继续使用旧结论。

文本字段也可以用同一个命令修正：

```bash
tradingagents adjust --run-id <run_id> --role news_analyst \
  --field narrative --old-text "1832.3" --new-value "183.23" \
  --reason "证据为 183.23 亿元"
```

Reporter 草稿也可以修正：

```bash
tradingagents adjust --run-id <run_id> --role report_generator \
  --field draft_report --old-text "252.8" --new-value "25.28" \
  --reason "证据为 25.28 亿元"
```

`data_ref_validation.downstream_allowed=false` 时，非基础分析师角色会停止执行，必须先修复上游事实或叙述再继续。

支持用 JSON 文件一次提交多条修正：

```json
{
  "adjustments": [
    {
      "role": "news_analyst",
      "ref_id": "dr-001",
      "field": "value",
      "new_value": "183.23",
      "reason": "证据为 183.23 亿元",
      "evidence_ids": ["ev-0028"]
    },
    {
      "role": "news_analyst",
      "field": "narrative",
      "old_text": "1832.3",
      "new_value": "183.23",
      "reason": "修正 10x 错误"
    }
  ]
}
```

```bash
tradingagents adjust --run-id <run_id> --file corrections.json
```

文件模式和 CLI 模式都会追加 `manual_adjustments`，其中 `source` 记录为 `cli` 或 `file`，`source_file` 记录文件路径。

## 查看校验结果与生成修正建议

`tradingagents validation` 可以汇总一次 run 的所有 `data_refs` 和规则校验结果：

```bash
tradingagents validation --run-id <run_id>
tradingagents validation --run-id <run_id> --role news_analyst
tradingagents validation --run-id <run_id> --format json
```

可以直接生成修正建议：

```bash
tradingagents validation --run-id <run_id> \
  --suggest-corrections suggestions.json
```

建议文件包含：

- `adjustments`：可以自动修正的项，例如 10x 数值错误、带 `suggestion_adjustment` 的派生重算结果
- `manual_review`：需要人工判断的项，例如无唯一解的派生失败、多个候选值、正文与证据的近似/量级差异

`manual_review` 项默认带有空白的 `field`、`new_value`、`reason`，以及 `required_fields`、`recommended_field`、`alternative_fields` 提示。例如派生值缺公式时：

```json
{
  "recommended_field": "formula",
  "alternative_fields": ["source_path"]
}
```

`recommended_field` 只是建议，最终仍要填写具体的 `field`、`new_value`、`reason`。人工确认时补成类似：

```json
{
  "role": "sentiment_analyst",
  "ref_id": "DR-02",
  "confirmed": true,
  "field": "value",
  "new_value": "1.0",
  "reason": "回购上限 1 亿元",
  "evidence_ids": ["ev-0028"]
}
```

`adjust --file` 只会执行 `confirmed: true` 的 `manual_review` 项。

数值校验按基础单位比较：`17.3 亿元` 和 `1,730,000,000 RMB` 是等价表达，都会被接受；`17.3 RMB` 不等价，会被拒绝。希望保留 `17.30亿元` 这种表达时，可以在同一条修正里同时写 `new_value: 17.3` 和 `new_unit: "亿元"`：

```json
{
  "role": "news_analyst",
  "ref_id": "DR003",
  "confirmed": true,
  "field": "value",
  "new_value": 17.3,
  "new_unit": "亿元",
  "reason": "17.30亿元，保留亿元表达"
}
```

`adjust --file` 会一次性应用并校验。

`adjustments` 可以直接作为 `tradingagents adjust --file` 的输入，用户可以先检查、修改，再执行。

## 校验不通过时的处理流程

校验不通过时，当前 run 会停止，不会带着 rejected 数据继续下游。推荐的应用流程是：

```text
tradingagents run
  -> 分析师输出 data_refs
  -> data_refs / 规则校验
  -> 通过：继续 Research Manager -> Trader -> Risk -> Reporter -> PM
  -> rejected / blocking：停止当前 run
        |
        +-> tradingagents validation --run-id <run_id>
        |     查看具体矛盾点：报告值、证据值、quote、failure_kind
        |
        +-> tradingagents validation --run-id <run_id> \
        |      --suggest-corrections suggestions.json
        |     生成可自动修正项和人工判断项
        |
        +-> 用户检查 / 修改 suggestions.json
        |
        +-> tradingagents adjust --run-id <run_id> --file suggestions.json
        |     追加 manual_adjustments，重新校验，清理下游缓存
        |
        +-> tradingagents run --resume <run_id> [--config <同原 run>]
              从受影响角色之后继续；标的自动使用原 run 记录
```

几个关键点：

- `validation` 是只读命令，不会修改 run 数据
- `adjust` 不覆盖原始角色输出，只追加可审计的 `manual_adjustments`
- `suggestions.json` 包含 `adjustments` 和 `manual_review` 两部分；只应用 `adjustments` 可能仍然会被阻断，`manual_review` 也需要用户确认并处理（改值、改单位、补 `formula`，或明确接受风险）
- `manual_review` 项默认 `confirmed: false`；用户确认后改为 `confirmed: true`，并补上具体 `field`、`new_value`、`reason`，`adjust --file` 就会按人工确认的结果执行
- `--resume` 与 `--ticker` 互斥；续跑会自动从 `evidence_manifest.json` 读取原标的，避免文件名和报告内容不一致
- 修正后下游缓存会失效，`--resume` 会重新执行受影响角色及后续流程
- 分析师阶段和 Reporter/报告阶段都使用同一套“校验 -> 修正 -> resume”闭环
- 每次修正、每次报告审核 attempt 都会落盘，便于复盘

## 校验规则框架

确定性校验已经抽成可动态加载的规则。规则可以放在：

```text
config/validation_rules/
plugins/validation_rules/
```

支持 YAML 声明式规则和 Python 自定义规则。每条规则都有 `enabled` 开关，并声明作用域：

- `stage`：`analyst_output` / `report_draft` / `report_final`
- `roles`：角色 ID 列表或 `["*"]`
- `evidence_types`：限定证据类型
- `fields`：限定输出字段
- `severity` / `blocking`：问题级别和是否阻断下游
- `priority`：执行顺序

执行顺序固定为：

1. `priority` 升序
2. 同一 priority 按 `rule_id` 字母序

规则冲突暂不自动消解，需要按 scope、enabled 或 severity 逐案处理。当前内置的 `data_refs` 规则是规则框架的第一个基础规则；`config/validation_rules/` 预置了 `news_fund_flow_scale`、`profit_attribution`、`period_label`、`narrative_amount_scale` 和 `report_numeric_scale`，其中 `narrative_amount_scale` 检查下游分析文本中的 10x 金额错误，`report_numeric_scale` 在 finalize 阶段检查报告中的 10x 数值错误（已支持单位归一与同指标多日聚合 10x 检查）。

本地调试新分析能力时，可以设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`（环境变量或 `.env`）进入"仅校验不拦截"模式：规则照常执行并记录 issues，但不阻断下游。该开关同时影响 PM 审核的 `unresolved high-severity`、`impact=analysis` 门禁，以及 `finalize_report()` 的最终校验错误（引用、章节、禁用词、披露项、字面替换未生效）；被抑制项记录在 `report_review.json` 的 `validation.suppressed` / `validation.suppressed_errors`，详见 [`validation-guide.zh-CN.md`](validation-guide.zh-CN.md) §10.1。

## 编排亮点：生产/消费契约驱动

分析师通过 `produces` / `consumes` 声明数据契约，PM 只依赖这些契约推导拓扑层级，不在编排配置里重复维护依赖关系。`auto` 模式按层级分批并行，`parallel` 模式按 ready 集合动态调度，`sequential` 保持完全兼容。

运行前可以用只读命令查看实际编排，例如：

```bash
tradingagents plan --config config/default.yaml
```

输出会列出首批可执行角色、依赖层级和每个角色的上游依赖；运行日志和 `outputs/orchestration_plan.json` 使用同一份计划，避免“配置里看不出来”的问题。

## 已知延后项

与 [`analysis-roadmap.zh-CN.md`](analysis-roadmap.zh-CN.md) §6.6/§6.7/§8 和 [`test-reports/v1.0/README.md`](test-reports/v1.0/README.md) 已知限制保持一致：

- 港股（HK/Yahoo）数据缺口：v1.0 标记为 `unsupported` / 已知限制，运行时提前中止留到 v1.x
- `narrative_amount_scale` 仍为启发式 warning（非阻断、`requires_confirmation=true`），只识别中文 `亿元/亿`，英文 narrative 需人工抽查
- `data_refs.value` 合同要求单个数字；原生区间 schema（`value_max`）未实现，区间/文本由提示词和 output_repair 约束
- `data_refs` 校验方向已按 §6.8.9 切换：直接引用按证据内容与单位一致接受（不查全局单位注册表），派生计算由程序严格校验公式/量纲/期间/口径/结果（`derived_refs.py`，失败 `derived_unverified` + `reason_code`）
- 跨语言报告（如 A 股英文报告）单位/量词转换不可穷举，使用上不推荐；默认推荐 AKShare+A 股→中文报告、Yahoo+美股→英文报告（用户文档已更新）
- 报告非结构化数值审核（报告数字抽取、两级对账与反例回归）为 v1.x 专项（§6.7），并入发版后校验机制重构与规则框架整合专项（§6.9）作为报告文本侧子项
- **发版后重点攻坚专项（§6.9）**：校验机制重新抽象为“共享内核 + 子规则 + 统一仲裁”，并评估 `data_refs` 聚合器与 validation rule 框架两种机制的整合；v1.0 发版前不实施
- metric-aware 金额匹配作为候选方案记录、暂不排期（§6.6）
- AKShare 东方财富接口限流、缓存和备用源策略：已实现进程级 TTL 缓存与限流/网络失败冷却；备用源与跨进程退避仍待办
- A 股新闻、政策、行业和社交情绪数据覆盖
- 固定报告头部格式（暂不强制）
- 更多专业分析师及其数据 provider
- 慢速 provider 默认 `models.deep.request_timeout` 为 600s，可用 `--set` 覆盖

## 维护约定

- 阶段目标、优先级或长期架构决策变化时，同步更新本页和 `analysis-roadmap.zh-CN.md`
- 新增长期文档时，在本页“文档清单”中登记
- `AGENTS.md` 的“项目阶段与必读入口”应始终指向本页和路线图
- 阶段完成后，在本页更新“当前阶段”和“当前已稳定能力”
