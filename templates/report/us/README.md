# US 报告模板（示例 / 未验证）

> 状态：示例模板，不是当前默认报告模板。

当前默认报告模板位于：

```text
templates/report/default/report_spec.yaml
```

本目录下的 `simple/` 和 `professional/` 仅作为历史示例和后续设计参考保留。它们没有针对所有市场、数据源、语言、报告长度和合规要求做完整验证，不建议未经评估直接用于生产报告。

## 使用前请评估

- **数据覆盖**：所需财务、行情、新闻、宏观、情绪数据是否完整
- **分析维度**：`required_sections` 是否覆盖你的研究框架
- **报告结构**：章节顺序、长度、表格和引用密度是否合适
- **输出语言**：中英文提示词、术语和格式是否一致
- **合规要求**：免责声明、引用、情景参考和风险提示是否满足
- **角色契约**：与当前 `consumes` / `produces` 和 evidence schema 是否匹配

## 推荐：通过插件定义自己的报告模板

推荐在自己的插件目录中维护报告 preset，而不是直接修改内置模板：

```text
my_plugin/
└── templates/
    └── report/
        └── my_preset/
            └── report_spec.yaml
```

然后在配置中指向该目录：

```yaml
roles:
  report_generator:
    template: "report/my_preset/report_spec.yaml"
    args:
      preset: "my_preset"
      template_dir: "path/to/my_plugin/templates/report/my_preset"
```

这样升级主框架时不会覆盖你的模板，也便于按产品、客户或市场分别维护。

## 当前默认

```text
templates/report/default/report_spec.yaml
```

在报告专业化方案确定之前，建议统一使用 `default` preset。

---

## English summary

This directory contains example report specs only. They are not the default preset and have not been fully validated across markets, data sources, languages, or compliance requirements. Review data coverage, analysis dimensions, section structure, and output-language requirements before use.

For production, define your own report preset through a plugin directory and point `roles.report_generator.args.template_dir` to it. The current default is `templates/report/default/report_spec.yaml`.
