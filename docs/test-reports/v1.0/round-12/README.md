# v1.0 Round 12 测试报告：Qwen 模型 A 股 `zh-CN` 真实 run 回归

> 状态：**2026-12-26 第三批完成（`workbuddy-ai/deepseek-v4.1-flash`，串行 `301018 -> 000973 -> 000908` 三只全部 passed；000908 attempt 2 被 BUG-R12-004 阻断，V-072 修复后 adjust + 单次 resume 通过；Round 12 队列 9 只均已有结论）**。Kimi 模型 `workbuddy-ai/kimi-k3.2-flash` 在 301018 首跑 `20261226_034030_5702e0` 进入 `research_manager` 时被 WorkBuddy 端点 429 限流（reset 2026-12-26 14:35:25 UTC+8），记为限流失败尝试（非程序 bug、不 adjust/豁免、不用新模型 resume）；用户切换 `.env` 到 deepseek-v4.1-flash 后全新启动 301018（`20261226_040610_2f6c16`）首跑通过。第二批（混元 `workbuddy-ai/hy4.1-flash`）4 只全部 passed；第一批（Qwen）600519、300750 均 passed；本轮完成第三批 3 只后 Round 12 队列 9 只全部有结论。
> 目标：在基线 commit `fc915ff`、默认阻断模式（`TRADINGAGENTS_VALIDATION_BLOCKING=1`）下，用用户切换的 `qwen/qwen4-35b-a3b` 按序对 9 只 A 股做 `zh-CN` 真实 run 测试，先测试、后由主会话另启核对会话做报告-证据一致性核对。
> 约束：只写 `docs/test-reports/v1.0/round-12/`、`tests/manual/round-12/`、`runs/<run_id>/test_scripts/`；不改源码/配置/模板/插件/`.env`；不手改 `runs/` 产物；不 commit/push/tag；不设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`。

## 1. 测试环境

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-25 |
| OpenCode client | `opencode v2.6.6` |
| OpenCode server | `2.6.7`（`opencode api get /api/info`） |
| 测试 session ID | `ses_d5524bdd7ffez4LJ5pmtrNIxTo` |
| 测试 agent 模型 | `opencode/hy4-flash-free` |
| 主 session（协调/实现入口） | `ses_d81a1b762ffeNdb5lVCjGv44ws` |
| 分析运行模型（quick/deep） | `qwen/qwen4-35b-a3b`（来自 `.env`，`https://integrate.api.nvidia.com/v1`；未改 `.env`） |
| Python | `3.12.9`（`.venv/Scripts/python.exe`） |
| OS | Windows（win32） |
| 仓库 commit | `fc915ff` |
| 工作区状态 | 测试启动前 clean；15:53 起含主会话 V-066 未提交改动（`config/validation/units.yaml` 新增 `辆/千辆/万辆/亿辆`），以及未跟踪的 `docs/agent-instructions.zh-CN.md`；测试结束后（18:00 后）主会话另在工作区修复 B-01/V-067、B-02/V-068、D-01/V-069（未提交，等明天测试结果） |
| 配置 | `config/default_cn.yaml`；运行时 `--set models.deep.request_timeout=600 --set models.quick.max_tokens=32768 --set models.deep.max_tokens=49152` |
| report preset | `default` |
| lang | `zh-CN` |
| 数据源 | AKShare（A 股） |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1`（默认阻断；`.env` 未改） |
| 备注 | 今日只完成 600519、300750 两只（用户 17:00 左右决定 300750 跑完即结束今日批次，不启动 600036）；目标 3–5 只未达成，原因：600519/300750 均遇外部端点 `Connection error` 多次 resume 及 300750 单位词表缺口暂停；严格串行；两只实际使用运行时 `models.deep.max_tokens=65536`（首跑 49152 在 fundamentals_analyst 截断） |

### 1.1 2026-12-26 第二批（混元模型）

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-26 |
| 测试 session ID | `ses_d5524bdd7ffez4LJ5pmtrNIxTo`（沿用） |
| 主 session（协调/实现入口） | `ses_d81a1b762ffeNdb5lVCjGv44ws` |
| 分析运行模型（quick/deep） | `workbuddy-ai/hy4.1-flash`（来自 `.env`，`http://127.0.0.1:3425/v1` 本地 WorkBuddy bridge，OpenAI 兼容；未改 `.env`） |
| 模型能力（主会话探测） | 960k context / 64000 max output；支持 tools；简单 chat 2 次 200（2.6s / 2.2s）；`max_tokens=32768` 与 `64000` 均被接受 |
| 仓库 commit | `fc915ff`（工作区含未提交修复，见下） |
| 工作区未提交修复（本批顺带验证，只读观察） | V-066 `config/validation/units.yaml`（车辆单位词表）；V-067 `tradingagents/providers/akshare/macro.py`（宏观季度累计标签解析）；V-068 `tradingagents/report/citations.py` + `tradingagents/roles/project_manager.py`（finalize 按最终正文收集 Reporter 引用）；V-069 `tradingagents/evidence/data_feedback.py`（中文 category/hints、`ev-XXXX` 优先解析、`_classify_status` 兜底） |
| 配置 | `config/default_cn.yaml`；运行时 `--set models.deep.request_timeout=600 --set models.quick.max_tokens=32768 --set models.deep.max_tokens=64000` |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1`（默认阻断；`.env` 未改） |
| 本批范围 | 仅 4 只：`600036 -> 601138 -> 300432 -> 002959`；`301018/000973/000908` 不在本批范围 |
| 遗留 run（只读，不 resume/改写） | `20261225_112526_704be1`（600036，未完成）；`20261225_135714_d89682`（600036，证据失败，无报告）；600036 必须全新启动 |

### 1.2 2026-12-26 第三批（Kimi 模型）

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-26 |
| 测试 session ID | `ses_d5524bdd7ffez4LJ5pmtrNIxTo`（沿用） |
| 主 session（协调/实现/接收进度） | `ses_d81a1b762ffeNdb5lVCjGv44ws` |
| 被测模型（quick/deep） | `workbuddy-ai/kimi-k3.2-flash`（用户 `.env` 切换，`http://127.0.0.1:3425/v1` 本地 WorkBuddy bridge，OpenAI 兼容，未改 `.env`） |
| 模型元数据（主会话探测） | 1,000,000 context / 128000 max output，支持 tools、reasoning；chat 2 次 200（1.66s / 1.50s）；`max_tokens=32768` 与 `64000` 均接受 |
| 仓库 commit | `fc915ff`（工作区含 6 项未提交修复，见下） |
| 工作区未提交修复（本批顺带验证，只读观察） | V-066 `config/validation/units.yaml`（车辆单位词表）；V-067 `tradingagents/providers/akshare/macro.py`（宏观季度累计标签解析）；V-068 `tradingagents/report/citations.py` + `tradingagents/roles/project_manager.py`（finalize 按最终正文收集 Reporter 引用）；V-069 `tradingagents/evidence/data_feedback.py`（中文 category/hints、`ev-XXXX` 优先解析、`_classify_status` 兜底）；V-070 `tradingagents/evidence/data_refs.py`（成/成数百分比阈值）；V-071 `config/validation_rules/profit_attribution.py`（数字边界 + 比率/非金额单位过滤） |
| 配置 | `config/default_cn.yaml`；运行时 `--set models.deep.request_timeout=600 --set models.quick.max_tokens=32768 --set models.deep.max_tokens=64000`（resume 显式 `-DeepMaxTokens 64000`） |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1`（默认阻断；`.env` 未改） |
| 本批范围 | 仅 3 只：`301018 -> 000973 -> 000908`（Round 12 队列最后 3 只） |

### 1.3 2026-12-26 第三批（改模型：deepseek-v4.1-flash）

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-26 |
| 测试 session ID | `ses_d5524bdd7ffez4LJ5pmtrNIxTo`（沿用） |
| 主 session（协调/实现/接收进度） | `ses_d81a1b762ffeNdb5lVCjGv44ws` |
| 被测模型（quick/deep） | `workbuddy-ai/deepseek-v4.1-flash`（用户 `.env` 切换，`http://127.0.0.1:3425/v1` 本地 WorkBuddy bridge，OpenAI 兼容，未改 `.env`） |
| 模型元数据（主会话 11:51 探测） | 1,000,000 context / 393216 max output，支持 tools、reasoning；简单 chat `max_tokens=32768`（2.14s）与 `64000`（1.11s）均 200 |
| 仓库 commit | `fc915ff`（工作区含 7 项未提交修复，见下） |
| 工作区未提交修复（本批顺带验证，只读观察） | V-066 `config/validation/units.yaml`（车辆单位词表）；V-067 `tradingagents/providers/akshare/macro.py`（宏观季度累计标签解析）；V-068 `tradingagents/report/citations.py` + `tradingagents/roles/project_manager.py`（finalize 按最终正文收集 Reporter 引用）；V-069 `tradingagents/evidence/data_feedback.py`（中文 category/hints、`ev-XXXX` 优先解析、`_classify_status` 兜底）；V-070 `tradingagents/evidence/data_refs.py`（成/成数百分比阈值）；V-071 `config/validation_rules/profit_attribution.py`（数字边界 + 比率/非金额单位过滤）；V-072 `tradingagents/evidence/view.py` + `tradingagents/evidence/data_refs.py` + `i18n/{zh-CN,en-US}.yaml` + `templates/analysts/{market,fundamentals,news,sentiment,research_manager}_spec.yaml`（读取视图 `get_read_view_raw`、source_path/quote 读取视图解析、`_source_path_date_mismatch`、source_path 合同与 output_repair 派生字段保留；15:05 收到 `[PROGRAM_FIXED]` 后生效，提示词合同仅影响后续新 run） |
| 配置 | `config/default_cn.yaml`；运行时 `--set models.deep.request_timeout=600 --set models.quick.max_tokens=32768 --set models.deep.max_tokens=64000`（resume 显式 `-DeepMaxTokens 64000`） |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1`（默认阻断；`.env` 未改） |
| 本批范围 | 仅 3 只：`301018 -> 000973 -> 000908`（Round 12 队列最后 3 只；301018 因 Kimi 限流失败后重跑） |
| Kimi 限流失败尝试（只读，不 resume/改写） | `20261226_034030_5702e0`（301018，Kimi `workbuddy-ai/kimi-k3.2-flash`，11:40:24 启动）：4 个基础分析师已落盘（market 44/6/0/0、sentiment 10/0/0/0、news 22/4/0/0、fundamentals 21/54/0/0，rules warning 12+1+8+91），进入 `research_manager` 后 WorkBuddy 端点 429 限流（`usage exceeds frequency limit, reset 2026-12-26 14:35:25 UTC+8`，重试 5 次退避 30/60/120/240s 耗尽后退出），无报告；非程序 bug，0 adjust/0 豁免，不用新模型 resume |

## 2. 执行顺序与结论

严格串行，一次只跑一只，全量顺序见 [`TEST_PLAN.md`](TEST_PLAN.md)；已执行：`600519 -> 300750`（第一批 Qwen）、`600036 -> 601138 -> 300432 -> 002959`（第二批混元）、`301018 -> 000973 -> 000908`（第三批：Kimi 限流失败尝试后改 deepseek-v4.1-flash 重跑，三只全部 passed）。逐标的明细见 [`matrix.md`](matrix.md)。

## 3. 程序 bug 清单

| bug_id | run_id | ticker | severity | status | 摘要 |
|---|---|---|---|---|---|
| BUG-R12-001 | 20261225_070638_7070b6 | 300750 | fixable | fixed | `units.yaml` quantity 词表缺少 `辆/千辆/万辆/亿辆`，导致 `news_analyst.r30`（700 万辆，与 `ev-0005` 标题逐字一致）被 `unsupported_unit` 误拒；V-066 已在 `config/validation/units.yaml` 补齐（未提交工作区改动），非 V-005 豁免 |
| BUG-R12-002 | 20261226_021308_ebf58c | 300432 | fixable | fixed | `_threshold_claims` 不识别中文“成/成数”百分比，“富临精工(300432)预期涨幅接近九成”被误析为 `接近九` bound=9.0%（应为 90%），导致 `sentiment_analyst.r09` / `news_analyst.r06`（value 90%，`ev-0028` 标题“预期涨幅近90%”、摘要“接近九成”）被 `value_not_found` 误拒并阻断下游；V-070 已在 `data_refs.py` 增加“成”单位与 成↔% 换算，恢复后两 ref 转 partial 通过（未提交工作区改动），非豁免 |
| BUG-R12-004 | 20261226_051307_067de0 | 000908 | fixable | **fixed**（V-072） | `validate_data_refs` 的 `source_path` 解析按 raw `raw_payload`（`ev-0026` `data` 按日期升序落盘）取值，而证据工具 `get_evidence`/`get_evidence_fields` 读取时按日期降序返回（`sort_payload_record_lists` / `_latest_records`）；`market_analyst` 按模型看到的降序索引写 `source_path="data[N].*"`（如 R07 `2026-12-25` 收盘 4.72 ← `data[0].close`；R09 `5.12 ← data[1].close`），校验按升序解析得 5.06/4.96 → 16 项正确值被 `source_path_mismatch` 误拒并阻断下游（`downstream_allowed=false`）；R14 因升序 data[3] 4.92≈4.94 落入 1% 容差被误判 verified；按降序视图 15/16 吻合（R23 为模型索引滑 4 位）；非模型数据错误，未 adjust/豁免 |
| BUG-R12-003 | 20261226_025245_bc818b | 002959 | fixable | fixed | `profit_attribution` 规则误报：R012 `净利润` 150289513.27 元候选 `1.5` 无数字边界命中 narrative 中 `归母净利润30637421.59元` 的 `1.5` 子串；R110 `经营活动净现金/归属母公司的净利润` 2.32715 `倍`（比率）按 `净利润` 关键字入选且未知单位默认 1.0 当成 2.32715 亿、候选 `2.3` 命中 narrative `归母净利润2.32715倍`；两处 narrative 表述正确。V-071 已在 `config/validation_rules/profit_attribution.py` 加数字边界、新增 `_is_profit_amount_ref` 过滤比率/增速指标、`_to_yi` 未知单位返回 None；resume 重校验 0 issues 通过（未提交工作区改动），非豁免 |

## 4. 模型问题 / 人工修订摘要

| run_id | ticker | 修订方式 | 数量 | 摘要 |
|---|---|---|---|---|
| 20261225_014202_18aa91 | 600519 | `adjust --file`（证据明确，模型数字换位） | 3 | `fundamentals_analyst.r48 合同负债` `2084857444.75` → `2084485744.75`（依据 `ev-0001` CSV `20260930` 行 `合同负债=2084485744.75`），同步修正 `quote` 与 `narrative`；全 `confirmed=false, allow_unverified=false`，无 V-005 豁免 |
| 20261225_014202_18aa91 | 600519 | `adjust --file`（模型输出格式，标题编号） | 7 | `report_generator.draft_report` 7 个章节标题 `## 一、…` 至 `## 七、…` 改为 `## 1. …` 至 `## 7. …`（`report_spec.yaml` 要求保留 1-7 编号；标题文字与正文不变，0 豁免），使 attempt 1 finalize 校验通过并触发 PM attempt 2 重审 |

