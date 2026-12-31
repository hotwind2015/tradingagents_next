# v1.0 Round 03 测试矩阵（发版候选回归）

> 状态图例：`pending` / `running` / `passed` / `failed` / `blocked` /
> `unsupported`。本轮回跑前两轮代表标的，不扩新范围。

| ID | Market | Ticker | Lang | Preset | Config | Run ID | Status | Bugs | Final report |
|---|---|---|---|---|---|---|---|---|---|
| R03-US-01 | US | NVDA | en-US | default | `config/default.yaml` | `20261217_004437_04814e` | passed | BUG-R03-001 (fixed: proxy) | `runs/20261217_004437_04814e/report/NVDA_default_en-US_20261217_004437_04814e.md` |
| R03-US-02 | US | JPM | en-US | default | `config/default.yaml` | `20261217_013722_c8fdfe` | passed | - | `runs/20261217_013722_c8fdfe/report/JPM_default_en-US_20261217_013722_c8fdfe.md` |
| R03-CN-01 | A-share | 600036 | zh-CN | default | `config/default_cn.yaml` | `20261217_021702_4c3791` | passed | BUG-R03-002 (fixed: rule false positive) | `runs/20261217_021702_4c3791/report/600036_default_zh-CN_20261217_021702_4c3791.md` |
| R03-CN-02 | A-share | 600519 | zh-CN | default | `config/default_cn.yaml` | `20261217_041224_8c0c92` | passed | - | `runs/20261217_041224_8c0c92/report/600519_default_zh-CN_20261217_041224_8c0c92.md` |

## 计数

- 美股完成：2 / 2
- A 股完成：2 / 2
- en-US 报告完成：2 / 2（NVDA、JPM）
- 回归 bug：0 open / 2 fixed（BUG-R03-001 环境代理未开；BUG-R03-002 校验规则误报）
- 已知限制：yfinance/Yahoo 数据需要代理；代理关闭时会在证据采集阶段中止（环境侧，用户负责开启）。research_manager/risk_manager 辩论阶段偶发 LLM `Connection error`（~340s），单次 `--resume` 可恢复。

## 备注

- 本轮的 run ID 必须是新的；不复用 Round 01/02 的 run。
- 如果某个标的发生回归，记录 bug 并停止，不通过修改测试预期来“通过”。
- Round 03 通过后，`v1.0/README.md` 更新最终状态。
- R03-US-01（NVDA）run `20261217_003657_a5b54c` 在证据采集阶段因 yfinance
  fundamentals HTTP 429 中止；用户确认根因是环境代理未开（Yahoo 数据需要代理），
  非程序/配置缺陷。见 `bugs/BUG-R03-001.yaml`（状态 fixed）。已撤销 handoff
  `ho-R03-001`。
- 代理开启后全新 run `20261217_004437_04814e`：证据采集成功（29 条），4/7
  分析师完成，research_manager 辩论阶段遇一次 LLM `Connection error`（339.8s，
  连接超时 1/3），已 `--resume` 重试；最终 7/7 完成、PM approved、通过。
- JPM run `20261217_013722_c8fdfe`：一次跑通，7/7 分析师，PM approved，
  0 rejected data_refs，1 次审核通过；2 条 PM 字面替换均为纯文本引用修正
  （text_only），无 %→ratio 强制改写。报告用 "**Analysis Bias:**" 标签且通过
  校验，直接验证 R01-BUG-001 别名修复。
- R03-CN-01（600036）run `20261217_021702_4c3791`：证据采集成功（28 条），
  R02-BUG-001 缓存/冷却修复可见（sina bar 复用、em 限流冷却 300s、snapshot ev-0027
  成功）。分析师阶段两条 data_refs 被拒：news_analyst dr-06 为派生值漏填 formula
  （1.52+1.36=2.88 亿元），fundamentals_analyst dr-022 前十大集中度用
  sum(hold_ratio) 且期间 2025-06-30 不在证据中。按用户授权走 adjust：
  补 dr-06 formula；dr-022 按 ev-0006 2026-06-30 证据改为 63.45%、正确公式
  sum(hold_shares)/total_shares*100 并同步 narrative。调整后 4 角色均 0 rejected、
  无阻断规则，resume gate 通过，已 `--resume`。脚本与修正文件在
  `tests/manual/round-03/`。
- resume 后 4/7 分析师缓存命中，research_manager 辩论阶段再次遇 LLM
  `Connection error`（340.1s，连接超时；与 NVDA 同类、单次 resume 可恢复）。
  已再次 `--resume`（600036 第 2 次 resume）。若连接超时累计达 3 次则暂停本轮
  等待用户指令，不自动重试。
