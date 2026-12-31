# Round 13 测试计划（2026-12-29，10 标的：5 旧 + 5 新，§6.8.9 校验方向回归）

## 目标

在基线 commit `56b7262`、默认阻断模式（`TRADINGAGENTS_VALIDATION_BLOCKING=1`）下，按序跑 10 只标的（5 只此前已跑过 + 5 只全新），重点验证 §6.8.9 校验方向调整在更多样本上的表现。**模型使用更正（2026-12-29 主会话指示）**：后续 run 固定使用 `.env` 配置的 `workbuddy-ai/hy4.1-flash`，不再用 `--set models.quick/deep.model=auto/...` 覆盖（auto 路由部分模型不稳定）；仅 `max_tokens`/`request_timeout` 的 `--set` 可按需保留；`.env` 保持不变。首只 300432 的首次 run 与 resume 在更正前使用 `auto/deepseek-v4.1-flash`，按实际记录。

- 直接引用按证据内容与单位一致即接受，不再因单位未注册表误拒；
- 派生计算严格复算（formula/inputs/量纲/期间/容差），失败 `derived_unverified` + `reason_code`；
- 近似/阈值/方向/路径恢复/情景假设为 `partial` + warning，不阻断下游；
- 跨维度、10x/0.1x、精度造假、派生失败仍阻断；
- `validation` / `adjust` / `resume` 闭环与报告定稿在默认阻断下正常；
- 新标的覆盖全新行业/数据形态，旧标的回归确认无校验回退。

本轮只做真实 run 与校验结果记录；报告正文-证据逐项审计由主会话另行安排只读核对。

## 标的池与语言分布

固定 5 只此前已跑过 + 5 只从未跑过（已核对 `runs/*/evidence_manifest.json` 历史 ticker）：

| 序 | 分类 | 代码 | 名称/板块 | 市场/语言 | 配置 | 目的 |
|---|---|---|---|---|---|---|
| 1 | 旧 | 300432 | 富临精工 · 创业板汽车零部件 | A 股 / `zh-CN` | `config/default_cn.yaml` | Round 12 通过（BUG-R12-002 修复回归，阈值“成/成数”表达） |
| 2 | 新 | 000333 | 美的集团 · 深主板家电 | A 股 / `zh-CN` | `config/default_cn.yaml` | 全新标的，大盘家电消费 |
| 3 | 旧 | 600036 | 招商银行 · 沪主板银行 | A 股 / `zh-CN` | `config/default_cn.yaml` | 历史金融/报表压力样本，回归 |
| 4 | 旧 | JPM | JPMorgan · 美股金融 | 美股 / `en-US` | `config/default.yaml` | Round 02/11 通过，英文金融回归 |
| 5 | 新 | KO | Coca-Cola · 美股必选消费 | 美股 / `en-US` | `config/default.yaml` | 全新标的，英文消费 |
| 6 | 新 | 600276 | 恒瑞医药 · 沪主板医药 | A 股 / `zh-CN` | `config/default_cn.yaml` | 全新标的，医药行业 |
| 7 | 旧 | 000973 | 佛塑科技 · 深主板材料 | A 股 / `zh-CN` | `config/default_cn.yaml` | Round 12 通过，材料行业回归 |
| 8 | 旧 | XOM | Exxon Mobil · 美股能源 | 美股 / `en-US` | `config/default.yaml` | Round 08/11 通过，英文能源回归 |
| 9 | 新 | CAT | Caterpillar · 美股工业 | 美股 / `en-US` | `config/default.yaml` | 全新标的，英文工业 |
| 10 | 新 | PFE | Pfizer · 美股医药 | 美股 / `en-US` | `config/default.yaml` | 全新标的，英文医药 |

合计：旧 5（`300432, 600036, 000973, JPM, XOM`）/ 新 5（`000333, 600276, KO, CAT, PFE`）；A 股 `zh-CN` 5 只 / 美股 `en-US` 5 只。全部沿用默认同语言组合，不做跨语言报告。

## 分批与顺序

严格串行，一次只跑一只，顺序固定为：

```text
300432 -> 000333 -> 600036 -> JPM -> KO -> 600276 -> 000973 -> XOM -> CAT -> PFE
```

