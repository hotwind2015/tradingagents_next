# 用户常见问题（FAQ）

## 运行与配置

### Q1：第一次运行需要准备什么？

- Python 3.11+
- 已安装项目：`uv sync`（或 `pip install -e .`）；使用 uv 且未激活环境时命令前加 `uv run`
- `.env` 中的 LLM API Key
- 美股默认配置还需要 FRED API Key

A 股使用 `config/default_cn.yaml`，不需要 FRED。

### Q2：为什么美股和 A 股要用不同配置？

美股默认使用 yfinance + FRED；A 股使用 AKShare。数据源、provider chain 和市场结构不同，因此分开维护。

```bash
tradingagents run --ticker AAPL
tradingagents run --ticker 300432 --config ./config/default_cn.yaml
```

### Q3：如何切换模型？

```bash
tradingagents run --ticker AAPL --set models.deep.model=gpt-4o
```

长期配置建议写在自己的 YAML 中，参考 [`configuration.zh-CN.md`](configuration.zh-CN.md)。

模型档位建议：

- `quick`：分析师、辩论方等轻量调用，可用较小模型；
- `deep`：研究裁决、风险裁决和 Reporter，建议使用旗舰或次旗舰通用模型（OpenAI GPT-5 系列、Anthropic Claude Sonnet/Opus、Google Gemini Pro、DeepSeek V3/R1、Qwen-Max 等）。
- 语言匹配：英文报告（`--lang en-US`）建议使用对英文理解和写作更强的模型（如 ChatGPT / Claude）；中文报告（`--lang zh-CN`，默认）建议使用对中文能力更强的模型（如 Qwen / DeepSeek）。请与长上下文、指令遵循和数字稳定性结合考虑。

测试中 NVIDIA `nemotron-3-ultra-550b-a55b` 在长报告里出现过数值放大（17.32 亿 → 173.2 亿）、单位/期间抄写偏差和 `ev-0002/03` 这类引用简写；该观察仅针对本项目的长报告场景，不代表模型整体能力。平台会拦截，但会增加修正成本。若使用同类模型，建议把 `deep` 换成更强的模型，并保留默认阻断模式。

### Q4：如何切换输出语言？

```bash
tradingagents run --ticker AAPL --lang en-US
tradingagents run --ticker 300432 --config ./config/default_cn.yaml --lang zh-CN
```

### Q5：可以只用本地或 mock 数据吗？

可以用于插件开发和流程验证：

```bash
tradingagents plan --config <config> --plugin-dir <plugin-dir>
tradingagents selftest --suite flow
```

`selftest` 完全离线，不调用 provider 或真实 LLM。

## 数据与证据

### Q6：报告里说“数据缺失”怎么办？

先区分：

- `unread_existing`：证据存在但角色没读，属于读取问题
- `insufficient_fields`：有数据但字段/频率不足
- `missing_capability`：当前平台确实没有该类数据

报告主要展示后两类。可以用：

```bash
tradingagents feedback --runs-dir runs
```

汇总跨 run 的数据需求。

### Q6.1：港股标的数据不全，能否靠 resume 补？

港股（例如 `0700.HK`）当前主要走 Yahoo/yfinance provider，部分标的的行情、财务或新闻会返回空或缺失。`resume` 只会重新请求 provider，不会凭空产生数据。

- 先运行 `tradingagents status --run-id <run_id>` 和 `skills/run-audit/scripts/assess_resume.py`；
- 若缺少的是关键证据（行情、快照、指标、新闻、基本面/财务），应视为数据源限制，不要循环 resume；
- 可以切换 provider chain、重新起一次 run 验证是否临时故障，或将该标的标记为 v1.0 暂不支持；
- 内部人、社交情绪等次要缺口可在报告中披露，不阻断 resume。

### Q7：A 股为什么没有社交情绪分析？

当前 AKShare 插件没有 A 股股吧/社交情绪 provider，Sentiment Analyst 以公司新闻为主，并在报告中披露该缺口。这属于 v1.x 的数据补充方向。

### Q8：为什么报告缺少 PE/PB 或估值分位？

A 股快照会尽量从东方财富补充 PE/PB、市值、行业和股本；实时估值仍可能缺失或滞后。美股由 yfinance 提供。缺失时报告应明确披露，不应把缺失当作中性。

### Q9：AKShare 接口限流怎么办？

- 不要在短时间内连续跑大量 A 股
- 可以关闭快照补充：
  ```yaml
  akshare_kline:
    enrich_valuation: false
    enrich_company_info: false
  ```
