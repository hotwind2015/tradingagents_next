# 04 Full Team Simple

展示一个完整的简单分析团队：

- 3 个分析角色：市场、新闻、基本面
- 1 个简单 PM：负责运行分析师并汇总报告
- 全部使用 `RoleBase` + `.j2` + 普通 LLM 消息
- 静态 provider + mock LLM，完全离线运行
- 不依赖 LangChain/LangGraph 分析角色实现

## 文件

```text
04_full_team_simple/
  providers/static_team.py      # 静态行情、新闻、基本面
  roles/simple_analysts.py      # 3 个简单分析师
  roles/simple_pm.py            # 简单团队编排 + 报告
  templates/analysts/*.j2
  templates/simple_pm.j2
  config.yaml
```

## 运行

```bash
tradingagents run --ticker DEMO \
  --config examples/04_full_team_simple/config.yaml \
  --plugin-dir examples/04_full_team_simple
```

如果 `tradingagents` 不在 PATH：

```bash
.venv/Scripts/python.exe -m tradingagents.cli.main run --ticker DEMO \
  --config examples/04_full_team_simple/config.yaml \
  --plugin-dir examples/04_full_team_simple
```

预期：

- `runs/<run_id>/outputs/simple_market.json`
- `runs/<run_id>/outputs/simple_news.json`
- `runs/<run_id>/outputs/simple_fundamentals.json`
- `runs/<run_id>/outputs/simple_pm.json`
- `runs/<run_id>/report/full_team_report.md`

## 平台能力

示例展示了：

- provider 的 `provider_id` / `provides` / `fetch`
- role 的 `role_id` / `consumes` / `produces` / `template`
- `.j2` 模板和普通 LLM message
- 简单 PM 通过 `role_runner` 顺序运行分析师
- 角色输出写入 `outputs/`
- PM 生成 Markdown 报告

更复杂的团队编排、审核和校验由产品内置的 `project_manager`、Reporter 和 validation 框架完成；产品完整代码就是最深层级的参考。

## 说明

示例数据是确定性的 mock 数据，不代表真实市场信息。替换 provider 和 `models.provider` 后可以接入真实数据与模型。