- **第 1 批（2026-12-29，今日）**：`300432 -> 000333 -> 600036 -> JPM -> KO`，目标完成 4–5 只；完成第 5 只后发 `[TEST_BATCH_DONE]` 暂停，不自行跑第 6–10 只。
- **第 2 批（2026-12-30，明日）**：`600276 -> 000973 -> XOM -> CAT -> PFE`（待主会话/用户确认后启动）。
- 今日如遇端点限流/额度不足/连续超时，按停止条件暂停，不循环重试；由主会话决定是否切换模型重试或留待明日。

## 运行模型与命令

- `.env` **保持不变**（当前 `TRADINGAGENTS_LLM_MODEL=workbuddy-ai/hy4.1-flash`、`TRADINGAGENTS_LLM_BASE_URL=http://127.0.0.1:3425/v1`、`TRADINGAGENTS_VALIDATION_BLOCKING=1`、`TRADINGAGENTS_LANG=zh-CN`），测试会话不得修改 `.env`。
- 运行模型（更正后）：固定使用 `.env` 的 `TRADINGAGENTS_LLM_MODEL=workbuddy-ai/hy4.1-flash`，命令行不再传 `--set models.quick.model=...` / `--set models.deep.model=...`。如运行时确认 `effective_config` 的 quick/deep 模型不是 `workbuddy-ai/hy4.1-flash`，暂停汇报。
- 若端点整体 429/额度不足，暂停并 `[TEST_PAUSED]`，不循环重试；未经主会话确认不得自行改用其它模型。

A 股命令（`zh-CN`）：

```powershell
.venv/Scripts/python.exe -X utf8 -m tradingagents.cli.main --lang zh-CN run --ticker <TICKER> --config config/default_cn.yaml --set models.deep.request_timeout=600 --set models.quick.max_tokens=32768 --set models.deep.max_tokens=64000
```

美股命令（`en-US`）：

```powershell
.venv/Scripts/python.exe -X utf8 -m tradingagents.cli.main --lang en-US run --ticker <TICKER> --config config/default.yaml --set models.deep.request_timeout=600 --set models.quick.max_tokens=32768 --set models.deep.max_tokens=64000
```

- 若端点显式拒绝 `max_tokens`/参数，记录错误并去掉 `max_tokens` 覆盖重试一次，把差异写入 README/matrix。
- `resume` 命令沿用对应标的市场/语言的 `--config`、`--lang` 和同一组 `--set`（`--resume <run_id>`，不带 `--ticker`）。
- 严禁并行跑两只或手动终止运行中的 run。

## 权限边界

