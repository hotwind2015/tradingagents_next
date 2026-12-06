# 插件开发参考

[English](plugin-development.md) | 简体中文

本文整理了项目支持的扩展插件类型，将关键接口、模板和配方示例直接列出，便于在自己的目录中使用。

## 1. 插件加载方式

项目支持三类插件。配置中的 `dataprovider` 对应当前代码中的插件类型 `provider`。

| 插件用途 | `plugin_type` | 必需的 ID 属性 | 核心接口 |
| --- | --- | --- | --- |
| 分析角色、项目经理 | `role` | `role_id` | `prepare_context()`、`parse_output()` |
| 证据数据提供者（DataProvider） | `provider` | `provider_id` | `fetch(DataRequest)` |
| 大语言模型 | `llm` | `llm_id` | `get_chat_model()` |

运行时通过 `--plugin-dir` 指定一个或多个插件目录，并递归加载其中的 Python 文件。插件类需要有可无参数调用的构造函数，并声明对应的 `plugin_type` 和 ID。自定义插件 ID 与已加载插件冲突时，自定义插件会覆盖先前注册的同类型插件。

```text
my_plugins/
├── providers/
│   └── mock_provider.py
├── llms/
│   └── mock_llm.py
├── roles/
│   └── mock_roles.py
└── templates/
    ├── analysts/
    │   └── mock_fundamentals_spec.yaml
    └── review/
        └── pm_review_custom.yaml
```

插件目录在命令行显式指定；不要依赖 YAML 中未使用的 `plugindir` 字段。运行命令的当前目录会影响配置文件和模板等相对路径，建议从项目根目录执行。

## 2. 分析执行链

1. 配方中的 `team` 选择分析角色和最终的项目经理角色。
2. 分析角色通过 `consumes` 声明需要的证据类型。`data.provider_chain` 按配置顺序选择数据提供者；提供者返回的证据会保存到本次运行目录。
3. 系统根据角色的 `consumes` 和 `produces` 构建 DAG。每个角色渲染 YAML 提示词配置（提示词内部可嵌入 Jinja2 表达式），并通过有界 LangChain 工具循环读取本地证据。
4. 分析结果以 `RoleOutput` 结构保存在 `runs/<run_id>/outputs/`。
5. Reporter 生成报告草稿，项目经理使用 `templates/review/pm_review_spec.yaml` 审核、应用章节补丁，并落盘最终 Markdown/HTML 报告。

数据类型名称需要保持一致：`data.required`、提供者返回的 `RawEvidence.evidence_type` 和分析角色的 `consumes` 应使用相同名称；`provider_chain` 中的插件 ID 应与提供者的 `provider_id` 一致。分析角色的 `produces` 应与下游角色（通常是项目经理）的 `consumes` 对应。

## 3. 数据提供者示例

数据提供者实现 `DataProvider` 接口。每个实现应声明自己能提供的证据类型，并在 `fetch()` 中返回 `RawEvidence` 列表。必需数据获取失败时，运行会中止。

```python
from tradingagents.providers.base import DataProvider, DataRequest, RawEvidence


class MockProvider(DataProvider):
    plugin_type = "provider"
    provider_id = "mock"
    provides = {"fundamentals"}

    def fetch(self, req: DataRequest) -> list[RawEvidence]:
        if req.evidence_type != "fundamentals":
            return []

        return [
            RawEvidence(
                evidence_type="fundamentals",
                provider=self.provider_id,
                method="mock_fetch",
                summary="Mock 数据：营收同比增长 15%，净利润增长 8%。",
                raw_payload={"revenue_growth": 0.15},
            )
        ]
```

`DataRequest` 包含 `evidence_type`、`ticker`、`as_of` 和 `params`。生产环境中的提供者可在无参数构造函数中读取凭据或其他设置，并在 `fetch()` 中完成外部数据请求。

## 4. LLM 提供者示例

LLM 插件必须实现 `get_chat_model()`，返回一个 LangChain `BaseChatModel`。框架会根据角色的 `model_tier` 选择 `quick` 或 `deep` 客户端，并把同一个模型注入分析、PM 和报告流程。`invoke()` 由 `BaseLLMClient` 提供兼容实现，插件不需要自己编写。

```python
import json

from tradingagents.llm.base import BaseLLMClient
from tradingagents.llm.mock_client import MockChatModel


class MockLLM(BaseLLMClient):
    plugin_type = "llm"
    llm_id = "mock"

    def get_chat_model(self):
        return MockChatModel(
            responses=[
                json.dumps(
                    {
                        "fundamental_score": 0.8,
                        "narrative": "这是模拟分析结果，不会调用真实模型。",
                        "cited_evidence": [],
                    },
                    ensure_ascii=False,
                )
            ]
        )
```

插件构造函数统一接收 `provider`、`model`、`base_url`、`api_key`、`temperature`、`max_tokens`、`timeout`、`rpm` 以及 `models.provider_args` 中未消费的扩展参数。只实现 `invoke()` 的旧插件会在加载时得到明确的迁移错误，不再静默降级。

