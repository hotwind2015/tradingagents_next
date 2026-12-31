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

数据提供者实现 `DataProvider` 接口。每个实现应声明自己能提供的证据类型，并在 `fetch()` 中返回 `RawEvidence` 列表。 Provider 无法提供数据（抓取失败、无记录或空结果）时应返回空列表 `[]`，不要返回空载荷或带 `error` / `withheld` 标记的占位 `RawEvidence`；`DataRouter` 会跳过这些结果，不落盘也不写入 `evidence_manifest.json`。必需数据的所有提供者都抛出异常时，运行才会中止。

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

插件构造函数统一接收 `provider`、`model`、`base_url`、`api_key`、`temperature`、`max_tokens`、`timeout`、`rpm`、可选的 `tpm` 以及 `models.provider_args` 中未消费的扩展参数。只实现 `invoke()` 的旧插件会在加载时得到明确的迁移错误，不再静默降级。

内置 provider 包括 OpenAI 兼容族（`openai`、`deepseek`、`qwen`、`glm`、`minimax`、`openrouter`、`ollama` 等）、`anthropic`、`google` 和用于本地验证的 `mock`。API Key 通过 `.env` 或环境变量提供；端点与运行参数通过 `models.quick` / `models.deep` / `models.provider_args` 配置。Anthropic 和 Google 需要安装可选依赖：

```bash
# uv（在项目根目录执行）
uv sync --extra anthropic
uv sync --extra google

# pip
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

当前执行器按 `team.project_manager` 的值查找项目经理插件。自定义项目经理时，建议让 `roles` 中的配置键、`team.project_manager` 和插件类的 `role_id` 使用同一个 ID。`examples/02_custom_role` 和 `examples/04_full_team_simple` 已按这个约定组织。

### 5.1 辩论式分析角色

当角色需要多个独立立场互相质疑、再由 judge 综合时，复用 `tradingagents/roles/debate.py`，不要复制执行代码。`ResearchManager` 和 `RiskManager` 是内置参考实现。

角色侧的职责只有四件事：

1. 定义 `sides`（例如 `("bull", "bear")` 或 `("aggressive", "conservative", "neutral")`）
2. 多轮辩论时声明额外阶段（例如 `extra_phases=("bull_rebuttal", "bear_rebuttal")`），并用 `round_limit` 限制可配置轮数
3. 在 `prepare_context()` 注入上游输出和辩论占位变量（`debate_round`、`turn_kind`、`opponent_arguments`、`debate_history` 等）
4. 在 `analyze()` 中依次调用 `load_debate_config` → `prepare_evidence` → `resolve_phase_models` → `run_phase`（按轮循环）→ `run_judge` → `finalize_debate`

模板在同一条 YAML 下声明 `debate` 段，每个阶段提供 `prompts.system/user/forced_final/output_repair`：

```yaml
debate:
  max_rounds: 1                 # RM 支持 1-3（默认 2）；Risk 固定 1
  max_tool_rounds_per_turn: 1
  max_output_repairs: 1
  max_citations_per_turn: 24
  max_key_points: 10
  max_evidence_per_claim: 3
  history_mode: last_round      # last_round | full
  max_history_chars: 8000
  history_earlier_turn_chars: 1200
  aggressive_model_tier: quick
  conservative_model_tier: quick
  neutral_model_tier: quick
  judge_model_tier: deep
  aggressive:
    prompts: {system: ..., user: ..., forced_final: ..., output_repair: ...}
  # conservative / neutral / judge 同理