- 允许写：`docs/test-reports/v1.0/round-13/`、`.planning/archive/round-13-test-artifacts-20261229/`（一次性测试产物归档目录；原 `tests/manual/round-13/` 已迁出 tests/，不再写入 tests/）、`runs/<run_id>/test_scripts/`。
- 禁止：改 `tradingagents/`、`config/`、`templates/`、`plugins/`、`.env`、`AGENTS.md`、`.gitignore`；手改 `runs/` 的 `outputs/`、`report/`、`raw/`；`git commit/push/tag`；设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0` 或任何 validation-only 绕过。
- 代理人工修订：仅在模型数据错误、证据明确无歧义时 `tradingagents validation --suggest-corrections` + `adjust --file --dry-run` → apply，再 `assess_resume.py` + `run --resume`（每只/每问题最多一次 resume；同一 ref 两次修订失败或证据矛盾立即暂停）。证据无法确认或需要 `--allow-unverified` 时暂停并 `[TEST_PAUSED]` 等主会话/用户确认，不强行豁免。

## 每只标的流程

1. 确认无并发 run（检查实际 python 进程与最新 run 目录，不把历史 `.run.lock` 残留当作在跑）；记录开始时间。
2. 核对 `effective_config.yaml` 中 `output.lang` 与模型档位为本计划要求（更正后固定为 `.env` 的 `workbuddy-ai/hy4.1-flash`）。
3. 执行 run 命令并等待结束，记录 `run_id`、exit code、耗时。
4. 只读检查：`tradingagents status --run-id <run_id>`、`tradingagents validation --run-id <run_id>`，检查 `outputs/report_review.json` 与 `report/`。
5. 记录通过/失败要点：
   - data_refs 分角色统计 `verified / partial / rejected / exempted`；
   - 每条 `partial` 的 `reason_code`（近似/阈值/方向/路径恢复/情景假设等）与是否合理；
   - 每条 `rejected` 的 `failure_kind` / `reason_code` / `suggestion`，并按 AGENTS.md §6.0.1 先做**失败分类**（见下方第 7 步）；
   - 派生指标复算与 `derived_unverified` 的 `reason_code`；
   - 规则 warning（含 `narrative_amount_scale`、`report_numeric_scale`、`profit_attribution` 等）与 PM attempt/verdict；
   - §6.8.9 已知非阻断观察项（英文报告中文免责声明模板、`走低/走高` 方向词、`计算方式` 派生标记、表格 `元/股` 裸数字路径）是否出现，只记录不当作新 bug。
6. 成功 → 更新 `matrix.md` / `README.md` 记录 passed。
7. 失败分类处理（**先分类、再决定路径**，规则见 AGENTS.md §6.0.1，不得一遇拒绝就改程序或用 `--allow-unverified` 绕过）：
   - **先问「ref 语义是否真的对、有没有逐字 quote/证据支持」**，再问「规则是否误判」；对 bug 报告里的 `expected`/「建议方向」先独立复核，不当作权威。
   - **模型输出错**（value/unit/quote/metric 与证据不符，或派生计算错、漏 `formula`/`inputs`）→ 优先人工修订：按 `skills/validation-triage/SKILL.md` 用 `adjust` / `adjust --file`（含 `fields` 原子改多字段）修正为证据支持的值并重新校验，记录到 `matrix.md`/`README.md`；不删证据、不手改 `runs/`。
   - **校验器误拒**（ref 语义与证据完全一致、有逐字 quote 支持但被规则拒绝）且**人工修正无法完成，或修正能绕过校验但会降低报告可信度**（如把 `-3.11` 改成 `+3.11` 才能过）→ 才改程序：写 `docs/test-reports/v1.0/round-13/bugs/BUG-R13-XXX.yaml`（必须填 `classification: validator_false_reject | derived_calc | model_error | observation` 与 `manual_adjustment_feasible: yes|no|degrades_credibility`，status=open，owner=program），`[TEST_ISSUE]` 给主会话，等 `[PROGRAM_FIXED]` 后 resume/retest 当前标的；有 open bug 时不得开始下一只；
   - 仅靠 `--allow-unverified` 才能通过、但值有确定性证据支持 → 不豁免，按上一条改程序；
   - 数据不可用/空证据 → 记录 blocked/unsupported 与缺失类型，不循环 resume；
   - 启发式 warning / 已登记观察项 → 只记录矩阵/README，不当作新 bug。
8. 结论明确后更新 `matrix.md` / `README.md` 与 `evidence/<ticker>_<date>_<model>.md`，通过 session-bridge 发 `[TEST_PROGRESS]` 给主会话，再开始下一只。

## 汇报与 handoff

- 主会话（协调/用户沟通）：`ses_d4adb78dbffeqZzu9DC2Ksc5M5`
- 代码/实现 session：`ses_d43431730ffdv4BWbVO367ZDaW`（主会话按需转交；测试 session 优先向主会话汇报 `[TEST_ISSUE]` / `[TEST_PAUSED]` / `[TEST_PROGRESS]` / `[TEST_BATCH_DONE]`，不向主会话发送密钥或完整报告正文）。
- 进度消息包含：ticker、run_id、status、exit code、耗时、data_refs 四项统计、PM attempt/verdict、bug 数、下一步。

## 停止/暂停条件

- 连续 3 次连接超时或启动失败（端点不可用/限流）；
- `stop_data_unavailable` / `stop_empty_evidence`；
- `ask_user_reanalysis` / 未修复的 `impact=analysis` 失败；
- 明确的程序 bug 未修复（必须等待 `[PROGRAM_FIXED]`）；属于「校验器误拒且人工修正不可行/会降低可信度」才开 bug，能 `adjust` 修正的先修正并记录；
- 同一 ref 两次修订失败或证据矛盾；
- 意外启用 `TRADINGAGENTS_VALIDATION_BLOCKING=0`；
- 今日完成第 5 只（`KO`）或达到人工/时间限制。

## 交付物

- `docs/test-reports/v1.0/round-13/README.md`（环境表、执行摘要、bug 与模型问题汇总、最终结论）
- `docs/test-reports/v1.0/round-13/matrix.md`（逐标的明细与 data_refs 统计）
- `docs/test-reports/v1.0/round-13/bugs/BUG-R13-XXX.yaml`（如有）
- `docs/test-reports/v1.0/round-13/evidence/<ticker>_<date>_<model>.md`（每只证据摘要）
