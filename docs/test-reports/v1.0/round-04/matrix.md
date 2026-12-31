# v1.0 Round 04 测试矩阵（交叉语言专项）

> 状态图例：`pending` / `running` / `passed` / `failed` / `blocked` /
> `unsupported`。本轮验证交叉语言输出，不扩新标的。

| ID | Market | Ticker | Lang | Preset | Config | Run ID | Status | Bugs | Final report |
|---|---|---|---|---|---|---|---|---|---|
| R04-XL-01 | US | NVDA | zh-CN | default | `config/default.yaml` | `20261217_054916_846941` | passed | - (adjust: formula) | `runs/20261217_054916_846941/report/NVDA_default_zh-CN_20261217_054916_846941.md` |
| R04-XL-02 | A-share | 600036 | en-US | default | `config/default_cn.yaml` | `20261217_063804_150769` | passed | BUG-R04-001/002/003 (fixed) | `runs/20261217_063804_150769/report/600036_default_en-US_20261217_063804_150769.md` |

## 进度

- 美股完成：1 / 1
- A 股完成：1 / 1
- 交叉语言报告：2 / 2
- bug：0 open / 3 fixed

## 备注

- 本轮在 Round 03 数据核查（`round-03/data-audit.md`）完成后启动。
- 备选标的：R04-XL-01 可改用 JPM，R04-XL-02 可改用 600519；更换须在 `README.md` 记录。
- 严格串行、默认阻断、每个 run 加 `--set models.deep.request_timeout=600`。

## 执行日志

- R04-XL-01（NVDA / default.yaml / `--lang zh-CN`）run `20261217_054916_846941`：
  证据采集成功（29 条，yfinance+FRED+reddit+stocktwits，无代理问题）。分析师阶段
  sentiment_analyst 2 个 ref 被拒：`dr-01 news_article_count`（20 篇，quote 含
  `start_date=` 触发 `_quote_has_calculation` 误判派生）、`dr-12 reddit_subreddits_covered`
  （3 个，证据只列名称无数字 3）。按授权 adjust 补 `formula`（count(articles) /
  count(subreddits)），dry-run 通过并应用，sentiment_analyst 转 partial / 0 rejected，
  resume gate 通过，已 `--resume`。
- R04-XL-01 resume1 通过：attempt 1 审核 approved（0 patch / 0 replacement），finalize
  validation passed。语言专项核查：最终报告中文（CJK 76%）、7 个中文章节标题、
  披露项中文（免责声明/不构成投资建议/风险自担，措辞「仅供研究参考」）、情景分析
  已标注、引用 `[ev-XXXX]` 合规（含多 ID 同括号）、单位中文（亿美元/美元），
  角色 narrative 中文（research 88% / risk 87%，无语言漂移 warning）、无英文标题/
  披露残留；9 角色 0 rejected/0 blocking、57 引用。XL-01 判为通过。
- R04-XL-02（600036 / default_cn.yaml / `--lang en-US`）：证据采集 28 条成功，
  分析师阶段因 8 个 ref 被拒 + 1 条阻断规则停止（news 4 个 亿元→billion 10x
  单位错误、sentiment dr-13 派生计数缺 formula、fundamentals DR-013/018 取错
  期间值、DR-034 hold_ratio 相加触发 holder_concentration_method）。按授权用
  `adjust --file`（`fix_xl02_all.json`，12 项）修正后 4 角色 rejected=0、阻断
  解除，resume gate=true。另发现 en-US i18n 缺 `providers.akshare.news.*`
  key（BUG-R04-001，已由程序会话修复，对已采集证据不可追溯）。
- R04-XL-02 resume1：9 角色全部跑通（0 rejected/0 blocking），PM review attempt 1
  检出 10 个 impact=analysis 10x 单位错误并给出 7 条正确 literal_replacements，
  但 finalize 失败：draft 用 U+202F（窄不换行空格，53 处）分隔数字与单位，
  PM 的 `old` 用普通空格，7 条替换全部 stale_target，10 个分析级问题未解决。
  依规则 impact=analysis → 停止，不 loop-resume，不手改产物。BUG-R04-002
  已上报程序会话（`[TEST_ISSUE]`，待修 PM review prompt 或替换匹配归一化）。
- BUG-R04-002 已由程序会话修复：literal replacement 匹配归一 U+202F/NBSP 等
  Unicode 空格与 Markdown 强调标记（回映原文偏移，不破坏格式），stale_target
  对真正不存在的文本仍生效；PM review prompt 要求 `old` 逐字复制草稿。
  回放 attempt 1 的 7 条 literal_replacements 全部 applied。
- BUG-R04-002 修复独立复核通过：7/7 替换 applied，`230 billion`→`23 billion`、
  `263.04 billion`→`26.304 billion` 等 10x 错误全部消除。用户选择「用现有审核重跑
  finalize（不做 fresh LLM review）」。但确定性模拟 finalize 门禁发现新阻断
  （BUG-R04-003）：`analysis_issues`（10 个 impact=analysis）过滤不调用
  `_issue_addressed`，与 `unresolved_high` 不同——即便 10 个问题都已通过 applied
  替换的 `fixes_issues` 全部解决，`analysis_issues` 仍为 10 且默认阻断下 finalize
  仍追加「analysis-impacting ... re-analysis」错误而失败。依规则停止、不 loop-resume、
  不手改产物、不用全局 bypass。BUG-R04-003 已上报（`[TEST_ISSUE]`，待程序修门禁）。
- BUG-R04-003 已由程序会话修复：`finalize_report()` 的 `impact=analysis` 门禁改为与
  `unresolved_high` 一致，调用 `_issue_addressed()`；已被 applied section patch /
  literal replacement（`fixes_issues` 或问题描述中的 `old`）覆盖的 analysis 问题不再
  阻断定稿，未覆盖的问题仍失败。用真实缓存 review 回放：10 issues / 7 applied /
  unresolved_high=0 / unresolved_analysis=0，`230 billion CNY` 归零。待测试会话
  重跑 finalize/resume 并核查最终英文报告。
- R04-XL-02 最终通过：用缓存 review 重跑 finalize（attempt 2，status=passed，
  validation.after=[]，7 条 literal_replacements applied，0 section patches），
  resume exit=0。最终报告 `runs/20261217_063804_150769/report/600036_default_en-US_20261217_063804_150769.md`
  （25198 bytes）。语言核查：正文 CJK 0.40%（45 个字符为 PM 修复保留的「亿元」注释
  与新闻段中文媒体专名）、7 个英文编号标题、英文免责声明与全部披露项、无中文披露
  残留、无 i18n raw-key 泄漏、97 个方括号引用（含合法多 ID 组）/40 条 manifest
  citations、英文单位（billion/CNY/million）、9 角色 0 rejected/0 blocking、无
  语言漂移 warning、角色 narrative CJK 0–3%。10 个 亿元→billion 10x 错误全部修正
  （230→23、263.04→26.304 等）。Round 04 交叉语言专项完成：2/2 passed，3 bugs fixed，
  0 open。