- 限流、缓存和备用源策略是后续专项

## 校验与修正

### Q10：`validation rejected` 是什么意思？

某个角色输出的 `data_refs` 数值、证据 ID、quote 或口径无法通过确定性校验。默认会阻断下游。

处理流程：

```bash
tradingagents validation --run-id <run_id>
tradingagents validation --run-id <run_id> --suggest-corrections runs/<run_id>/suggestions.json
tradingagents adjust --run-id <run_id> --file runs/<run_id>/suggestions.json --dry-run
tradingagents adjust --run-id <run_id> --file runs/<run_id>/suggestions.json
tradingagents run --resume <run_id> --config <原配置>
```

逐步说明和 `suggestions.json` 示例见 [`manual-review.zh-CN.md`](manual-review.zh-CN.md)。

### Q11：`partial` 和 `rejected` 有什么区别？

- `partial`：数值找到了，但 period/basis 或 quote 没有完全核实；默认允许继续并保留 warning
- `rejected`：数值、证据 ID 或口径不成立；默认阻断

### Q12：`suggestions.json` 里的 `manual_review` 要全部处理吗？

不一定。它是需要人工判断的项，例如单位不识别、派生值缺公式、多个候选值。确认后填写 `field`、`new_value`、`reason`，设 `confirmed: true`，再交给 `adjust --file`。

### Q12.1：证据原值确实正确，但机器无法验证，怎么豁免？

可以逐项人工确认豁免（V-005）：仅对那一条 `manual_review` 设置 `confirmed: true` + `allow_unverified: true`（CLI 单项 `--allow-unverified` 视为确认），保留原值/`evidence_ids` 并填写理由。豁免后该条从 `rejected` 移入 `exempted`，角色状态为 `partial`（不是 `verified`），其他 `data_refs` 仍照常校验；`unknown_evidence` 不可豁免。该豁免只作用于 `data_refs`，不影响规则校验、PM 审核或 finalize 校验；后续若修改该 ref 的任何字段，豁免会失效、需要重新确认。详见 [`manual-review.zh-CN.md`](manual-review.zh-CN.md) §3.2.2 和 [`validation-guide.zh-CN.md`](validation-guide.zh-CN.md) §10.2。

### Q13：修正后为什么下游角色要重跑？

`adjust` 会按 `outputs/orchestration_plan.json` 删除受影响的下游缓存，避免继续使用旧结论。`--resume` 会从受影响角色之后继续。

### Q13.1：派生字段的 value 和公式不一致怎么办？

这是比较典型、也容易被漏掉的一类错误：派生字段的 `formula` / `inputs` 看起来是对的，但 `value` 是旧的；后面的派生字段又引用了这个错误结果，narrative 还把它写进了结论。

例如：

- `interest_bearing_debt = 短借 + 长借 + 租赁负债`，三项实际合计 43.28 亿，但 `value` 还是 25.36 亿；
- `net_cash = 现金 - interest_bearing_debt`，于是净现金也按 25.36 亿算成了 80.87 亿；
- narrative 写成“有息负债仅25.4亿元……净现金80.8亿元”。

为什么没在 fundamentals 阶段被拦截：

- 带 `formula` 的派生值目前只标记为 `partial`，校验器不会自动复算公式；
- `warning` 里的 `derived fact was not independently recomputed` 就是在提示“这个派生值没有独立复算”；
- 它可能一路传到 research/report，最后由 PM 审核发现。

修正顺序：

1. **先修最基础的派生字段**：如果公式或 inputs 错了，改 `formula` / `inputs`；如果公式正确但 value 是旧值，只改 `value`；
2. **再修依赖它的派生字段**，例如 `net_cash`；
3. **最后修 narrative 中复述这些数字的句子**；
4. `adjust --dry-run` 预览，确认后应用，再 `resume`。

示例修正文件：

```json
{
  "adjustments": [
    {
      "role": "fundamentals_analyst",
      "ref_id": "interest_bearing_debt_2026q3",
      "field": "value",
      "new_value": "4328604198.65",
      "reason": "短借 22.07 亿 + 长借 3.27 亿 + 租赁负债 17.94 亿 = 43.28 亿元"
    },
    {
      "role": "fundamentals_analyst",
      "ref_id": "net_cash_2026q3",
      "field": "value",
      "new_value": "6294732504.11",
      "reason": "货币资金 106.23 亿元 - 有息负债 43.28 亿元 = 62.95 亿元"
    },
    {
      "role": "fundamentals_analyst",
      "field": "narrative",
      "old_text": "有息负债仅25.4亿元（短借22.1亿+长借3.3亿+租赁负债17.9亿），净现金80.8亿元",
      "new_value": "有息负债合计43.28亿元（短借22.07亿+长借3.27亿+租赁负债17.94亿），净现金62.95亿元",
      "reason": "有息负债合计应为三项之和，净现金同步修正"
    }
  ]
}
```

