# 600519 首跑记录（20261225_014202_18aa91）

- 开始：2026-12-25 09:41:57；结束：10:08:09；耗时 1571.7s；exit code 1。
- 命令：`--lang zh-CN run --ticker 600519 --config config/default_cn.yaml --set models.deep.request_timeout=600 --set models.quick.max_tokens=32768 --set models.deep.max_tokens=49152`。
- 证据：28 条（9 个必需类型齐全；`akshare_kline` 的 `em` 源触发 300s 冷却 Push2RateLimitError，已由 sina/kline 补齐）。
- 分析角色完成 3/7：`market_analyst`、`sentiment_analyst`、`news_analyst`（`news_analyst` 发生 1 次有界格式修复后通过）。
- 只读校验：`market_analyst` 18 verified / 15 partial / 0 rejected（29 warnings）；`sentiment_analyst` 16/1/0（2 warnings）；`news_analyst` 34/9/0（22 warnings）。无阻断。
- 失败点：`fundamentals_analyst` 响应被 `max_tokens` 截断（`fundamentals_analyst response was truncated by max_tokens; increase max_tokens or reduce the prompt/response size`）；工具 `get_evidence_fields` 输出曾分别从 487383 / 119926 tokens 截断适配上下文窗。
- 分类：模型输出规模问题（Qwen 在 A 股大财报 CSV 上输出超长），非程序 bug；按 Round 11 TSLA 同类处理，以运行时 `--set models.deep.max_tokens=65536`（仅单次覆盖，不改配置）resume 一次；`assess_resume.py` 返回 `resume_allowed=true`、`recommended_action=resume`。

## 第二次运行（resume 1，deep.max_tokens=65536）

- 10:09:22 启动；`fundamentals_analyst` 完成输出（发生 1 次有界格式修复），data_refs 10 verified / 84 partial / 1 rejected / 0 exempted。
- 唯一拒绝：`r48 合同负债` `value_not_found`，模型值 `2084857444.75 元` vs `ev-0001` CSV `20260930` 行 `合同负债=2084485744.75`（数字换位）；`--suggest-corrections` 归入 `manual_review`（0 自动修正）。
- 分类：模型数据抄录错误，非程序 bug；`assess_resume` 返回 `adjust_then_resume`。
- 代理人工修订（全 `confirmed=false, allow_unverified=false`）：`adjust --file` 三步（因 dry-run 对同 ref 非累积，见 Round 11 记录）：
  1. `adj-0001` r48 `value`: `2084857444.75` → `2084485744.75`；`adj-0002` `narrative`: `2026年三季度末2084857444.75元` → `...2084485744.75元`；
  2. `adj-0003` r48 `quote`: `报告日 20260930, 合同负债: 2084857444.75` → `...2084485744.75`。
- 修订后 `fundamentals_analyst` 10 verified / 85 partial / 0 rejected / 0 exempted（142 warnings），`assess_resume` 返回 `resume_allowed=true`、`recommended_action=resume`；再 resume 一次完成下游。
- 残余：`fields.core_findings` 中仍有 1 处 `2084857444.75`（`adjust` 的 `_TEXT_FIELDS` 不支持 `core_findings`，且禁止手改 `runs/` 产物），留待核对会话/主会话评估。

## 第三次运行（resume 2，deep.max_tokens=65536）

- 10:29:31 启动；4 个基础分析师均命中缓存；`research_manager` 辩论 4 个 turn 全部完成（`bull_opening`/`bear_opening`/`bull_rebuttal`/`bear_rebuttal`），在 judge 综合第 3 次 LLM 请求（5.5s）报 `Connection error`，exit=1；无程序崩溃/状态错误，`assess_resume` 返回 `resume_allowed=true`、`recommended_action=resume`。
- 最小探针（同一 `.env` 端点/模型，`max_tokens=32`）：3.91s 返回 `'OK'` → 判定瞬时外部连接错误，非端点持续不可用、非程序 bug；再 resume 一次完成下游。

## 第四次运行（resume 3，deep.max_tokens=65536）

- 10:48:55 启动；4 个基础分析师均命中缓存；`research_manager` 辩论阶段多次触发 ~102616 tokens 大上下文工具结果截断，`bear_rebuttal` 第 2 次请求耗时 82.9s 报 `Connection error`，exit=1。
- 两次最小探针：17.68s 与 0.74s 均返回 `'OK'`，端点存活但延迟波动大；判定外部端点对大上下文请求不稳定（非程序 bug）。按“连续 3 次连接错误暂停”规则，再试一次 resume。

## 第五次运行（resume 4，deep.max_tokens=65536）与暂停

- 11:08:15–11:32:58（1489.9s，exit=1）：4 个基础分析师命中缓存；`research_manager` 多轮辩论与大上下文工具结果截断（最大 210434 tokens），judge 第 3 次请求耗时 81.8s 报 `Connection error`。
- 连续 3 次 `Connection error`（5.5s / 82.9s / 81.8s）触发停止条件；用户 2026-12-25 明确指示「暂停一下吧，网路不是很给力」。不登记程序 bug，不启动 300750，已向主会话发送 `[TEST_PAUSED]`。
- 当前状态：`phase=analysts`，4/7 角色完成且 0 rejected（data_refs 合计 78 verified / 110 partial / 0 rejected / 0 exempted），无 PM 审核、无最终报告。

## 恢复测试（2026-12-25 下午，用户确认网络恢复）

- 13:52:06 启动 resume（deep.max_tokens=65536）：`research_manager` 完成（26 verified / 72 partial / 0 rejected / 0 exempted，119 warnings；1 次单论点 4 条证据超上限 warning）、`trader`、`risk_manager`、`report_generator` 草稿完成（9319 B），PM 审核 attempt 1 完成。
- PM attempt 1 `verdict=needs_revision`、`status=failed`：草稿 7 个章节标题使用中文序号（`## 一、...` 至 `## 七、...`），`validate_report` 按数字编号校验必需章节 1–7 全部报 missing，7 项阻断性错误；`i-0001` high `text_only` 指出该格式问题；`i-0002` low `text_only` 指出社交数据缺失误引 `ev-0028`。
- 分类：模型输出格式偏差（`report_spec.yaml` 明确要求“章节标题必须使用 {{ output_language }} 并保留 1-7 编号”；与 Round 11 GS 标题格式问题同类），非程序 bug。按模型输出问题处理：`adjust --file` 7 项 `draft_report` 精确替换（`## 一、`→`## 1.` … `## 七、`→`## 7.`，标题文字/正文不变，全 `confirmed=false, allow_unverified=false`），PM 缓存自动失效（`assess_resume`：`next_action=run_review`、`resume_allowed=true`），resume 一次重审。
- `i-0002` low `text_only` 暂不手改草稿，留待 PM 重审自行处理或记录。

## 最终结果（passed，2026-12-25 15:04:43）

- resume 6（14:54:44–15:04:43，exit=0）：7 项标题编号替换后 PM 缓存自动失效并重审；attempt 2 `verdict=approved`、`status=passed`、4 issues 均 `text_only`（medium×3、low×1），`validation.before/after=[]`；最终报告 `runs/20261225_014202_18aa91/report/600519_default_zh-CN_20261225_014202_18aa91.md`（25773 B，sha `b040aaf96e57f86d…`；html 28858 B），citations 32，`assess_resume` 返回 `phase=completed, next_action=complete`。
- 全 run data_refs 合计 **104 verified / 182 partial / 0 rejected / 0 exempted**；rules warning 314（29+2+22+142+119），0 blocking。
