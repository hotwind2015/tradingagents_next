# v1.0 Round 06 测试报告（发版前代码检查验证 + 重新跑一遍 ORCL）

> 状态：已完成（2026-12-18，6/6 检查项 passed，0 open bug）。代码 session（`ses_d7917ccdeffeC8YGKmAP47MOAS`）
> 完成 v1.0 发版前 i18n 输出一致性专项 + 报告修订日志豁免行展示修正，31 文件改动
> 在工作区完成验证（未 commit/push/tag，提交由主 session 执行）。测试侧独立验证 A（代码检查与回归）+ B（新建
> ORCL run 端到端展示效果）。旧 run `20261217_143746_6b34b4` 只读、不修改。

## 1. 目标

- A：独立审阅 31 文件 diff，确认 i18n 迁移只改用户可见文案来源，未改变异常类型、
  错误语义、退出码、校验逻辑、默认阻断策略、数据格式；复核双语言 catalog 一致性、
  CLI 离线行为、定向测试与豁免行展示修正。
- B：通过正常 CLI 新建一次 ORCL run（zh-CN、与 Round 05 相同配置/预置），完整走
  pipeline 直到最终报告，核查新的"人工确认豁免"行展示与产物一致性；不改旧 run。

## 2. 环境记录

| 字段 | 值 |
|---|---|
| 测试日期 | 2026-12-18 |
| 测试 session ID / agent / 模型 | `ses_d7e94a5c7ffeD3RDsnhTAOb4JJ` / build / `WorkBuddyBridge/hy4flash-free` |
| 代码 session ID / agent / 模型 | `ses_d7917ccdeffeC8YGKmAP47MOAS` / build / `WorkBuddyBridge/hy4flash-free` |
| 主 session（汇报目标） | `ses_d81a1b762ffeNdb5lVCjGv44ws` |
| Python / OS | `3.12.9`（`.venv`）/ Windows |
| 配置 | `config/default.yaml`（recipe `full_migration_v2` 2.0，美股） |
| run 语言 | `--lang zh-CN` |
| 分析运行模型 | `openai/nvidia/nemotron-3-ultra-550b-a55b`（以 effective_config / run.log 为准） |
| 校验模式 | `TRADINGAGENTS_VALIDATION_BLOCKING=1`（`.env` 未改） |
| 运行参数 | `--set models.deep.request_timeout=600` |
| 数据源 | yfinance + FRED（美股） |

## 3. A. 代码检查与回归

### A1 git diff 审阅（31 文件，+762 / -221）

- 重点文件：`tradingagents/run/adjustments.py`（26 处消息本地化）、
  `tradingagents/report/adjustment_log.py`（豁免行展示修正）、
  `tradingagents/cli/commands/{adjust,validation,evidence,feedback}.py`、
  `tradingagents/run/{data_router,orchestrator,registry,role_runner,run_lock}.py`、
  `tradingagents/llm/*`、`tradingagents/evidence/*`、`tradingagents/validation/*`、
  `tradingagents/config/loader.py`，以及 `i18n/{zh-CN,en-US}.yaml` 与 3 份 docs。
- 结论：**全部改动均为用户可见文案来源迁移**（硬编码字符串 → `i18n.t()` /
  `get_i18n().t()`），异常类型（ValueError / FileNotFoundError / KeyError / TypeError /
  IntegrityError / ImportError）、错误语义、退出码、校验逻辑、默认阻断策略、数据格式
  均未改变。`adjust.py` 的双门槛（`allow_unverified` 需 `confirmed=true`）、
  `unknown_evidence` 不可豁免、`ref_after` 快照逻辑代码路径原样保留，仅消息本地化。
- 豁免行修正：`_LABELS` 新增 `unchanged`（zh-CN `未修改（保留原值）` / en-US
  `Unchanged (original kept)`），`_manual_adjustment_rows()` 对
  `status=manual_override` 行把"修订后内容"从重复原值改为该文案；"原内容"仍为原值。

### A2 i18n 一致性（独立 AST 审计）

- `tests/manual/round-06/i18n_audit.py`（测试侧独立脚本）：
  - zh-CN / en-US 各 **669** key，key 集合完全一致（missing_in_en=0 / missing_in_zh=0）。
  - 非字符串叶子 0；占位符不匹配 0；raw key / `Missing translation key` 泄漏 0。
  - 源码 132 个 .py 文件中 391 个 key 引用全部可在 catalog 解析（unknown=0）。
- CLI 规范：`tradingagents/cli/commands/*.py` 中无 `get_i18n()`；所有 `run_*` 命令
  函数签名显式带 `i18n: I18n`。
- CLI 离线抽查（`tests/manual/round-06/cli_spotcheck.py`，8 例）：

| 用例 | lang | 退出码 | 结果 |
|---|---|---|---|
| `adjust --help` | zh-CN / en-US | 0 / 0 | 帮助文案本地化 |
| `validation --help` | zh-CN / en-US | 0 / 0 | 描述本地化（汇总 vs Summarize） |
| `adjust --file` 双门槛错误 | zh-CN / en-US | 1 / 1 | `修正失败：第 1 项修正设置了 allow_unverified，但未设置 confirmed=true` / `Adjustment failed: adjustment #1 sets allow_unverified without confirmed=true` |
| `validation` 缺 outputs 目录 | zh-CN / en-US | 1 / 1 | `读取校验结果失败：输出目录不存在：...` / `Failed to read validation results: Outputs directory not found: ...` |

退出码与语义与迁移前一致，未改变门禁行为。

### A3 定向测试