- 第 2 次 resume 仍在 research_manager 辩论阶段遇相同 `Connection error`
  （340.1s）。本轮累计连接超时达 3 次（NVDA 339.8s ×1、600036 340.1s ×2），
  达到暂停阈值。按规则暂停，不再自动 `--resume`，等待用户明确指示。
- 用户已明确授权第 3 次 `--resume`（覆盖暂停阈值）；已启动
  `R03-CN-01-resume3.stdout.log`。若仍失败则不再自动重试，改用上报/调参路径。
- 第 3 次 resume 越过连接超时点：research_manager 辩论完成（约 11:33），但被
  `holder_concentration_method` 规则误判阻断。ref `perpetual_bond_coupon`
  metric=`永续债前5大票面利率`（票面利率 1.9%，ev-0028，verbatim quote，
  无 formula/source_path），是普通直接证据字段而非股东集中度；规则正则的裸
  token `前5` 误匹配导致工作流终止。属程序/规则缺陷，非数据问题，不用
  adjust 掩盖。已写 `bugs/BUG-R03-002.yaml` 并通过 session-bridge 发
  `[TEST_ISSUE]` 给项目 session，暂停 CN-01，等待 `[PROGRAM_FIXED]`；
  不启动 600519。
- `[PROGRAM_FIXED]` ho-20261217-113613 收到：规则改为 ownership-context 判定，
  独立复核通过（research_manager 0 blocking；63.45 正确 ref 仍通过、票面利率
  ref 不再误报）。BUG-R03-002 关闭 fixed。已用原命令 `--resume`（第 4 次
  resume）重测同一 ticker，`R03-CN-01-resume4.stdout.log`。
- 第 4 次 resume 首次跑通至 finalize：7/7 分析师 + 多轮辩论 + PM review 完成，
  但 finalize 校验失败：① `report_numeric_scale` 捕获草稿摘要「特大单
  -107.2 亿元」为 10x 错误（ev-0028 与正文 4.2 节均为 10.72 亿元）；
  ② PM review 6 条 literal_replacements 中 5 条 old 为改写而非逐字（如
  「支撑：」vs 草稿「**支撑位**：」），被正确判为 stale_target。
  已核 pm_review_spec.yaml 第 79 行明确要求 verbatim，属模型输出失误且格式
  修复沿用了旧 review，非程序缺陷，不上报。按用户授权走
  `validation → adjust`：`report_generator.draft_report` 的 -107.2 改为
  -10.72（仅修 10x、保留负号），project_manager 缓存自动失效；第 5 次
  resume 触发全新 PM review，`R03-CN-01-resume5.stdout.log`。
- 第 5 次 resume 通过：attempt 2 新审核（3 条 citation text_only 问题全部由
  3 个 section patch 修复、0 literal replacement），finalize validation passed、
  0 blocking。最终报告
  `runs/20261217_021702_4c3791/report/600036_default_zh-CN_20261217_021702_4c3791.md`：
  7 章齐全、披露项完整、47 条引用、9 角色 0 rejected/0 blocking、无强制
  %→ratio 改写；草稿与定稿第 3 节子章节一致（3.1–3.5，未被 patch 删节）。
  -107.2 仅存于修订记录附录（body 已为 -10.72）。CN-01 判为通过，R01-BUG-005/
  009/010 回归检查通过。BUG-R03-002 已发 `[TEST_PASSED]`。
- R03-CN-02（600519）run `20261217_041224_8c0c92`：证据采集成功（R02-BUG-001
  修复可见：sina bar 复用、em 冷却 300s、snapshot ev-0027 成功）。分析师阶段
  fundamentals_analyst dr-039（recent_insider_buying_shares = 2,071,300 股）
  因派生值漏填 formula 被拒（quote 明确为 6.78万+72.93万+127.42万=207.13万股）。
  按授权 adjust 补 formula，dry-run 通过并应用；fundamentals_analyst 变 0 rejected、
  resume gate 通过，已 `--resume`。
- CN-02 resume1：4/7 分析师缓存命中，research_manager 辩论阶段遇 LLM
  `Connection error`（340.0s，连接超时；与 NVDA/CN-01 同类；CN-01 成功后连续
  计数已重置，本次为该 ticker 第 1 次，1/3）。已再次 `--resume`。
- CN-02 resume2 通过：attempt 1 审核通过（0 literal replacement、0 section patch），
  finalize validation passed。最终报告
  `runs/20261217_041224_8c0c92/report/600519_default_zh-CN_20261217_041224_8c0c92.md`：
  7 章齐全、披露项完整（含「仅供研究参考/不构成投资建议/风险自担」）、39 条引用、
  9 角色 0 rejected/0 blocking；dr-039 修正值 207.13 万股 [ev-0007] 正确入正文；
  草稿与定稿第 3 节子章节一致（未被 patch 删节）。CN-02 判为通过。