```

多轮辩论的阶段名与 `max_rounds` 对应：第 1 轮执行 `sides` 中的开篇阶段，第 2..N 轮执行额外阶段（如 `bull_rebuttal` / `bear_rebuttal`），最后由 judge 综合。`run_phase(phase_key=..., turn_kind=..., debate_round=...)` 可让同一份统计和模板区分开篇与 rebuttal。

约定：

- 各辩论方输出 `argument` + `key_points: [{claim, evidence_ids}]`，`cited_evidence` 由平台汇总
- 每个辩方通过 `opponent_arguments` 获得其他已发言方的最近论点（`latest_by_side`），提示词应要求点名回应、不复述历史；`opponent_argument` 仍保留为最近一位发言者的论点
- `max_key_points` / `max_evidence_per_claim` / `max_citations_per_turn` 会渲染进阶段提示词，模板应明确写出上限
- user 消息应重申 `{{ output_language }}`，避免模型跟随证据或上游分析的语言
- judge 输出角色最终合同字段，并用 `key_evidence_summary` 派生最终引用
- transcript 写入 `outputs/<role>_debate.json`，每轮 turn 记录 `round` / `phase`，不改动角色对外输出字段
- `history_mode=last_round`（默认）保留最近一轮完整内容、更早轮次截断；`full` 保留全部但受 `max_history_chars` 总长度限制
- `max_rounds` 超出已实现范围时必须显式报错，不能静默降级
- 引用数、每条论点证据数和引用总数超限时只告警，不静默裁剪论点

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

## 8. 可运行示例

仓库的 `examples/` 目录提供由浅入深的示例。示例不强制使用产品内部的 LangChain/LangGraph 角色实现，推荐从 `RoleBase` + `.j2` + 普通 LLM message 开始。

| 示例 | 展示内容 | 运行方式 |
| --- | --- | --- |
| `examples/01_minimal_provider` | 最小 `DataProvider` 和 canonical news payload | `python examples/01_minimal_provider/smoke.py` |
| `examples/02_custom_role` | 自定义 role + `.j2` 模板 + plain LLM message + 简单 PM | `tradingagents run --ticker DEMO --config examples/02_custom_role/config.yaml --plugin-dir examples/02_custom_role` |
| `examples/03_validation_rule` | 确定性 validation rule | `python examples/03_validation_rule/smoke.py` |
| `examples/04_full_team_simple` | 3 个分析角色 + 简单 PM，mock provider/LLM 离线运行 | `tradingagents run --ticker DEMO --config examples/04_full_team_simple/config.yaml --plugin-dir examples/04_full_team_simple` |

`02` 和 `04` 使用 mock provider 和 mock LLM，不需要 API Key。示例跟随当前主分支；v1.0 发版准备期间已在当前代码上复核 `plan` 和示例运行命令（结果记录见 [`../examples/README.md`](../examples/README.md) 与 [`release-checklist.zh-CN.md`](release-checklist.zh-CN.md)）。

校验规则开发、`tradingagents validation`、`tradingagents adjust`（含 V-005 逐项人工确认豁免）以及 PM/finalize 门禁见 [`validation-guide.zh-CN.md`](validation-guide.zh-CN.md) 和 [`manual-review.zh-CN.md`](manual-review.zh-CN.md)；Agent skills 见 [`skills.zh-CN.md`](skills.zh-CN.md)。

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

实现新 `DataProvider` 时，确保 `RawEvidence.raw_payload` 是 **可 JSON 序列化的 dict**。报告关键类型必须归一化到本节约定的 canonical schema；不能把 `Close` / `close` / `c`、CSV / list、`N/A` 字符串等差异直接留给模型处理。

Provider 无法提供数据（抓取失败、无记录或空结果）时必须返回空列表 `[]`，不得返回空载荷或只带 `error` / `withheld` 标记的占位 `RawEvidence`；`DataRouter` 会过滤这类占位载荷并跳过落盘，不写入 `runs/<run_id>/raw/` 或 `evidence_manifest.json`。缺少该证据类型时由分析师按数据缺口披露，不得伪造数据。

`DataRouter` 在落盘前调用 `tradingagents/providers/canonical.py`：

- 能识别的源结构会被转换成 canonical payload；
- 无法转换时回退到原始 payload，并记录 `run.canonical_payload_failed`；
- 不符合 canonical schema 时记录 `run.canonical_schema_warning`，提前暴露 provider 问题；
- `financials_raw` 等 provider-specific 类型缺少最小信封字段时记录 `run.canonical_envelope_warning`，只告警、不阻断本次分析。

Provider 专属字段应在该 provider 的 schema 中说明；只有跨角色、跨来源成立的数据语义才放入 `config/evidence_types/`。Evidence 索引/schema 工具应如实反映实际字段。

### 9.5 Canonical Payload 合同

以下类型必须满足 canonical schema。字段名统一使用小写 `snake_case`；数值字段必须是 JSON number 或 `null`，不能是 `"N/A"`、`"1.2B"`、带货币符号的字符串；时间序列按日期升序排列。

> `canonical.py` 中的字段映射只用于兼容现有预置 provider 的已知源结构，不是可扩展的字段 alias 注册表。新增 provider 应直接输出 canonical payload；不要把更多 provider 变体堆进映射表。

#### `market_raw_kline`

```json
{
  "schema_version": "1",
  "source": "sina",
  "records": 243,
  "date_range": {"start": "2025-12-08", "end": "2026-12-08"},
  "columns": ["date", "open", "high", "low", "close", "volume", "amount"],
  "data": [
    {"date": "2026-12-08", "open": 3.6, "high": 3.82, "low": 3.57, "close": 3.8, "volume": 21883926.0, "amount": 81335012.0}
  ]
}
```

- 只允许一个 canonical `data` 列表，不再同时保存 `csv` 或 `sample`。
- `date` 使用 `YYYY-MM-DD`；数值字段统一为 number 或 null。
- 必须保存请求窗口内的完整数据，不能只保存 `head(N)` 预览。

#### `market_indicators`

```json
{
  "schema_version": "1",
  "indicator": "rsi",
  "config": {"func": "rsi", "window": 14, "col": "close"},
  "description": "RSI...",
  "as_of_date": "2026-12-08",
  "look_back_days": 365,
  "values": {"2026-12-08": 51.195, "2026-12-07": null}
}
```

- `values` 必须是日期到 number/null 的映射。
- 非交易日或缺失值使用 `null`，不要写 `"N/A: Not a trading day"` 等字符串。

#### `market_verified_snapshot`

```json
{
  "schema_version": "1",
  "symbol": "300737",
  "latest_date": "2026-12-08",
  "as_of_date": "2026-12-08",
  "price": 3.8,
  "open": 3.6,
  "high": 3.82,
  "low": 3.57,
  "close": 3.8,
  "prev_close": 3.61,
  "pct_change": 5.263,
  "volume": 21883926.0,
  "amount": 81335012.0,
  "indicators": {"rsi": 51.195},
  "recent_closes": {"2026-12-08": 3.8}
}
```

- 快照字段必须平铺；不能只放在 `snapshot` 文本块里。
- `snapshot` 文本不再作为 canonical 字段保存。

#### `news_raw` / `global_news_raw`

```json
{
  "schema_version": "1",
  "symbol": "300737",
  "articles": [
    {
      "title": "...",
      "summary": "...",
      "published_at": "2026-10-30T09:57:59",
      "url": "https://...",
      "source": "..."
    }
  ]
}
```

- 文章字段统一为 `title`、`summary`、`published_at`、`url`、`source`。
- 不接受 `pub_time`、`pub_date`、`link`、`publisher`、`content` 等 provider 变体作为最终字段。

#### `macro_raw`

```json
{
  "schema_version": "1",
  "indicator": "cpi",
  "name": "CPI",
  "as_of_date": "2026-12-08",
  "latest_data_date": "2026-10",
  "look_back_days": 365,
  "data": [{"date": "2026-10", "value": 100.7}],
  "report": "optional provider narrative"
}
```

- `data` 按日期升序排列；FRED 等文本型 provider 也必须补充结构化 `data`。
- `report` 只能作为补充叙述，不能替代 `data`。

#### 常见 `source_path` 示例

```text
market_raw_kline        -> data.242.close
market_indicators       -> values.2026-12-08
market_verified_snapshot -> price
news_raw                -> articles.0.summary
macro_raw               -> data.0.value
```

#### Provider-specific 类型

`financials_raw`、`fundamentals_raw`、`insider_raw`、`sentiment_social_*` 暂不做跨 provider 语义归一化。它们仍必须：

- 使用 JSON-serializable dict；
- 在 provider schema 中明确字段含义、单位和 provider/method 限定；
- `financials_raw` 保持 `statement_type`、`freq`、`csv` 三个 envelope 字段，CSV 行项目名称可以保留 provider 原始标签；
- `financials_raw` 应尽量补充 `periods`、`period_format`、`row_count`、`sort`、`latest_data_date`，让下游不必靠“猜最新”。这些字段缺失时只记 `run.canonical_envelope_warning`，不阻断分析；
- 财报 CSV 可以按 provider 原始顺序（例如 AKShare Sina 为降序）保存；证据工具会按 `报告日` / `report_date` / `date` 等期间列选择最新 N 行，不依赖文件顺序，但仍建议 provider 提供 `periods` / `sort` 元数据；
- 同一 payload 内不要同时输出内容重复的 `fields` 与 `raw_table`，避免证据工具重复计入 token；
- 不允许把 provider 字段差异伪装成 canonical 字段。

新增或修改 provider 时，至少添加 canonical payload 测试和 `DataRouter` 落盘测试。不能只验证 provider 能返回数据，还要验证下游看到的结构符合本节合同。
