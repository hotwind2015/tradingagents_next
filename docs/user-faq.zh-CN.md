# 用户常见问题（FAQ）

## 运行与配置

### Q1：第一次运行需要准备什么？

- Python 3.11+
- 已安装项目：`pip install -e .`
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

### Q13：修正后为什么下游角色要重跑？

`adjust` 会按 `outputs/orchestration_plan.json` 删除受影响的下游缓存，避免继续使用旧结论。`--resume` 会从受影响角色之后继续。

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

然后使用 `@flow-verify`、`@run-audit`、`@validation-triage`。详见 [`skills.zh-CN.md`](skills.zh-CN.md)。