内置 provider 包括 OpenAI 兼容族（`openai`、`deepseek`、`qwen`、`glm`、`minimax`、`openrouter`、`ollama` 等）、`anthropic`、`google` 和用于本地验证的 `mock`。API Key 通过 `.env` 或环境变量提供；端点与运行参数通过 `models.quick` / `models.deep` / `models.provider_args` 配置。Anthropic 和 Google 需要安装可选依赖：

```bash
pip install tradingagents[anthropic]
pip install tradingagents[google]
```

## 5. 分析角色与项目经理示例

分析角色通过 `LangChainAnalystMixin` 渲染 YAML 提示词配置并执行有界工具循环；`parse_output()` 将最终模型返回值解析为 `RoleOutput`。

```python
from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.roles.langchain_base import LangChainAnalystMixin
from tradingagents.utils.json_parser import extract_json


class MockFundamentalsAnalyst(LangChainAnalystMixin, RoleBase):
    plugin_type = "role"
    role_id = "mock_fundamentals"
    consumes = ["fundamentals"]
    produces = ["fundamental_score"]
    template = "analysts/mock_fundamentals_spec.yaml"

    def parse_output(self, raw_response: str) -> RoleOutput:
        data = extract_json(raw_response)
        return RoleOutput(
            role_id=self.role_id,
            fields={"fundamental_score": data["fundamental_score"]},
            narrative=data.get("narrative", ""),
            cited_evidence=data.get("cited_evidence", []),
        )
```

项目经理负责编排分析师、接收 Reporter 草稿、审核并落盘最终报告。内置 `ProjectManager` 已实现 `analysts -> reporters -> pm_review -> finalize` 工作流；自定义项目经理通常应复用它，并通过 `templates/review/pm_review_spec.yaml` 定制审核，而不是替换整个工作流：

```python
from tradingagents.roles.project_manager import ProjectManager


class CustomProjectManager(ProjectManager):
    plugin_type = "role"
    role_id = "custom_pm"
    # 复用内置工作流，审核提示词和规则由 YAML 提供。
    template = "review/pm_review_custom.yaml"
```

当前执行器按 `team.project_manager` 的值查找项目经理插件。自定义项目经理时，建议让 `roles` 中的配置键、`team.project_manager` 和插件类的 `role_id` 使用同一个 ID。

当前本地 `mock_test_v2.yaml` 将项目经理的 `team` 配置键写为 `project_manager`，而对应角色声明的 `role_id` 是 `mock_pm`。按当前执行器的查找方式，这不会调用 ID 为 `mock_pm` 的自定义项目经理。下方可复制的配方已将三个 ID 对齐，供自定义项目经理使用。

## 6. Jinja2 模板

分析角色的 `prepare_context()` 返回值会渲染进 YAML 提示词配置；运行器还会注入 `ticker` 和 `output_language`。配置中使用的变量必须存在于上下文中。

文件 `my_plugins/templates/analysts/mock_fundamentals_spec.yaml`：

```yaml
max_tool_rounds: 2
max_output_repairs: 1
prompts:
  system: |-
    你是基本面分析角色。请使用本地证据工具分析 {{ ticker }}，并用 {{ output_language }} 输出。
    可用证据类型：{{ allowed_evidence_types | join(", ") }}。
    只使用本次运行中的证据，不得编造数值或证据 ID。
  user: |-
    请为 {{ ticker }} 输出基本面分析，引用证据时使用 [ev-XXXX]。
    返回一个 JSON 对象，包含 fundamental_score、narrative 和 cited_evidence。
  forced_final: |-
    不要请求更多工具，立即返回最终 JSON。
  output_repair: |-
    请返回一个有效 JSON，包含 fundamental_score、narrative 和 cited_evidence。
```

角色配置中的模板路径相对于 `templates/` 目录，例如 `analysts/mock_fundamentals_spec.yaml`。插件目录下的 `templates/` 先于内置 `templates/` 搜索；建议使用独特的模板文件名，避免与内置模板重名。插件目录下的 `templates/` 搜索路径用于角色、项目经理和报告审核的提示词模板；最终报告由 Reporter preset 的 `report_spec.yaml` 生成，并由项目经理使用 `templates/review/pm_review_spec.yaml` 审核。

项目经理审核模板 `my_plugins/templates/review/pm_review_custom.yaml`：

```yaml
max_tool_rounds: 1
max_output_repairs: 1
forbidden_terms:
  zh: ["买入", "卖出", "持有", "止损", "目标价", "仓位"]
disclosure_groups:
  - ["分析倾向"]
  - ["置信度"]
  - ["数据覆盖"]
prompts:
  system: |-
    请用 {{ output_language }} 审核 {{ ticker }} 的报告草稿。
    检查客观性、证据引用、多空平衡、数据限制、分析师覆盖，
    并确认没有交易指令。
  user: |-
    分析师输出：{{ analyst_outputs | tojson }}
    校验错误：{{ validation_errors | tojson }}
    报告草稿：
    {{ draft_report }}
  forced_final: |-
    不要请求更多工具，立即返回审核 JSON。
  output_repair: |-
    请返回一个有效的审核 JSON，包含 verdict、issues、analytical_bias、
    confidence、section_patches、cited_evidence、data_gaps 和 review_summary。
```

