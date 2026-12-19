# v1.0 Round 09 测试报告：ORCL 提示词数值单位规则加固效果验证（zh-CN）

> 状态：**abandoned**（2026-12-19 用户决定放弃本次 run，不续跑、不标记通过）。2026-12-18 run `20261218_084016_af7fa7` 在 analysts 阶段因 **Connection error**（网络中断）中止，非 data_refs 阻断、非程序 bug；当时记录为 [TEST_PAUSED]，保留 run 目录待评估；用户 2026-12-19 决定不续跑，run 目录保留供复盘。未 commit。

## 1. 目标与环境

- 目标：新建 ORCL zh-CN 端到端真实 run，验证 followup4 提示词数值单位规则加固后首轮 data_refs 10x/scale 错误是否较 Round 06 新 run（`20261218_025451_bd7d07`）减少；核查日志本地化不回退。
- 基线：HEAD `bbc7301`，工作区干净；`.env` blocking=1；未 bypass / 未改 .env / 未手改 runs / 未 commit。
- 命令：`--lang zh-CN run --ticker ORCL --config config/default.yaml --set models.deep.request_timeout=600`（默认阻断）。
- 新 run_id：`20261218_084016_af7fa7`；证据 29 个（11 个必需类型全齐）；stdout `tests/manual/round-09/ORCL_new.stdout.log`。

## 2. 中止明细

| 项 | 值 |
|---|---|
| 中止阶段 | analysts（分析师阶段，未完成 fundamentals_analyst） |
| 直接原因 | `FUNDAMENTALS_ANALYST[LLM] 第 2 次请求失败，耗时 340.2s: Connection error.`（16:54:18） |
| 终端输出 | `运行失败：Connection error.`（exit=1） |
| 已完成角色输出 | `market_analyst.json`、`sentiment_analyst.json`、`news_analyst.json`、`orchestration_plan.json` |
| 未完成 | `fundamentals_analyst`（无输出）、下游 research/trader/risk/report 未开始 |
| 非阻断原因 | 非 data_refs 门禁阻断；证据齐全、无 provider 失败类型、无 critical 缺口 |

## 3. resume 评估（`skills/run-audit/scripts/assess_resume.py`，证据 `tests/manual/round-09/resume_assessment.txt`）

```
phase=analysts  status=in_progress  next_action=run_analysts
resume_allowed=true  recommended_action=adjust_then_resume
blocked_roles=[sentiment_analyst]
evidence: 29 files, 11/11 required types present, 0 missing/critical/empty
validation_blocking: "1" (safe)
```

- 可 resume；但 sentiment_analyst 有 10 个 rejected data_refs，须先 `adjust` 再 `--resume`（按 run-audit 建议）。
- 本次未执行 adjust / resume / 重试（遵循网络中断暂停规则）；留待明天评估。

## 4. 首轮 data_refs 10x/scale 错误统计与对比（观察性，样本有限）

### 4.1 Round 06 基线（`20261218_025451_bd7d07`，已定稿）
- 首轮 analysts 共 **4 项 adjustment**，其中 **2 个 10x scale 错误**（均在 news_analyst）：
  - dr-10：`$638 billion backlog` → 报告 638 亿美元（应 6380），修正 638→6380。
  - dr-11：`$300 billion OpenAI deal` → 报告 300 亿美元（应 3000），修正 300→3000。
- 另 1 项 sentiment 列表计数（dr-09：subreddits 3 项）、1 项报告字面替换；attempt 2 approved。

### 4.2 Round 09 本次（部分 run，仅 3 个分析师完成）
- market_analyst：0 rejected（partial，10 warning）；news_analyst：0 rejected（partial，14 warning）。
- **sentiment_analyst：10 rejected**，其中 **7 个 `value_scale_mismatch`（全为 billion→亿美元 10x 错误）** + 3 个 `value_not_found`：