### 600519 执行与暂停说明

- 首跑 09:41:57–10:08:09（exit=1）：`fundamentals_analyst` 在 `deep.max_tokens=49152` 下响应被截断；按 Round 11 同类处理，运行时改为 `--set models.deep.max_tokens=65536`（仅单次覆盖，不改配置）。
- resume 1（10:09:22–10:24:39）：`fundamentals_analyst` 出现 1 项 `r48 value_not_found`，按上表修正后 10 verified / 85 partial / 0 rejected / 0 exempted；`assess_resume` 允许 resume。
- resume 2（10:29:31–10:47:18）：4 个基础分析师命中缓存；`research_manager` 辩论 4 个 turn 完成，judge 第 3 次请求 5.5s `Connection error`（探针 3.91s 返回 `OK`）。
- resume 3（10:48:55–11:07:19）：`research_manager_bear_rebuttal` 第 2 次请求 82.9s `Connection error`（探针 17.68s / 0.74s 返回 `OK`）。
- resume 4（11:08:15–11:32:58）：`research_manager` judge 第 3 次请求 81.8s `Connection error`；连续 3 次连接错误且反复伴随 ~100k–210k tokens 大工具结果截断/端点延迟波动，按“连续 3 次连接超时/端点不稳定”停止条件暂停并 `[TEST_PAUSED]`。
- 恢复后 resume 5（13:52:06–14:52:37）：`research_manager`（26/72/0/0）、`trader`、`risk_manager`、`report_generator` 草稿（9319 B）完成，PM attempt 1 `needs_revision`/failed：草稿 7 个章节标题用中文序号导致 `validate_report` 报 7 项 `missing required section`；`i-0001` high `text_only`、`i-0002` low `text_only`。
- resume 6（14:54:44–15:04:43）：7 项 `draft_report` 标题编号替换后 PM 缓存自动失效并重审，attempt 2 `verdict=approved`、`status=passed`、4 issues 均 `text_only`（medium×3、low×1）、`validation.before/after=[]`，最终报告落盘（md 25773 B，sha `b040aaf96e57f86d…`；html 28858 B），citations 32，`assess_resume` 返回 `phase=completed`。
- 详细证据见 [`evidence/600519_first_attempt.md`](evidence/600519_first_attempt.md)。

