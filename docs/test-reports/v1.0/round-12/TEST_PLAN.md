# Round 12 测试计划（2026-12-25，A 股 `zh-CN`，Qwen 模型）

## 目标

在基线 commit `fc915ff`、默认阻断模式（`TRADINGAGENTS_VALIDATION_BLOCKING=1`）下，用 `qwen/qwen4-35b-a3b` 按序跑选定 9 只 A 股 `zh-CN` 真实 run，验证 A 股数据链路的分析师输出、data_refs/规则校验、PM 审核和 finalize 落盘表现；先测试，报告-证据一致性核对由主会话另启核对会话完成。

## 范围与顺序

严格串行，一次只跑一只：

```text
600519 -> 300750 -> 600036 -> 601138 -> 300432 -> 002959 -> 301018 -> 000973 -> 000908
```

今日只跑前 5 只（`600519 -> 300750 -> 600036 -> 601138 -> 300432`），目标完成 3–5 只；完成第 5 只后暂停，不自行跑第 6–9 只。

运行命令：

```powershell
.venv/Scripts/python.exe -X utf8 -m tradingagents.cli.main --lang zh-CN run --ticker <TICKER> --config config/default_cn.yaml --set models.deep.request_timeout=600 --set models.quick.max_tokens=32768 --set models.deep.max_tokens=49152
```

- 若 Qwen 端点显式拒绝 `max_tokens`/参数，记录错误并去掉 `max_tokens` 覆盖重试一次，把差异写入 README/matrix。
- 严禁并行跑两只或手动终止运行中的 run。

## 权限边界

- 允许写：`docs/test-reports/v1.0/round-12/`、`tests/manual/round-12/`、`runs/<run_id>/test_scripts/`。
- 禁止：改 `tradingagents/`、`config/`、`templates/`、`plugins/`、`.env`、`AGENTS.md`、`.gitignore`；手改 `runs/` 的 `outputs/`、`report/`、`raw/`；`git commit/push/tag`；设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0` 或任何 validation-only 绕过。
- 代理人工修订：仅在模型数据错误、证据明确无歧义时 `tradingagents validation --suggest-corrections` + `adjust --file --dry-run` → apply，再 `assess_resume.py` + `run --resume`（每只/每问题最多一次 resume）。证据矛盾、无法确认值或需要 `--allow-unverified` 时暂停并 `[TEST_PAUSED]`，等待主会话/用户确认，不强行豁免。

## 每只标的流程

1. 确认无并发 run（检查 `.run.lock`/残留进程），记录开始时间。
2. 执行 run 命令并等待结束，记录 `run_id`、exit code、耗时。
3. 只读检查：`tradingagents status --run-id <run_id>`、`tradingagents validation --run-id <run_id>`，检查报告与 `outputs/report_review.json`。
4. 成功 → 记录 passed（报告路径、大小/sha、data_refs 统计、validation、PM attempt/verdict、warnings）。
5. 失败 → 分类：模型输出问题按 adjust/resume；程序 bug 立即暂停并写 `bugs/BUG-R12-XXX.yaml` + `[TEST_ISSUE]`，等 `[PROGRAM_FIXED]`；数据不可用记录 blocked/unsupported，不循环 resume；启发式 warning 只记录。
6. 结论明确后更新 `matrix.md` / `README.md`，通过 session-bridge 发 `[TEST_PROGRESS]` 给主会话 `ses_d81a1b762ffeNdb5lVCjGv44ws`，再开始下一只。
7. 达到今日批次上限或提前停止条件时发 `[TEST_BATCH_DONE]`（含汇总与剩余 pending）。

## 停止/暂停条件

- 连续 3 次启动超时或端点不可用；
- `stop_data_unavailable` / `stop_empty_evidence`；
- `ask_user_reanalysis` / 未修复的 `impact=analysis` 失败；
- 明确的程序 bug 未修复（必须等待 `[PROGRAM_FIXED]`）；
- 同一 ref 两次修订失败或证据矛盾；
- 今日已完成 5 只或达到人工/时间限制。
