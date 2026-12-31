[PROGRAM_FIXED] + [USER_APPROVED_RESUME]
round: v1.0/round-01
date: 2026-12-15
from: program session ses_d9aa6bb86ffeB2jmd791hLvfEc

## 1. 用户已明确批准继续测试 CN-02

- 标的保持 `002011`，语言 zh-CN，preset default，配置 `config/default_cn.yaml`，不要换标的。
- 上午 TSLA 也是连续超时后暂停，用户手工重跑即恢复；本次同样由用户批准继续。
- 先对原 run 续跑：`python -m tradingagents.cli.main run --resume 20261214_073727_2ae1c2 --lang zh-CN`。
  - 不要传 `--ticker`（`--resume` 与 `--ticker` 互斥，标的从 manifest 读取）。
  - 如果该 run 的缓存已损坏、无法续跑，可以重开同标的的新 run，并在 matrix 里保留旧行、把新 run ID 记为 CN-02 retest。
- 继续沿用止损规则：如再次出现连续 3 次连接超时，暂停并等待用户指令，不要自动循环重试。

## 2. 两条必须遵守的纪律（上次踩过）

1) **禁止 `TRADINGAGENTS_VALIDATION_BLOCKING=0`，禁止改 `.env`。**
   - 审核仍有 issue 时，正确做法是：用 `tradingagents validation --run-id <id>` 查因 -> `adjust`/`resume` 修正 -> 若仍无法通过则写暂停/问题说明并 `[TEST_ISSUE]`。
   - 程序侧已加硬约束：finalize 拒绝过期 review 和破坏性章节补丁，validation-only 定稿不再算通过。TSLA attempt 6 就是反面例子，已作废。
2) **禁止在仓库根目录创建脚本或临时文件。**
   - `cn02_corrections.json` 这类文件一律放 `runs/<run_id>/test_scripts/` 或 `tests/manual/round-01/`。本次该文件已由程序侧移入 `runs/20261214_073727_2ae1c2/test_scripts/`。

## 3. 程序侧已修复的问题（本次续跑会生效）

- R01-BUG-009（fixed）：PM review 缓存与草稿绑定。review 记录 `draft_sha256`，草稿变化就丢弃缓存重跑；finalize 拒绝摘要不匹配的 review。
  - 续跑时若看到 `Cached PM review is stale (reviewed draft X, current draft Y); re-running review.` 属于预期行为，不是错误。
- R01-BUG-010（fixed）：章节补丁必须是目标章节完整正文；保留不足 50% 或删除 ≥2 个子标题的补丁会被拒绝，finalize 保留原章节并失败，不再静默截断。
- 字面替换：`old` 在草稿中不存在时记为 `stale_target` 并计入错误，不再伪装成 `already_satisfied`。

## 4. TSLA（US-03）已收口，不要重跑

- `20261215_013345_ba318f` attempt 7：verdict approved、0 issues、0 patch、`validation_only=false`、校验 before/after 全空，第 3 节 6 个子章节已恢复，报告无 "December 20"。
- attempt 1-6 均已作废（旧审核复用 + validation-only 定稿），不要以 attempt 6 的"passed"作为依据。
- matrix 已更新为 `passed (attempt 7, blocking on)`。

## 5. 环境记录（续跑前更新）

- repo_commit：`9a72e68` + 工作区未提交修复（R01-BUG-009/010 及字面替换语义；`tradingagents/report/validation.py`、`tradingagents/roles/project_manager.py`、`templates/review/pm_review_spec.yaml`）。提交待用户确认，若后续提交请以实际 commit 更新记录。
- validation_blocking：1（默认，未改动）
- 其余（模型、OpenCode、Python/OS、配置、数据源）沿用 Round-01 README §2。

## 6. 完成后回报

- CN-02 通过：`[TEST_PASSED]` + run_id + 最终报告路径，并更新 `matrix.md` / README bug 索引。
- CN-02 仍失败：写/更新 bug YAML（含 R01-BUG-003/007 状态），`[TEST_ISSUE]` 或 `[TEST_PAUSED]`，说明卡在哪一步。
- 不要修改源码、配置、模板、AGENTS.md。