## 5. 已知限制与残留风险

- 网络/端点：`qwen/qwen4-35b-a3b`（`https://integrate.api.nvidia.com/v1`）在 600519 的 `research_manager` 大上下文请求上曾连续 3 次 `Connection error`（5.5s / 82.9s / 81.8s）；300750 也分别在 `market_analyst`（34.0s）与 `risk_manager`（586.3s）遇到 `Connection error`，探针均能返回 `OK` 但延迟波动（1.14s–17.68s；300750 末次 10.23s/9.68s）。判定为外部端点/网络不稳定，非程序 bug，未登记 BUG YAML；均通过 resume 恢复完成。
- A 股证据规模：`fundamentals_analyst` 的 `get_evidence_fields` 输出曾达 487383 / 484369 tokens（需截断适配上下文窗），首跑 49152 `max_tokens` 不足；后续标的沿用运行时 `models.deep.max_tokens=65536`。
- 残余模型输出：`fundamentals_analyst.fields.core_findings` 仍含 1 处错误值 `2084857444.75`（`adjust` 的 `_TEXT_FIELDS` 不支持 `core_findings`，测试会话禁止手改 `runs/` 产物）；`narrative`、r48 `value`/`quote` 已修正。留待主会话/核对会话评估。
- 模型输出格式：Qwen 在 `zh-CN` 草稿中使用中文序号章节标题（`## 一、…`），触发 `validate_report` 必需章节 1–7 缺失；本轮通过 `adjust --file` 改为阿拉伯数字编号解决，属模型输出偏差（与 Round 11 GS 标题格式问题同类），非程序 bug；若后续标的复发则继续记录。
- AKShare `em` 行情源在 600519 证据采集时触发 300s 冷却（`Push2RateLimitError`），已由 sina/kline 补齐，9 个必需证据类型齐全。