## 7. Mock 配方示例

下面的最小配方将 Mock 数据提供者、分析角色和 LLM 串起来。保存为 `my_config/mock_test.yaml`，并确保上文的插件类放在 `my_plugins/` 下。

```yaml
id: mock_test
version: "0.1"
target_profile: equity
evidence_schema: v1
prompt_persistence: full

data:
  required: [fundamentals]
  provider_chain:
    fundamentals: [mock]

models:
  provider: mock
  quick: {model: mock-quick, temperature: 0.1}
  deep: {model: mock-deep, temperature: 0.2}

roles:
  mock_fundamentals:
    role_id: mock_fundamentals
    display_name_key: role.fundamentals
    consumes: [fundamentals]
    produces: [fundamental_score]
    template: analysts/mock_fundamentals_spec.yaml
    model_tier: quick
  mock_pm:
    role_id: mock_pm
    display_name_key: role.pm
    consumes: [fundamental_score]
    produces: [final_report]
    template: review/pm_review_custom.yaml

team:
  analysts: [mock_fundamentals]
  project_manager: mock_pm
```

保存后运行：

```bash
tradingagents run --ticker AAPL --config ./my_config/mock_test.yaml --plugin-dir ./my_plugins
```

该示例使用 Mock provider 和 Mock LLM，不需要真实模型 API Key；若提供者也返回 Mock 数据，则不需要访问行情数据服务。实际角色应根据真实模型输出解析字段，并只引用证据清单中存在的 `evidence_id`。

## 8. `smoke_v2.yaml` 和 `mock_test_v2.yaml` 示例的区别

| 本地示例 | 展示内容 | 运行依赖 |
| --- | --- | --- |
| `smoke_v2.yaml` | 使用内置角色、`yfinance` 和 `openai` 的完整分析团队，包括行情、基本面、新闻、多空研究和项目经理。适合作为内置组件的配置参考，不是自定义插件示例。 | 网络、数据源可用性，以及 OpenAI 兼容 API 凭据。 |
| `mock_test_v2.yaml` | 使用 `mock` 数据提供者和 LLM 的简化分析配方，适合作为自定义插件接线参考。 | 对应的本地 Mock 插件文件。 |

例如，`smoke_v2.yaml` 可按本地路径运行：

```bash
tradingagents run --ticker AAPL --config tests/recipes/smoke_v2.yaml
```

## 9. Evidence Schema 与模板取值路径

运行一次分析后，每条证据都会保存为 `runs/<run_id>/raw/ev-XXXX.json`。文件不仅包含原始载荷，还自动生成元数据，帮助模板作者快速找到正确的取值路径。

### 9.1 证据 JSON 结构

运行时采集的证据保存在 `runs/<run_id>/raw/ev-XXXX.json`。当前文件包含序列化后的 `EvidenceItem` 字段和 provider 返回的 `raw_payload`。

顶层包含证据身份/溯源信息（如 `evidence_id`、`evidence_type`、`provider`、`method`）、可用的参数和 metadata，以及 `raw_payload`。载荷结构取决于 provider 和 method。

当前 `EvidenceStore` **不会**生成 `_template_meta`、`jinja_paths` 或 `_evidence_meta`，不要把这些字段当作现有文件格式或模板作者的依赖。

### 9.2 实际 Schema 与字段发现

- 使用 Evidence 工具 `list_evidence_types` 和 `get_evidence_schema` 查看当前 run 中实际存在的证据，包括按 provider/method 区分的字段结构及共享语义配置状态。
- 使用 `tradingagents evidence type-report --task-id <run_id>` 审阅共享 evidence type 配置覆盖情况。报告可以列出候选配置，但不会写入或覆盖正式配置。
- 不同 provider 的 schema 必须分开呈现。共享 `fields` 用于说明跨来源通用语义，不是必需字段清单，也不代表每个 provider 都会返回全部字段。
- JSON 中嵌入 CSV 时，应明确识别 CSV 格式和列名；CSV 列不是 JSON 顶层字段，只有实际解析/检查到的列才能报告为可用字段。

### 9.3 Jinja2 模板取值

先根据实际 provider schema 或 raw 文件确认字段。对于可能与字典方法冲突的键（如 `values`、`keys`、`items`），必须使用括号语法：

```jinja2
{% for ev in evidence %}
- [{{ ev.evidence_id }}] {{ ev.summary }}
{% if ev.raw_payload["values"] is mapping %}
  **关键数值 (最近 5 个交易日)：**
  {% for k, v in (ev.raw_payload["values"].items() | list)[-5:] %}
  - {{ k }}: {{ v }}
  {% endfor %}
{% endif %}
{% endfor %}
```

### 9.4 Provider 开发最佳实践

实现新 `DataProvider` 时，确保 `RawEvidence.raw_payload` 是 **可 JSON 序列化的 dict**，并保留 provider 自身的数据结构。Provider 专属字段应在该 provider 的 schema 中说明；只有跨角色、跨来源成立的数据语义才放入 `config/evidence_types/`。Evidence 索引/schema 工具应如实反映实际字段，不能假设所有来源的载荷结构相同。
