# 校验规则目录

把 YAML 或 Python 规则放在这里即可被自动加载。

## 执行顺序

引擎按以下顺序执行：

1. `priority` 升序
2. 同一 priority 按 `rule_id` 字母序

当前不做规则冲突消解。冲突规则需要各自设置 scope、severity 或 enabled 来处理。

## 作用域

通用字段：

| 字段 | 说明 |
|---|---|
| `id` | 唯一规则 ID |
| `enabled` | 是否启用 |
| `stage` | `analyst_output` / `report_draft` / `report_final` |
| `roles` | 角色 ID 列表，或 `["*"]` |
| `evidence_types` | 限定证据类型，可选 |
| `fields` | 限定输出字段，可选 |
| `severity` | `info` / `warning` / `error` |
| `blocking` | 是否阻断下游 |
| `priority` | 执行顺序，默认 100 |
| `description` | 规则说明 |

## YAML 规则

```yaml
id: require_narrative
enabled: true
stage: analyst_output
roles: ["*"]
severity: warning
blocking: false
priority: 100
description: "Analyst output must include a non-empty narrative."
type: required_fields
options:
  fields: ["narrative"]
```

支持的 `type`：

- `required_fields`
- `forbidden_terms`
- `data_ref_status`
- `narrative_regex`

## Python 规则

```python
RULE_ID = "news_fund_flow_scale"
ENABLED = True
STAGE = "analyst_output"
ROLES = ["news_analyst", "sentiment_analyst"]
SEVERITY = "error"
BLOCKING = True
PRIORITY = 20
DESCRIPTION = "Reject fund-flow values that are 10x the cited evidence."

def check(ctx):
    issues = []
    # ctx.output, ctx.evidence_view, ctx.role_id, ctx.stage, ctx.logger
    return issues
```

Python 规则必须定义 `RULE_ID` 和 `check(ctx)`。

## 临时关闭拦截（仅校验）

调试新分析能力时，不要逐个修改规则文件里的 `SEVERITY` / `BLOCKING`（部分规则的 `check()` 会直接设置 issue 字段）。统一使用运行开关：

```dotenv
TRADINGAGENTS_VALIDATION_BLOCKING=0
```

规则仍会执行并记录 issues，但不会阻断下游；该开关同时抑制 PM 审核门禁和 `finalize_report()` 的最终校验错误（引用、章节、禁用词、披露项、字面替换未生效），原始错误仍保留在 `report_review.json` 的 `validation.after`，抑制项写入 `validation.suppressed_errors` / `warnings`。恢复时删除该变量或设为 `1`。详见 [`docs/validation-guide.zh-CN.md`](../../docs/validation-guide.zh-CN.md) §10.1。

## 当前预置规则

| 规则 | 作用 |
|---|---|
| `data_refs` | 内置规则，校验 data_refs 数值、quote、source_path、口径 |
| `news_fund_flow_scale` | 检测资金流出/流入数值的 10x 缩放错误 |
| `profit_attribution` | 检测把合并净利润标成归母净利润 |
| `holder_concentration_method` | 检测前 N 大股东集中度用持股比例直接相加、而不是按持股数合计除以总股本 |
| `period_label` | 检查 TTM 标签和季度数据不一致 |
| `narrative_amount_scale` | 下游分析（Research/Risk/价格结构）文本中的亿元金额与引用证据仅差 10x 时告警/拦截 |
| `report_numeric_scale` | 报告阶段检查资金流/融资余额的 10x 缩放错误 |

`news_fund_flow_scale`、`profit_attribution`、`period_label`、`report_numeric_scale` 都在本目录下，修改文件里的 `ENABLED` 即可开关。