### 300750 执行与修复说明（20261225_070638_7070b6）

- 首跑 15:06:38–15:08:25（exit=1）：`market_analyst` 第 4 次 LLM 请求 34.0s `Connection error`；最小探针连续 3 次 `OK`（2.47s / 1.14s / 2.53s），判定瞬时外部连接错误，非程序 bug。
- resume 1（15:09:00–15:49:08，deep.max_tokens=65536）：4 个基础分析师全部完成；`market_analyst` 28/26/0/0、`sentiment_analyst` 20/1/0/0、`fundamentals_analyst` 14/115/0/0 均 0 rejected；`news_analyst` 29/14/**1**/0，唯一拒绝为 `r30 越南河内待换电池的摩托车数量`：报告值 `700.0 万辆`、`quote` 为 `ev-0005` 新闻标题“越南河内700万辆摩托要换电池 中国“小电驴”的机会来了？”逐字内容，值与证据一致；但 `config/validation/units.yaml` 的 quantity 词表只有 `台/万台/千台/亿台/部/万部/股/万股/吨/万吨`，不含“万辆”，被 `unsupported_unit` 阻断下游。
- 分类：单位词表能力限制（模型数值/单位本身与证据一致），非模型数据错误；与 Round 11 `13.6M`/`2.3 百万`/`40k` 同类。按规则暂停并 `[TEST_PAUSED]` 请主会话/用户确认；主会话决定 **选项 B**（配置/校验词表缺口，非 V-005 豁免），登记为 [`bugs/BUG-R12-001.yaml`](bugs/BUG-R12-001.yaml)，实现侧 V-066 已在 `config/validation/units.yaml` 的 quantity 维度新增 `辆: 1 / 千辆: 1000 / 万辆: 10000 / 亿辆: 100000000`（无 Python 源码改动，工作区未提交），缓存 `news_analyst` 重校验为 30 verified / 14 partial / 0 rejected / 0 exempted，`r30` 转 verified。未应用任何豁免。
- resume 2（15:54:16–17:15:29）：4 个基础分析师全部命中缓存并重校验通过；`research_manager`（2 轮辩论 + judge）完成（16/100/0/0，108 warnings）；`trader` 经 1 次 502 限流 30s 重试完成；`risk_manager` 第 3 次请求 586.3s `Connection error` 退出（6/7 角色已缓存；期间 aggressive 工具 2 次模型参数校验失败，平台明确反馈）。
- resume 3（17:21:21–17:58:20）：`risk_manager` 完成（三方辩论 + judge；4 条“超单论点引用上限”warning）；`report_generator` 草稿与 PM 审核完成，PM 审核一次有界格式修复后 attempt 1 `verdict=approved`、`status=passed`，2 issues 均 `text_only`（medium×1 missing_data 表述、low×1 对手方推断），3 项 literal replacements 全部 applied（matched=replaced=1），`validation.before/after=[]`；最终报告 `runs/20261225_070638_7070b6/report/300750_default_zh-CN_20261225_070638_7070b6.md` 21678 B（sha `1199d79b1744f31b…`）、html 23587 B（sha `9fabadfbce7560d8…`），citations 42，`assess_resume` 返回 `phase=completed`，无人工 adjust、0 豁免。
- 证据见 [`evidence/300750_attempt.md`](evidence/300750_attempt.md)。

