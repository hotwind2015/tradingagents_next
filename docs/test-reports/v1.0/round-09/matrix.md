# v1.0 Round 09 测试矩阵（ORCL 提示词数值规则加固效果验证，zh-CN）

> 状态图例：`pending` / `running` / `passed` / `failed` / `paused` / `blocked` / `abandoned`。

| ID | Type | Scope | Status | Bugs | Evidence |
|---|---|---|---|---|---|
| R09-0 | 基线提取 | Round06 ORCL 10x 基线 | passed | - | 2 个 10x（638/300 亿美元），4 项 adjustment |
| R09-1 | 新建 run | ORCL zh-CN / default.yaml | abandoned | - | run `20261218_084016_af7fa7`，analysts 阶段 Connection error（340.2s）中止；用户 2026-12-19 决定放弃，不续跑 |
| R09-2 | 10x 对比观察 | 首轮 data_refs | abandoned* | - | 本次仅 3 分析师完成：sentiment 7 个 scale+3 not_found；较 Round06 2 个未减少（部分 run、样本有限，警示性观察） |
| R09-3 | 修订与 resume | adjust + resume | not_run | - | 用户决定放弃本次 run，不执行 adjust/resume |
| R09-4 | 最终产物 | validation/PM/sha | not_run | - | 未完成（下游未跑） |
| R09-5 | 日志本地化 | run.log WARNING/ERROR | passed（部分） | - | 8 条 0 英文句子命中；canonical/截断/llm_request_failed 均 zh-CN，无 raw key；followup4 3 key 路径未触发 |
| R09-6 | 报告与索引 | README/matrix/v1.0 | done | - | 本文件与 README 已写，v1.0 索引已更新为 abandoned |

## 进度

- R09-0 passed；R09-5 部分 passed；R09-6 done；R09-1/2 abandoned；R09-3/4 not_run。
- bug：0 open / 0 程序 bug；1 外部事件（Connection error 网络中断）。
- 警示观察：提示词规则加固后首轮 10x 错误本次未减少（sentiment 7 个），样本有限，不定论。
- run `20261218_084016_af7fa7` 保留在 `runs/` 供复盘，未续跑；未 commit / 未 bypass / 未改 .env / 未手改 runs。

## 执行日志

- R09-0（通过）：提取 Round 06 新 run 基线——news_analyst dr-10/dr-11 两处 billion→亿美元 10x（638→应6380、300→应3000），共 4 项 adjustment、attempt 2 approved。
- R09-1（paused）：新建 ORCL run `20261218_084016_af7fa7`，证据 29 个全齐；16:48 进入 fundamentals_analyst，16:54 第 2 次 LLM 请求 Connection error（340.2s），exit=1；已落盘 market/news/sentiment 三角色输出，fundamentals 未完成。
- R09-2（paused*）：首轮对比——market/news 0 rejected；sentiment 10 rejected（7×value_scale_mismatch billion→亿美元 10x + 3×value_not_found）。Round06 的 2→本次 7（仅部分 run），`$638B/$300B` 同类错误重现 → 警示性观察，不定论规则无效。
- R09-3（pending）：run-audit 评估 resume_allowed=true、adjust_then_resume、blocked_roles=[sentiment_analyst]；7 个 scale 错误证据明确可 adjust（allow_unverified=false），3 个 not_found 属歧义需用户确认；本次不动，待明天。
- R09-5（部分通过）：8 条 WARNING/ERROR 0 英文句子命中，canonical/截断/`llm_request_failed` 框架均 zh-CN，机器 token 保留英文；followup4 3 新 key 路径未触发。