- `py_compile`：31 文件中的 27 个 .py 全部通过（无失败）。
- pytest（目标套件）：`tests/evidence tests/run tests/validation tests/cli
  tests/report/test_adjustment_log.py tests/report/test_literal_replacements.py
  tests/roles tests/llm` → **254 passed in 33.91s**（与代码 session 基线一致）。
- 无既有无关失败出现。

### A4 豁免行展示专项

- `tests/report/test_adjustment_log.py`：**12 passed**。
- `test_manual_override_with_unchanged_value_is_disclosed_as_exemption` 明确断言：
  zh-CN 原值 `24.4 billion USD` **仅出现一次**、`未修改（保留原值）`、`人工确认豁免`、
  原拒绝 `value_not_found`、人工理由；en-US `Unchanged (original kept)` /
  `Manual exemption` 且原值仅一次。不再出现 old/new 两个相同值。
- 文档抽查一致：`docs/manual-review.zh-CN.md` §3.2.2 / §4、
  `docs/validation-guide.zh-CN.md` §10.2、`docs/i18n-output-audit.zh-CN.md` §6 均说明
  "原内容=原值、修订后内容=未修改（保留原值）/Unchanged (original kept)、old==new 仍披露"。

## 4. B. 重新跑 ORCL 端到端

### B1 新 run 与修正过程

- 新 run `20261218_025451_bd7d07`（zh-CN、`config/default.yaml`、recipe `full_migration_v2`，
  `--set models.deep.request_timeout=600`，默认阻断，`.env` 未改），通过正常 CLI 新建，
  未复用/resume 旧 run `20261217_143746_6b34b4`。
- 首次 `run` exit=1：analysts 阶段 3 个**新** data_refs rejected，均非 Round 05 用户确认事实，
  按约束发 `[TEST_PAUSED]`（handoff `ho-20261218-r06-dr09-dr10-dr11`）暂停等待确认。证据原文
  逐一核实：
  1. `sentiment_analyst dr-09` `reddit_subreddits_covered`=3.0，`value_not_found`，ev-0028 原文
     `subreddits` 列表确含 3 项，机器无法统计列表元素。
  2. `news_analyst dr-10`=638 亿美元 `value_scale_mismatch`，ev-0027 原文 `$638 billion`
     =6380 亿美元（少写一个 0）。
  3. `news_analyst dr-11`=300 亿美元 `value_scale_mismatch`，ev-0027 原文 `$300 billion`
     =3000 亿美元（少写一个 0）。
- 用户确认"全部按建议处理"后，`adjust --file`（`round06_adjust.json`）dry-run + 应用成功：
  dr-10→6380、dr-11→3000（证据支持的常规修正）；dr-09 逐项人工确认豁免
  （`confirmed=true`+`allow_unverified=true`）。validation 全局 rejected=0；assess_resume
  `resume_allowed=true` / `blocked_roles=[]` / blocking=1。
- resume 第 1 次 exit=1：PM review 模型输出 literal replacement #6 `new` 为空，一次格式修复后
  仍失败，平台正确拒绝（符合规范，非程序 bug）；attempt 001 failed，无有效缓存。
- resume 第 2 次 exit=0：PM review attempt 2（rr-0002）approved / validation.after=[]；
  最终报告 `report/ORCL_default_zh-CN_20261218_025451_bd7d07.md`（20498 bytes）。

### B2 最终核查（证据 `tests/manual/round-06/final_verification.txt`，全部通过）

| 检查项 | 结果 |
|---|---|
| PM review | attempt 1 failed → attempt 2 approved；validation.after=[] |
| `full_sha256` | `1bd1102b...` 三处一致（report_review / review_history.final / 磁盘实际文件） |
| `body_sha256` | `0e9cea7c...` 两处一致（= `strip_adjustment_log(final).rstrip()`） |
| 豁免行展示 | 附录恰 1 行 `人工确认豁免`（dr-09）：原内容=`3.0 subreddits`（原值一次），修订后内容=`未修改（保留原值）`，原因保留 `value_not_found` + 人工理由；`adjustment_log.md` 同步 |
| 全部角色 rejected | 0（sentiment_analyst exempted=1，dr-09）；全局 validation exit=0 |
| 旧 run 未变 | 6 个基线文件 SHA 全匹配，mtime 均早于新 run 启动；Round 06 全程未触碰 |

> 说明：Round 05 的 `24.4 billion USD` / `5.0 个` 在本次新 run 未复现（模型未生成对应错误
> 引用），故新 run 无这两行豁免；新展示行为（原值一次 + `未修改（保留原值）` /
> `Unchanged (original kept)`）由 A4 单测 `test_adjustment_log.py`（12 passed）充分覆盖，
> 并由新 run 真实 dr-09 豁免行再次佐证。stocktwits 403 为可选缺口，报告已披露。

## 5. 结论

- **Round 06 通过（6/6 检查项 passed，0 open bug）**。
- A 部分：31 文件 diff 全部为文案来源本地化，未改变异常类型/错误语义/退出码/校验逻辑/
  默认阻断/数据格式；i18n 双 catalog 669/669 key 一致、0 泄漏；CLI 8 例双语退出码一致；
  py_compile 27 文件全过、pytest 254 passed；豁免行展示 12 passed。
- B 部分：新建 ORCL run 端到端通过默认阻断 + 用户确认的逐项豁免/证据修正路径完成，最终报告
  attempt 2 approved，豁免行新展示与产物一致性全部符合预期，旧 run 未被修改。
- 无程序缺陷，未开 bug YAML；无 git commit/push/tag；`.env` 未改；未手工编辑任何 run 产物。

