# v1.0 Round 08 测试矩阵（XOM 新标的端到端真实测试，zh-CN）

> 状态图例：`pending` / `running` / `passed` / `failed` / `blocked`。

| ID | Type | Scope | Status | Bugs | Evidence |
|---|---|---|---|---|---|
| R08-E1 | 首次真实 run | XOM / zh-CN / default.yaml | passed | - | run `20261218_041222_f59982`，analysts 阶段 5 rejected（预期阻断，验证门禁生效） |
| R08-E2 | 证据修订 | 22 项 adjust --file | passed | - | 3 角色全部证据确定、无 allow_unverified、status=applied、has_ref_after 齐全 |
| R08-E3 | resume 至定稿 | 2 次 resume | passed | - | resume1 暴露 research_manager 6 rejected 并修订；resume2 exit=0 报告生成 |
| R08-E4 | run.log 本地化 | 28 条 WARNING/ERROR | passed | - | 27 条 zh-CN 或已声明跳过；1 条 langchain_base 格式修复框架英文未本地化（已由 followup3 修复，见 R08-ISSUE-001） |
| R08-E5 | 产物一致性 | validation/PM/sha | passed | - | validation passed/suppressed=[]；PM section_patch 覆盖 issue 按设计放行；sha 与 count 全一致 |
| R08-FU3 | followup3 修复复核 | R08-ISSUE-001 | passed | - | F1–F4 全通过：diff/i18n parity 715/715/py_compile+34 passed/双语渲染；issue=fixed/verified；发现的 3 处 log_exception 框架遗漏由 followup4 修复 |
| R08-FU4 | followup4 复核 | R08-FU3-OBS-001 + 提示词数值规则 | passed | - | 恰 13 文件；F1–F4 全通过：3 框架 en-US 逐字一致/12-12 i18n、parity 718/718、9 模板×zh/en 渲染成功、py_compile+303 passed；OBS-001=fixed/verified，0 遗留 |

## 进度

- E1–E5：5 / 5 passed（E4 曾带 1 处覆盖遗漏，已由 followup3 修复并复核通过）
- R08-FU3：passed（R08-ISSUE-001 fixed/verified；1 轻量观察交接）
- bug：0 open / 0 程序缺陷；R08-ISSUE-001 与 R08-FU3-OBS-001 均 fixed/verified；0 观察项遗留
- 修订：22 项 manual_adjustments（sentiment 3 + fundamentals 8 + research_manager 10+1 narrative）
- run：`20261218_041222_f59982`（端到端 exit=0，报告已生成）
- 未 commit / 未 bypass / 未改 .env / 未手改 runs 产物

## 执行日志

- E1（通过/预期阻断）：首次 run exit=1，5 个 rejected（sentiment 3×value_scale_mismatch、fundamentals 2×derived_unverified），证明默认阻断生效。
- E2（通过）：`adjust --file` 修订——3 项 10x 换算；8 项派生（formula/inputs + ref-052 算术 767500→810400、ref-053 approx 25000→21660）；research_manager 10 项抄录缺陷 + 1 项 narrative FCF 191→184.72。dry-run 两次因"逐条基于原始快照校验"报假失败，真实 apply 逐条落盘全部成功。
- E3（通过）：resume1 暴露 research_manager 6 rejected（5 抄录 + 1 FCF 口径），修订后 resume2 exit=0，trader/risk_manager/report_generator/PM finalize 全部完成。
- E4（通过*）：28 条 WARNING/ERROR 中 27 条 zh-CN 或已声明跳过（canonical/langchain 截断/PM 审核框架/debate/validation 汇总全中文；机器 token 与模型 contract 错误串保留英文符合 §4/§8.1）。1 条 `langchain_base` 格式修复框架句英文未本地化 → 轻量 [TEST_ISSUE] 交接。
- R08-FU3（通过）：followup3 修复复核 F1–F4 全通过，`langchain_base` 格式修复框架已本地化（zh/en +6 key、parity 715/715、py_compile+34 passed、双语渲染逐字一致），R08-ISSUE-001=fixed/verified（见 issue-001-fix.md）；发现的 3 处 log_exception 框架前缀未迁移（异常路径、真实 run 未触发）→ R08-FU3-OBS-001 轻量交接。
- R08-FU4（通过）：followup4 离线复核 F1–F4 全通过，改动文件恰 13；3 处 log_exception 框架迁 i18n（en-US 逐字一致、全文件 12/12 框架 i18n），R08-FU3-OBS-001=fixed/verified；提示词数值单位规则加固（9 模板×zh/en 渲染成功、规则齐全靠前、pm_review 沿用既有 schema、data_refs 契约无冲突）；py_compile+303 passed（排除本地既有缺陷 test_report_generation.py）；0 遗留（见 followup4-verify.md）。
- E5（通过）：PM section_patch（4.1 节 FCF 口径）覆盖 high/analysis issue，`_issue_addressed` 按 section 重叠判定已覆盖、按设计不阻断；validation.status=passed、suppressed=[]；final.md sha `b5aea490…`=full_sha256，body_sha256 `ee7a62ed…`，adjustment_log.count=22=manual_adjustments 总数；报告结构 1–7 章 + 修订附录、免责声明、分析倾向、28 条引用、无禁用词。