执行：

```bash
tradingagents adjust --run-id <run_id> --file runs/<run_id>/fix_derived.json --dry-run
tradingagents adjust --run-id <run_id> --file runs/<run_id>/fix_derived.json
tradingagents validation --run-id <run_id>
tradingagents run --resume <run_id> --config <原配置>
```

注意：

- 不要只修报告文字。上游派生值仍然是错的，下次 run 还会复现；
- `adjust` 会保留原始 output 并追加 `manual_adjustments` 审计记录；
- 修正 fundamentals 会失效 research、trader、risk、report 的下游缓存，报告会重新生成；
- `data_ref_validation` 对派生值通常仍是 `partial`，重点确认 `rejected` 为空、公式和值一致。

## 报告与定稿

### Q14：报告审核失败怎么办？

先看：

```bash
tradingagents status --run-id <run_id>
```

如果 `next_action=inspect_finalize_error`，检查 `outputs/report_review.json` 和 `report/review_history.json`。常见原因：

- 字面替换没有覆盖全部出现位置
- 引用 ID 无效
- 缺少必需章节
- 报告数字与证据不一致

### Q15：为什么不能直接修改最终报告？

最终报告由 PM 审核和确定性校验后落盘。直接修改会绕过引用、章节和披露项检查，也会丢失审计记录。推荐使用 `adjust` 修正分析师数据或 Reporter 草稿，再 resume。

### Q16：报告太长被截断怎么办？

当前策略是显式失败，不自动续写。可以：

- 降低 `max_tokens` 压力，拆分分析范围
- 查看 `docs/long-report-contingency.zh-CN.md`
- 后续版本会考虑按章节生成

### Q16.1：运行日志提示工具输出被截断（如 `94563 tokens 截断`）怎么办？

类似 `research_manager_bear 工具 get_evidence_fields 输出从 94563 tokens 截断以适配模型上下文窗口` 的日志属于正常的上下文保护机制，不是程序错误，也不代表证据丢失或数据被篡改。完整证据仍保存在 `runs/<run_id>/raw/`，模型会收到改用 `get_evidence_fields` 按字段读取的提示，仍可继续获取需要的字段。

默认单次工具输出上限为 `max_tool_output_tokens: 30000`。如确需调高，可在 YAML 中设置 `models.deep.max_tool_output_tokens`（或 `models.quick.max_tool_output_tokens` / `models.provider_args.<provider>.max_tool_output_tokens`），相关预算项还有 `max_context_tokens`（默认 `900000`）和 `max_context_retries`（默认 `3`）。调高会增加单次请求 token 消耗，请结合模型上下文窗口谨慎调整。

## 恢复与状态

### Q17：`--resume` 和 `--ticker` 能一起用吗？

不能。续跑标的从原 run 的 `evidence_manifest.json` 读取，避免文件名和内容使用不同标的。

### Q18：成功 run 再 resume 会发生什么？

当前可能重新进入 PM review/finalize 并创建新的 attempt；这是已知流程缺口。需要重新定稿时建议先查看 `status`，确认是否真的需要。

### Q19：改了配置后能直接 resume 吗？

角色缓存目前不检测配置变化，可能复用旧配置下的输出。修改模型、提示词或数据源后，建议新开 run；只修正数据或报告问题时用 resume。

## Agent 环境

### Q20：skills 和 CLI 是什么关系？

skills 只是 Agent 环境下的便捷入口，底层仍然调用 `status`、`selftest`、`validation` 等 CLI。没有 Agent 环境时，直接使用 CLI 即可。

### Q21：如何让 Agent 使用项目 skills？

在 `opencode.json` 中注册：

```json
{
  "skills": ["./skills"]
}
```

然后使用 `@flow-verify`、`@run-audit`、`@validation-triage`、`@derived-value-audit`、`@report-finalize-triage`、`@session-bridge`。详见 [`skills.zh-CN.md`](skills.zh-CN.md)。
