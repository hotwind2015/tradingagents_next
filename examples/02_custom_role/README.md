# 02 Custom Role

展示如何用最简单的方式实现一个分析角色：

- 继承 `RoleBase`
- 使用 `.j2` 模板
- 通过 `llm_client.invoke()` 发送普通消息
- 不依赖 LangChain/LangGraph

示例包含一个新闻角色 `simple_news` 和一个简单 PM `simple_pm`，使用静态 provider 和 mock LLM，完全离线运行。

## 文件

```text
02_custom_role/
  providers/static_news.py      # 静态 news_raw 数据
  roles/simple_news.py          # 自定义分析角色
  roles/simple_pm.py            # 简单 PM，写 Markdown 报告
  templates/analysts/simple_news.j2
  templates/simple_pm.j2
  config.yaml
```

## 运行

在项目根目录：

```bash
tradingagents run --ticker DEMO \
  --config examples/02_custom_role/config.yaml \
  --plugin-dir examples/02_custom_role
```

如果 `tradingagents` 不在 PATH：

```bash
.venv/Scripts/python.exe -m tradingagents.cli.main run --ticker DEMO \
  --config examples/02_custom_role/config.yaml \
  --plugin-dir examples/02_custom_role
```

预期：

- 生成 `runs/<run_id>/outputs/simple_news.json`
- 生成 `runs/<run_id>/outputs/simple_pm.json`
- 生成 `runs/<run_id>/report/simple_report.md`

## 角色接口

```python
class SimpleNewsRole(RoleBase):
    role_id = "simple_news"
    consumes = {"news_raw"}
    produces = {"news_outlook"}
    template = "analysts/simple_news.j2"

    def prepare_context(self, ctx): ...
    def parse_output(self, raw_response): ...
```

`RoleBase.analyze()` 默认执行：

```text
prepare_context -> render .j2 -> llm_client.invoke() -> parse_output
```

需要更复杂的工具调用、重试或 LangGraph 子流程时，可以重写 `analyze()`；平台只依赖统一输入/输出合同。

> 本示例的 `simple_pm` 只做最简单的分析师调度和报告汇总，不包含产品内置的 Reporter、PM 审核和 finalize 工作流。完整流程以内置 `project_manager` 为准。

## 约定

- `template` 只引用 `prepare_context` 返回的变量，以及平台注入的 `ticker` / `output_language`
- `parse_output` 必须返回 `RoleOutput`
- 示例使用 mock LLM，不需要 API Key；把 `models.provider` 换回真实 provider 即可用于实际分析