| ref | metric | 报告值 | quote 原文 | 正确值（suggestion） |
|---|---|---|---|---|
| dr-002 | 积压订单规模 | 638 亿美元 | `$638 billion backlog` | 6380 亿美元 |
| dr-003 | 积压订单_备选表述 | 600 亿美元 | `backlog topped $600 billion` | 6000 亿美元 |
| dr-004 | OpenAI 合同规模 | 300 亿美元 | `$300 billion OpenAI deal` | 3000 亿美元 |
| dr-005 | OpenAI 计算合同欠款 | 750 亿美元 | `owes about $750 billion` | 7500 亿美元 |
| dr-007 | 云基础设施营收 | 10 亿美元 | `Oracle cloud infrastructure: $10.0B` | 100 亿美元 |
| dr-008 | 总营收 | 22.1 亿美元 | `Total revenue $22.1B` | 221 亿美元 |
| dr-023 | 单吉瓦年化营收 | 16 亿美元 | `$16 billion of annual revenue per gigawatt` | 160 亿美元 |

- 3 个 `value_not_found`：dr-010（Appaloosa `1.25M shares`，单位表达 "百万股" 与 quote 的 `1.25M` 未匹配）、dr-014（subreddits 列表长度 3，机器无法数列表元素）、dr-024（`five data-center sites` 英文数词 five→5）。

### 4.3 观察结论（谨慎，单次部分 run）
- **10x 错误本次未减少**：Round 06 为 2 个（news_analyst），本次仅 sentiment_analyst 首轮即 **7 个**；且 Round 06 已出现的 `$638 billion→638`、`$300 billion→300` **同类错误再次出现**。
- 但注意：① 本次 run 因网络中断未完成（fundamentals/research/report 未跑），非完整端到端；② 两次错误出现在不同角色（news vs sentiment）、不同 LLM 采样；③ 单次 run 样本有限。故只能作为**警示性观察**，不能定论提示词规则无效；建议完整 run 后再综合评估，或考虑规则是否未对该角色/提示路径生效。
- 所有 7 个 scale 错误的 quote 逐字、evidence_ids 齐全、`suggestion_adjustment` 给出明确正确值 → 属"证据值明确无歧义"，可按用户规则在明天 `adjust --file`（`allow_unverified=false`）；3 个 `value_not_found`（列表计数、数词、M 单位）属歧义/人工确认类，需用户确认或 `allow_unverified`，本次不动。

## 5. run.log 本地化审计（部分，证据 `tests/manual/round-09/runlog_audit_partial.out`）

- 87 行日志、8 条 WARNING/ERROR；**硬编码英文句子命中 0**（VERDICT PASS）。
- 已确认本地化未回退：canonical 信封告警（3 条 zh-CN）、`langchain_base` 工具输出截断（zh-CN）、`llm_request_failed` 框架（`FUNDAMENTALS_ANALYST[LLM] 第 2 次请求失败，耗时 …`，followup3 key 生效）。
- followup4 A 部分 3 新 key（output_repair_still_invalid / tool_execution_failed / output_repair_request_failed）本次 run 路径未触发（无对应日志），无回退证据亦无异常。
- 机器 token（`value_scale_mismatch`/`value_not_found`/`warning`）保留英文，符合预期；无 raw key 泄漏。

## 6. 结论与交接（2026-12-19 更新）

1. **用户 2026-12-19 决定放弃本次 Round 09 run**：不执行 adjust / resume / 重试，不将 Round 09 标记为通过；Round 01–08 已通过，发版门禁不受影响。run `20261218_084016_af7fa7` 保留在 `runs/` 供复盘，未修改。
2. 首轮观察作为有限样本警示记录：提示词数值规则加固后 sentiment_analyst 仍出现 7 个 billion→亿美元 10x 错误及 3 个 value_not_found；7 个 scale 错误的 quote 逐字、evidence_ids 齐全、suggestion 明确（证据值无歧义），3 个 value_not_found 属歧义/人工确认类。提示词规则保留现状，仍由 `data_refs` 校验闸门拦截（用户 2026-12-18 决定不再继续调提示词）。
3. 日志本地化无回退（8 条 WARNING/ERROR 0 英文句子命中，机器 token 保留英文）。
4. 证据目录：`tests/manual/round-09/`（baseline_round06 / ORCL_new.stdout.log / rejected_dump / sentiment_rejected_full / resume_assessment / runlog_audit_partial 等）。
