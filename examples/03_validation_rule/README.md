# 03 Validation Rule

展示一个确定性的 validation rule：扫描分析叙述中的“必涨 / 稳赚 / 零风险”等保证收益措辞。

## 文件

```text
03_validation_rule/
  rules/no_guaranteed_returns.py
  smoke.py
```

## 运行

```bash
python examples/03_validation_rule/smoke.py
```

预期：

```text
ok: guaranteed-return language was rejected
ok: normal analytical language passed
```

## 规则合同

```python
RULE_ID = "no_guaranteed_returns"
ENABLED = True
STAGE = "analyst_output"      # analyst_output | report_draft | report_final
ROLES = ["*"]
SEVERITY = "error"
BLOCKING = True
PRIORITY = 60

def check(ctx: RuleContext) -> list[ValidationIssue]: ...
```

## 接入

把规则文件放到：

```text
config/validation_rules/
plugins/validation_rules/
```

具体格式见 [`../../config/validation_rules/README.md`](../../config/validation_rules/README.md)。

## 约定

- 规则只做确定性检查，不调用 LLM
- 返回 `ValidationIssue` 列表；空列表表示通过
- `BLOCKING=True` 的规则在默认模式下会阻断下游
- 示例措辞只用于演示，不代表真实投资建议