## 6. 今日批次状态

### 2026-12-26 第二批（混元 `workbuddy-ai/hy4.1-flash`）

- 已完成（passed）：4/4（600036，`20261226_010626_9a6c5d`；601138，`20261226_014104_5e033d`；300432，`20261226_021308_ebf58c`；002959，`20261226_025245_bc818b`；详情见 [`evidence/600036_20261226.md`](evidence/600036_20261226.md)、[`evidence/601138_20261226.md`](evidence/601138_20261226.md)、[`evidence/300432_20261226.md`](evidence/300432_20261226.md)、[`evidence/002959_20261226.md`](evidence/002959_20261226.md)）
- 601138 attempt 1 `20261226_013431_46259f` 数据源瞬时失败（sina 快照空内容 + em 冷却，`market_verified_snapshot` 缺失，`stop_data_unavailable`）作废，冷却后全新重试 attempt 2 通过；非程序 bug
- 300432 首跑 `r09`/`r06` 因校验器把“接近九成”误析为 bound 9.0 被 `value_not_found` 阻断（BUG-R12-002），V-070 修复后 resume 通过（两 ref 转 partial，0 豁免、无 adjust）；PM 0 issues
- 002959 首跑 `fundamentals_analyst` 被 `profit_attribution` 误报阻断（BUG-R12-003）：R012 的“1.5”命中 `30637421.59` 子串、R110 的比率 2.32715 倍被当成 2.3 亿；V-071 修复后 resume 重校验 0 issues 通过（0 豁免、无 adjust）；PM 0 issues
- 待执行：301018、000973、000908 已转入 2026-12-26 第三批（Kimi 限流失败尝试后改 deepseek-v4.1-flash）
- 程序 bug：BUG-R12-001（fixed，V-066）、BUG-R12-002（fixed，V-070）、BUG-R12-003（fixed，V-071）；0 open
- 4 项未提交修复观察（600036/601138/300432/002959）：V-066 未触发（无车辆单位）；V-067 GDP 标签 `2026年第1-3季度` 正常；V-068 正文/引用集合一致；V-069 data_feedback 分类正常（宏观/报表/股东/新闻未误标 missing_capability）

