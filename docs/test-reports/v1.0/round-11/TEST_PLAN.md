# Round 11 测试计划（2026-12-23，美股 en-US，NVIDIA 模型）

## 目标

在基线 commit `cf57564`（默认阻断）上，用 `nvidia/nemotron-3-ultra-550b-a55b` 按序跑 13 只美股 `en-US` 真实 run，验证金额量级（x10）、data_refs/规则校验、PM 审核与 finalize 门禁，并记录模型侧与程序侧问题。

## 范围与顺序

严格串行，一次只跑一只：

```text
AAPL -> AMZN -> DRI -> FUTU -> GS -> INTC -> JNJ -> JPM -> NVDA -> ORCL -> SPCX -> TSLA -> XOM
```

运行命令：

```powershell
.venv/Scripts/python.exe -X utf8 -m tradingagents.cli.main --lang en-US run --ticker <TICKER> --config config/default.yaml --set models.deep.request_timeout=600
```

不跑港股、不跑 A 股、不跑 ANT；不动 `runs/20261223_054041_c914c4` 及其他历史 run。

## 权限边界

- 允许写：`docs/test-reports/v1.0/round-11/`、`tests/manual/round-11/`、`runs/<run_id>/test_scripts/`。
- 禁止：改 `tradingagents/`、`config/`、`templates/`、`plugins/`、`.env`、`AGENTS.md`、`.gitignore`；手改 `runs/` 的 `outputs/`、`report/`、`raw/`；`git commit/push/tag`；设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0` 或任何 validation-only 绕过。
- 代理人工修订：证据无歧义时 `tradingagents validation --suggest-corrections` + `adjust --file --dry-run` → apply；解析/单位词表受限但证据可确认值时按 V-005 写 `confirmed: true` + `allow_unverified: true`（仅对应 ref，写清 reason 与证据）；同一 ref 两次失败或证据矛盾/无法确认 → 停止并 `[TEST_PAUSED]`。

## 每只标的流程

1. 确认无并发 run；记录开始时间。
2. 执行 run 命令，等待完成，记录 exit code、run_id、报告路径。
3. 运行 `tradingagents status --run-id <run_id>` 与 `tradingagents validation --run-id <run_id>`（只读）。
4. 成功 → 记录 passed（报告路径、大小/sha、validation、PM review verdict）。
5. 失败 → 分类：
   - 模型输出问题 → `validation` / `adjust --file` + `assess_resume.py` + `run --resume`（每批最多一次 resume）。
   - 程序 bug（校验误报/漏报尤其金额 x10、崩溃、状态机/缓存/resume、报告/模板/i18n 泄漏、provider/canonical、skills/triage 脚本）→ 立即暂停，写 `bugs/BUG-R11-XXX.yaml`，`[TEST_ISSUE]` 给 `ses_d81a1b762ffeNdb5lVCjGv44ws`，等 `[PROGRAM_FIXED]` 后 resume/retest 当前标的。
   - 数据不可用 → 记录 blocked/unsupported，不循环 resume。
   - 启发式 warning → 记录矩阵/README，不当作 bug。
6. 结论明确后更新 `matrix.md` / `README.md`，通过 session-bridge 汇报阶段进度，再开始下一只。

## 停止条件

- 连续 3 次连接超时；
- `stop_data_unavailable` / `stop_empty_evidence`；
- `ask_user_reanalysis`（`impact=analysis`）；
- 明确程序/配置/模板问题；
- 同一 ref 两次修订失败或证据矛盾；
- 意外启用 `TRADINGAGENTS_VALIDATION_BLOCKING=0`。