### 2026-12-26 第三批（Kimi → deepseek-v4.1-flash）

- 已完成（passed）：3/3（301018 `20261226_040610_2f6c16` 12:06:05–12:27:07 首跑一次通过；000973 `20261226_044236_adf71b` 12:42:31–13:00:40 首跑一次通过；000908 `20261226_051307_067de0` 15:58:43–16:10:00 adjust + 单次 resume 通过；详情见 `evidence/301018_20261226_deepseek.md`、`evidence/000973_20261226_deepseek.md`、`evidence/000908_20261226_deepseek.md`）
- 限流失败尝试：301018 Kimi `20261226_034030_5702e0`（11:40:24–12:04:39，exit=1）：4 个基础分析师落盘（market 44/6/0/0、sentiment 10/0/0/0、news 22/4/0/0、fundamentals 21/54/0/0；rules warning 12+1+8+91），`research_manager_bear_rebuttal` 第 1 次请求遇 WorkBuddy 端点 429（reset 2026-12-26 14:35:25 UTC+8），5/5 次退避重试（30/60/120/240/480s）耗尽后自然退出；无报告、非程序 bug、0 adjust/0 豁免、不用新模型 resume；见 [`evidence/301018_20261226_kimi_attempt.md`](evidence/301018_20261226_kimi_attempt.md)，日志 `tests/manual/round-12/301018_kimi_attempt_run.*`
- 301018 deepseek 结果：PM attempt 1 `approved`/`passed`，1 个 medium `text_only` issue（6.1 节“全部分析师 missing: 0”与各角色 coverage 不符）由 1 项 literal replacement `lr-0001` 修正；`validation.before/after=[]`；data_refs 合计 104/197/0/0；rules warning 325（全部 `data_refs` warning）；0 adjust、0 豁免；报告 55673 B sha `fe7aef9ec8760c5a…`（html 62820 B）
- 000973 结果（passed，attempt 3 `20261226_044236_adf71b`，12:42:31–13:00:40，1089.1s，exit=0，首跑一次通过）：attempt 1 `20261226_043050_0b05e1`（12:30:50–12:31:54，71.4s）与 attempt 2 `20261226_043501_9a21bd`（12:34:55–12:35:48，53.2s，em 冷却未满即启动）均在证据采集阶段因 sina 快照返回空内容 + em `Push2RateLimitError` 300s 冷却而失败（`market_verified_snapshot` 缺失，证据 26/28；`assess_resume` `stop_data_unavailable`/`resume_allowed=false`，非程序 bug，未循环 resume；12:37 只读探针 `stock_zh_a_spot_sina()` 正常返回 5584 行）；attempt 3 证据 28 条齐全（em 冷却后 sina 补齐 `ev-0027`）。PM attempt 1 `approved`/`passed`，3 个 issue 均 `text_only`（1 medium + 2 low）：i-0001（6.3 节未披露 4 项 `unread_existing` df-0046..0049）经 6.3 节 section patch 重写、i-0002（37% vs 32.70% 每股口径）经 `lr-0001`（2.2 节 1/1）、i-0003（净有息负债 65.79 亿 vs 69.9 亿口径）经 `lr-0002`（2.3 节 1/1），全部 applied；`validation.before/after=[]`、`manual_review=[]`；data_refs 合计 76/158/0/0（market 27/25、sentiment 15/10、news 23/7、fundamentals 0/90、research 11/26）；rules warning 271（`data_refs` 269 + risk `narrative_amount_scale` 2，后者 `80亿` 经 PM 复核 ev-0028 原文“80 亿平方米”无误未改）；0 adjust、0 豁免；报告 38731 B（20329 字符）文件 sha `d7beda7d38c9433c…`（review.final.sha256 `20e790506bb3c827…`）、html 44308 B；正文 28 唯一 `ev-*` = manifest 28 = review 28；6 项修复观察：V-066 未触发、V-067 GDP `2026年第1-3季度` 正常（报告因截断仅提及缺失）、V-068 一致、V-069 49 项（missing 26 / insufficient 19 / unread 4 `df-0046..0049`）、V-070 未触发、V-071 0 `profit_attribution`；详见 [`evidence/000973_20261226_deepseek.md`](evidence/000973_20261226_deepseek.md)
- 000908 attempt 1（`20261226_050636_9d8b8d`，13:06:27–13:07:25，57.8s，exit=1）：sina 快照空内容 `DataParsingError`（60s 冷却）+ em `Push2RateLimitError`（300s 冷却）→ `market_verified_snapshot` 缺失（证据 26/28），`assess_resume` `stop_data_unavailable`/`resume_allowed=false`，非程序 bug，未循环 resume；日志 `tests/manual/round-12/000908_attempt1_run.*`
- 000908 attempt 2（`20261226_051307_067de0`，13:13:00–13:20:22，441.4s，exit=1，28/28 证据齐全）：4/7 分析师完成，PM 未开始；`market_analyst` 9/33/**16 rejected**（R07–R13、R15–R23 全部 `source_path="data[N].*"` 被 `source_path_mismatch` 误拒：raw `ev-0026` `data` 升序落盘、证据工具读取降序、校验按 raw 升序解析；按工具降序视图 15/16 完全吻合，R14 因升序误差 4.92≈4.94 被误判 verified，R23 模型索引滑 4 位）；`fundamentals_analyst` 0/99/**19 rejected**（16 `value_not_found` + 3 `derived_unverified`，全部 `quote=""`/`formula=""`/`source_path="ev-XXXX"`，派生值缺 formula/inputs → 模型合同缺失非程序 bug，`suggest-corrections` 生成 35 项 `manual_review`、0 `adjustments`，已落盘 `tests/manual/round-12/000908_suggestions.json` 未应用）；`sentiment_analyst` 10/6/0/0、`news_analyst` 15/14/0/0；合计 34/152/35/0；`assess_resume` `resume_allowed=true`/`adjust_then_resume`（blocked: market_analyst, fundamentals_analyst）；6 项修复观察（部分）：V-066 未触发、V-067 宏观标签正常、V-068/V-069 未到阶段、V-070 未触发、V-071 0 `profit_attribution`；登记 **BUG-R12-004** 并发送 `[TEST_ISSUE]`，暂停等待 `[PROGRAM_FIXED]`；15:05 收到 `[PROGRAM_FIXED]`（V-072，status=fixed）：读取视图回放 market 24/33/1（仅 R23 索引错位）、fundamentals 0/99/19、news/sentiment 不变；详见 [`evidence/000908_20261226_deepseek.md`](evidence/000908_20261226_deepseek.md)
- 000908 结果（passed，attempt 2 `20261226_051307_067de0`，13:13:00 首起 + 15:58:43–16:10:00 单次 resume，合计约 441.4s + 676.5s，exit=0）：15:05 收到 `[PROGRAM_FIXED]`（V-072）后，按两次 `adjust --file`（`tests/manual/round-12/000908_adjust_step{1,2}.json`，0 豁免、`confirmed=false`、`allow_unverified=false`）修正：`market_analyst.R23.source_path` `data[98].high -> data[94].high`；`fundamentals_analyst` 19 条补 `formula`（step1）与 `inputs`（step2，含 `R05,R07` 与 `name=value` 锚点、R93 十条股东 `名称=持股数`）；adjust 后四角色 0 rejected / 0 exempted、`downstream_allowed=true`；`assess_resume` `resume_allowed=true`、28/28 证据；resume 一次通过（`resume_one.ps1 -DeepMaxTokens 64000`），PM attempt 1 `approved`/`passed`，**1 issue（i-0001，low，`text_only`：6.4 节未区分 4 项 `unread_existing`）经 1 项 section patch（6.4 节补充 unread_existing 说明，applied）**、0 literal replacement；`validation.before/after=[]`、`manual_review=[]`、`validation_errors=[]`；data_refs 合计 60/205/0/0（market 25/33、sentiment 10/6、news 15/14、fundamentals 0/118、research 10/34）；rules warning 207（`data_refs` 206 = 33+6+14+119+34（fundamentals R29 同 ref 2 条 warning）+ risk `narrative_amount_scale` 1，`14.80亿元` 候选 `1.48亿元`，经 PM 复核 ev-0001 交易性金融资产 1,480,482,239.06 元即 14.80 亿元无误未改，非阻断）；report 修订记录附录 40 条（1 章节补丁 + 39 条 data_ref 人工修正：R23 source_path 1 + fundamentals formula 19 + inputs 19），`report/adjustment_log.md` 12034 B；报告 45369 B（26153 字符，CRLF；文件 sha `fb88218d45c45b1a…`，review.final.sha256 `6c788f7b460e323e…` 为 LF 归一化 sha），html 53150 B（sha `12d13944c434d190…`）；正文唯一 `ev-*` 28 = manifest citations 34/28 唯一 = review citations 34/28 唯一，`cited_evidence` 6（PM 抽查 ev-0001/0003/0007/0008/0009/0014）；data_feedback 46 项：missing_capability 21 / insufficient_fields 21 / unread_existing 4（df-0043..0046）/ high 17 / medium 23 / low 6；工具输出截断 15 次（market 1、fundamentals 2、news 1、research 4、trader 1、risk 5 = 14 角色输出 + PM 1；fundamentals 470882/107091→29799，news 77110，market 49432，research 4×~106k，trader 35238，risk 5 次 202470/137249/137229/137209/137262，PM 39239）；AKShare em 13:14 限流 300s 冷却（sina 补齐 `ev-0027`）；7 项修复观察：V-066 未触发（0 车辆单位）、V-067 GDP `2026年第1-3季度` 正常、V-068 正文/manifest/review 一致、V-069 分类正常（46 项，含 unread 4）、V-070 未触发、V-071 0 `profit_attribution`、V-072 修复后 market 25/33/0（R07–R22 转 verified，R23 经 adjust）、fundamentals 经 formula/inputs 补齐后 0/118/0；attempt 1 日志 `tests/manual/round-12/000908_attempt1_run.*`、attempt 2 日志 `000908_attempt2_run.*`、resume 日志 `resume_20261226_051307_067de0_deep64000_run.*`；详见 [`evidence/000908_20261226_deepseek.md`](evidence/000908_20261226_deepseek.md)
- 程序 bug：BUG-R12-001（fixed，V-066）、BUG-R12-002（fixed，V-070）、BUG-R12-003（fixed，V-071）、BUG-R12-004（fixed，V-072，run `20261226_051307_067de0`，000908）；0 open
- 6 项未提交修复观察（301018）：V-066 未触发（无车辆单位）；V-067 GDP `2026年第1-3季度` 正常；V-068 正文 28=manifest 28=review 28 唯一一致；V-069 data_feedback 52 项：missing 24 / insufficient 26 / unread 2（df-0051/0052，与 issue i-0001 一致）；V-070 未触发；V-071 0 `profit_attribution`
- 7 项未提交修复观察（000908，含 V-072）：V-066 未触发；V-067 GDP 正常；V-068 正文/manifest/review 28 一致；V-069 46 项分类正常（missing 21 / insufficient 21 / unread 4）；V-070 未触发；V-071 0 `profit_attribution`；V-072 读取视图修复后 market R07–R22 转 verified（24→25 verified 含 adjust R23）、fundamentals 经 formula/inputs 补齐 118 partial/0 rejected；历史副作用：已完成 run `20261223_070443_e8433b` 的 market_analyst 5 条 / research_manager 3 条按旧 raw 升序写的 `data[248..250]` 在新代码下只读回放为 rejected（该 run 产物未改写）

### 2026-12-25 第一批（Qwen）

- 已完成（passed）：2 只（600519、300750）
- 暂停/未开始：600036、601138、300432、002959 已转入 2026-12-26 第二批；301018、000973、000908（后续批次）
- 程序 bug：1 项已 fixed（BUG-R12-001 / V-066）；0 open
- 待办：已唤醒核对会话 `ses_d53fa4316ffey6ZkP53fcsnaVo` 完成 600519 与 300750 报告-证据一致性审计（详见 [`verification/round12-report-evidence-audit.md`](verification/round12-report-evidence-audit.md)）：两只均 `blocking=0`，累计 `analysis=2`（600519 L65 技术面趋势表述矛盾；300750 L46 前三季未年化 ROE 与全年口径错配）、`text_only=7`、`low=14`；明确程序 bug 2 个（B-01/B-02）+ 分类启发式缺陷 D-01（V-067/V-068/V-069 工作区已修未提交）。300750 无新增程序 bug，B-02 未复发，D-01 残留 300750-AUD-08 `low`（df-0038 同源多报表部分未读仍保守归 `unread_existing`）。
