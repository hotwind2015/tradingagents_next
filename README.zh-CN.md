# TradingAgents Next

[English](README.md) | 简体中文

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/hotwind2015/tradingagents_next?style=social)](https://github.com/hotwind2015/tradingagents_next)

TradingAgents Next 是一个面向指定股票标的的、配置驱动的多智能体投资分析框架。项目受到 [TradingAgents](https://github.com/TauricResearch/TradingAgents) 启发，重点提升分析流程的可配置性和扩展性：可以组合分析角色、数据提供者和大语言模型提供者，并根据角色间的数据依赖自动编排执行。

本项目生成研究分析报告，不会执行交易，也不构成投资建议。

## 功能概览

- **可配置分析团队**：通过 YAML 配置分析角色、团队成员、模型档位及所需数据。
- **可扩展插件**：支持自定义分析角色、数据提供者（DataProvider）和 LLM 提供者。
- **DAG 分析流程**：根据角色声明的输入和输出依赖自动安排执行顺序。
- **证据与运行记录**：保存有效配置、数据证据、角色输出、提示词、运行日志和最终报告，便于追溯。
- **多语言报告**：默认生成中文报告，也可切换为英文。

## 系统架构与执行流程

```mermaid
flowchart TD
    Input["标的代码与 YAML 配方"] --> Orchestrator["分析流程编排"]
    Orchestrator --> Evidence["获取所需证据"]
    Evidence --> Analysts["分析角色 (DAG)"]
    Analysts --> Manager["项目经理汇总结果"]
    Manager --> Report["最终 Markdown 报告"]
```

配方中的 `team`、`consumes` 和 `produces` 决定参与分析的角色及其依赖关系。数据源、角色和大模型由内置或自定义插件提供；Jinja2 模板负责组装提示词。证据、角色输出和运行记录保存在 `runs/<run_id>/` 下。

### 默认团队的 DAG 示例

各分析角色分别消费证据并产出研究结果；研究与风险层在角色内部执行多视角辩论，随后由 Reporter 起草报告、项目经理审核并落盘。图中的分支表示依赖关系，不代表并发执行；实际 DAG 由配方决定。

```mermaid
flowchart TD
    Evidence["数据提供者获取的证据"] --> Market["市场分析师: market_outlook"]
    Evidence --> Sentiment["情绪分析师: sentiment_report"]
    Evidence --> News["新闻分析师: news_impact"]
    Evidence --> Fundamentals["基本面分析师: fundamental_score"]

    Market --> Research["研究经理: 多轮多空辩论 -> research_conclusion"]
    Sentiment --> Research
    News --> Research
    Fundamentals --> Research

    Market --> Price["价格结构: price_structure_analysis"]
    Research --> Price

    Research --> Risk["风险经理: risk_assessment（三方风险辩论）"]
    Price --> Risk
    Market --> Risk
    Sentiment --> Risk
    News --> Risk
    Fundamentals --> Risk

    Risk --> Reporter["Reporter: 报告草稿"]
    Reporter --> Review["项目经理: 审核 + 定稿"]
    Review --> Final["最终 Markdown/HTML 报告"]
```

## 环境要求

- Python 3.11 或更高版本
- 获取行情、基本面和新闻数据需要网络连接
- 使用默认 LLM 提供者进行真实分析时，需要可用的 OpenAI 兼容 API 及 API Key

## 安装

`pyproject.toml` 同时支持 [uv](https://docs.astral.sh/uv/) 和 pip。建议使用虚拟环境隔离项目依赖。

使用 uv（在项目根目录执行）：

```bash
uv sync                        # 按 pyproject.toml 创建/同步环境
uv run tradingagents run --ticker AAPL
```

使用 pip（可编辑安装，仍然兼容）：

```bash
pip install -e .
```

Anthropic / Google 模型的可选依赖：

```bash
uv sync --extra anthropic      # 或：pip install -e ".[anthropic]"
uv sync --extra google         # 或：pip install -e ".[google]"
```

项目没有 `requirements.txt`；`pyproject.toml` 是 uv 和 pip 共用的唯一依赖来源。`uv sync` 可能会在项目根目录生成 `uv.lock` 锁文件。下文命令写作 `tradingagents ...`；如果使用 uv 且没有激活 `.venv`，请在命令前加 `uv run`（例如 `uv run tradingagents run --ticker AAPL`）。

## 快速开始

### 默认配置

```bash
tradingagents run --ticker AAPL
```

默认配置位于 `config/default.yaml`，使用 `yfinance` 获取行情、基本面和新闻数据，使用 `FRED` 获取宏观经济指标，通过 OpenAI 兼容的 LLM 提供者生成分析。运行前，复制 `.env.example` 为 `.env` 并填写 API 密钥：

```bash
cp .env.example .env        # macOS/Linux
Copy-Item .env.example .env # Windows PowerShell
```

```dotenv
# LLM（必需）
TRADINGAGENTS_LLM_API_KEY=your-api-key
TRADINGAGENTS_LLM_MODEL=gpt-4o-mini
# 如使用兼容服务，可按服务商要求设置：
# TRADINGAGENTS_LLM_BASE_URL=https://your-provider.example/v1

# FRED 宏观经济数据（完整分析必需）
TRADINGAGENTS_FRED_API_KEY=your-fred-api-key
# 免费申请：https://fred.stlouisfed.org/docs/api/api_key.html
```

`TRADINGAGENTS_LLM_BASE_URL` 为可选项。请勿将包含真实密钥的 `.env` 文件提交到版本库。

`TRADINGAGENTS_LLM_API_KEY`、`TRADINGAGENTS_LLM_MODEL`、`TRADINGAGENTS_LLM_BASE_URL` 是 `models.provider` 所指定主 provider（默认 `openai`）的回退配置。若某个档位单独指定了其他 provider（例如 `deep.provider: deepseek`），该档位必须在 YAML 中配置 `model`，并通过 `api_key_env` 或 provider 标准环境变量读取 Key（`deepseek` 使用 `DEEPSEEK_API_KEY`，`anthropic` 使用 `ANTHROPIC_API_KEY`，`google` 使用 `GOOGLE_API_KEY`，以此类推）。

A 股分析可使用 `config/default_cn.yaml`，数据源切换为 AKShare（行情、财务、新闻、宏观），不需要 FRED：

```bash
tradingagents run --ticker 300432 --config ./config/default_cn.yaml
```

当前 AKShare 插件没有 A 股社交情绪数据源，Sentiment Analyst 会明确披露该数据缺口。

A 股行情快照会尽量从东方财富补充 PE/PB、总市值/流通市值、行业、总股本/流通股和上市日期；可通过 `akshare_kline` 的 `enrich_valuation` / `enrich_company_info` 关闭。

`quick` 和 `deep` 可以分别使用不同的 provider、模型、端点和 Key 环境变量。API Key 仍通过 `.env` / 环境变量提供，`config/default.yaml` 或用户配置只保存端点与运行参数：

```yaml
models:
  provider: openai
  quick:
    provider: openai
    model: gpt-4o-mini
    temperature: 0.1
    max_tokens: 2000
    timeout: 120
    api_key_env: OPENAI_API_KEY
  deep:
    provider: deepseek
    model: deepseek-chat
    base_url: https://api.deepseek.com
    api_key_env: DEEPSEEK_API_KEY
    temperature: 0.2
    max_tokens: 8000
    timeout: 300
  provider_args:
    openai:
      rpm: 30
    deepseek:
      rpm: 20
```

`deepseek` 是内置的 OpenAI 兼容 provider，默认 `base_url` 为 `https://api.deepseek.com`，示例中的 `base_url` 可以省略。provider 级运行参数（如 `rpm`、`tpm`、`request_timeout`）放在 `models.provider_args.<provider>` 下；档位配置会覆盖 `provider_args`。

内置 provider 包括 OpenAI 兼容族（`openai`、`deepseek`、`qwen`、`qwen-cn`、`glm`、`glm-cn`、`minimax`、`minimax-cn`、`openrouter`、`mistral`、`kimi`、`groq`、`nvidia`、`ollama`、`xai`、`openai_compatible`）、`anthropic`、`google` 和 `mock`。选择 `anthropic` / `google` 时需要安装可选依赖：`pip install tradingagents[anthropic]` / `pip install tradingagents[google]`，使用 uv 时为 `uv sync --extra anthropic` / `uv sync --extra google`（在源码目录中也可用 `pip install -e ".[anthropic]"`）。未指定 `api_key_env` 时，框架会按 provider 读取标准环境变量（如 `OPENAI_API_KEY`、`DEEPSEEK_API_KEY`、`ANTHROPIC_API_KEY`、`GOOGLE_API_KEY`）。

### 模型选择建议

长报告分析和逐条证据引用对模型的长上下文能力、指令遵循和数字抄写稳定性要求较高。`quick` 档位可以使用较轻量的模型；`deep` 档位（研究裁决、风险裁决、Reporter）建议选择各家的旗舰或次旗舰通用模型，例如 OpenAI GPT-5 系列、Anthropic Claude Sonnet/Opus、Google Gemini Pro、DeepSeek V3/R1、Qwen-Max 等，具体可用型号以你的服务商为准。

报告使用目标输出语言，因此语言能力也值得考虑：英文报告（`--lang en-US`）建议使用对英文理解和写作能力更强的模型，如 ChatGPT / Claude；中文报告（`--lang zh-CN`，默认）建议使用对中文能力更强的模型，如 Qwen / DeepSeek。请与上面的长上下文、指令遵循和数字稳定性建议结合考虑；没有单一模型在所有语言和 provider 上都最优。

**默认推荐的数据源 + 报告语言组合**：AKShare 分析 A 股 → 中文报告（`zh-CN`，`config/default_cn.yaml` 默认）；Yahoo / yfinance + FRED 分析美股 → 英文报告（`--lang en-US`）。不推荐跨语言报告（例如 A 股英文报告）：单位、量词和术语转换无法穷举，容易产生表达偏差。详见 [`docs/configuration.zh-CN.md`](docs/configuration.zh-CN.md) §4.1。

> **测试提示**：本项目测试中观察到 NVIDIA `nemotron-3-ultra-550b-a55b` 在长报告任务里出现过数值放大（如把 17.32 亿写成 173.2 亿）、单位/期间抄写偏差和引用简写（如 `ev-0002/03`）；该观察仅针对本项目的长报告场景，不代表模型在其他任务上的整体表现。平台的 `data_refs`、`report_numeric_scale` 和引用校验会拦截这些问题，但会增加人工复核和修正成本。若使用该模型或同类模型，建议把 `deep` 档位换成更强的模型，并保留默认阻断模式；出报告后重点抽查金额、单位和证据引用。

### 自定义配置和插件

通过 `--config` 指定 YAML 配方，并通过 `--plugin-dir` 加载自定义插件：

```bash
tradingagents run --ticker AAPL --config ./my_config/mock_test.yaml --plugin-dir=./my_plugins
```

完整的 provider、LLM、role 插件实现、Jinja2 模板和 Mock 配方示例见[插件开发参考](docs/plugin-development.zh-CN.md)。`tests/` 中的测试套件（不随发行包分发）与 `plugins/` 示例目录不在 PyPI 包内，因此指南中包含了可自行复制的示例。

后续分析能力演进方向见[分析能力演进路线图](docs/analysis-roadmap.zh-CN.md)：Research Manager 多轮辩论、专业分析师扩展和校验逻辑纠偏。

## 配置说明

默认配置见 `config/default.yaml`。用户配置会与默认配置合并，可在其中调整：

- `roles`：角色 ID、输入/输出数据、提示词模板和模型档位（`quick` 或 `deep`）。
- `team`：参与分析的角色列表和最终报告角色。
- `data.provider_chain`：每类证据使用的数据提供者及其顺序。
- `models.provider`：默认 LLM 提供者 ID；`models.quick` 和 `models.deep`：不同模型档位，可分别设置 `provider`、`model`、`base_url`、`api_key_env`、`temperature`、`max_tokens`、`timeout`、`rpm` 等；`models.provider_args`：按 provider 分组的高级参数（如 `rpm`、`tpm`、`request_timeout`）。
- 有界分析循环会用 `langchain_core.messages.trim_messages` 裁剪历史，并在每次请求前截断过大的工具结果；可选控制项为 `max_context_tokens`（默认 `900000`）、`max_tool_output_tokens`（默认 `30000`）和 `max_context_retries`（默认 `3`），可配置在 `models.quick` / `models.deep` 或 `models.provider_args.<provider>` 下。若 provider 仍返回上下文超限，循环会以更小预算有限重试。
- `output.lang`：报告语言，例如 `zh-CN` 或 `en-US`。
- `prompt_persistence`：提示词保存策略，可设为 `full`、`digest` 或 `off`。

当工具结果超过 `max_tool_output_tokens` 时，平台会在发给模型前截断，并在运行日志中记录类似 `research_manager_bear 工具 get_evidence_fields 输出从 94563 tokens 截断以适配模型上下文窗口` 的提示。这是正常的有界上下文预算保护，不是程序错误：完整证据仍原样保存在 `runs/<run_id>/raw/`，模型仍可继续用 `get_evidence_fields` 按字段读取需要的内容。可通过 `models.quick.max_tool_output_tokens` / `models.deep.max_tool_output_tokens`（或 `models.provider_args.<provider>.max_tool_output_tokens`）以及相关的 `max_context_tokens` / `max_context_retries` 调整限制。

命令行也可以直接覆盖配置项：

```bash
# 将报告语言设为英文
tradingagents run --ticker AAPL --lang en-US

# 覆盖配置中的任意键（点号表示嵌套字段）
tradingagents run --ticker AAPL --set models.deep.model=gpt-4o

# 可重复指定多个插件目录
tradingagents run --ticker AAPL --plugin-dir=./my_plugins --plugin-dir=./my_more_plugins
```

## 扩展插件

插件目录会递归扫描其中的 Python 文件。插件类需要声明 `plugin_type` 及对应 ID：

| 插件类型 | ID 属性 | 用途 |
| --- | --- | --- |
| `provider`（DataProvider） | `provider_id` | 提供分析角色所需的证据数据 |
| `role` | `role_id` | 执行分析或汇总报告 |
| `llm` | `llm_id` | 调用大语言模型 |

配置中的 provider、role 和 LLM ID 必须与插件声明的 ID 一致。自定义分析师、项目经理和报告审核的提示词模板可以放在插件目录下的 `templates/` 中，并在角色配置中引用；模板以 Jinja2 渲染。插件模板搜索目录为每个 `--plugin-dir` 下的 `templates/`，例如 `./plugins/templates/`。

最终报告由默认 Reporter preset 的 `report_spec.yaml`（`templates/report/default/report_spec.yaml`）生成草稿，再由项目经理使用 `templates/review/pm_review_spec.yaml` 审核后落盘。

## 运行结果与续跑

默认情况下，每次运行都会在 `runs/<run_id>/` 下生成记录，通常包括：

- `report/<ticker>_<preset>_<语言>_<时间戳>.md` 和 `.html`：最终分析报告；未经审核的草稿保存为 `report/draft_<ticker>_<preset>_<语言>.md`
- `effective_config.yaml`：本次运行使用的有效配置
- `evidence_manifest.json`、`raw/`：证据清单及原始数据
- `outputs/`：各角色的结构化输出，包括 `report_review.json`、`data_feedback.json`、`orchestration_plan.json`，以及辩论记录 `research_debate.json` / `risk_debate.json`
- `prompts/`：按提示词保存策略记录的提示词
- `run.log`、`integrity.chain`：运行日志和证据完整性记录

若运行中断，可使用原运行 ID 继续执行：

```bash
tradingagents run --resume <run_id>
```

## 编排模式与计划

PM 的分析师编排配置位于 `roles.project_manager.args.orchestration`：

```yaml
roles:
  project_manager:
    args:
      orchestration:
        analyst_mode: sequential   # sequential | parallel | auto
        max_parallel: 4
        respect_dependencies: true
```

分析师依赖由各自的 `consumes` / `produces` 推导，不需要在编排配置里重复声明。这就是生产/消费契约在编排阶段的应用：角色声明自己生产什么、消费什么，PM 据此推导执行 DAG。

`max_parallel` 是角色并发上限；实际 LLM 请求仍受 `models.quick/deep.rpm` 限流。共享 API key、TPM 或 provider 侧并发限制仍可能触发 429，需保守配置并依赖有界重试。

下游角色可以通过 `evidence_access` 继承上游引用闭包，但只能读取有界的被引用证据用于核验；不得发现新证据、重新计算上游分析或扩大分析范围。

```yaml
roles:
  risk_manager:
    args:
      evidence_access:
        mode: upstream_transitive
        max_reads: 10
        lineage_depth: 1
```

运行前可以只读查看实际编排：

```bash
tradingagents plan --config config/default.yaml
```

输出会列出拓扑顺序、首批可执行角色、依赖层级和上游依赖；运行日志和 `outputs/orchestration_plan.json` 使用同一份计划。

### 本地调试：校验仅报告

验证新分析能力时，可以让确定性校验继续运行，但临时不拦截下游：

```dotenv
TRADINGAGENTS_VALIDATION_BLOCKING=0
```

- 规则照常执行并记录 issues，`status` 降级为 `warning`，`data_ref_validation.downstream_allowed` 保持可用
- PM 审核的 `unresolved high-severity` 和 `impact=analysis` 问题不再阻止定稿，改为写入 `report_review.json` 的 `validation.suppressed` 并记录 warning
- 首次生效时 `run.log` 会输出一次提示
- 正式评估前删除该变量或设为 `1`

## 命令行参数

```text
tradingagents run (--ticker <标的代码> | --resume <run_id>)
  [--config <YAML路径>]
  [--plugin-dir <插件目录> ...]
  [--lang <语言代码>]
  [--set KEY=VALUE ...]

tradingagents plan [--config <YAML路径>] [--set KEY=VALUE ...] [--format table|json] [--output <路径>]

tradingagents status --run-id <run_id> [--format text|json] [--output <路径>]

tradingagents selftest --suite flow [--format markdown|json] [--output <路径>] [--workdir <路径>]

tradingagents feedback [--runs-dir runs] [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--include-unread]

tradingagents evidence {list,show,graph,verify,type-report} ... --task-id <run_id>

tradingagents validation --run-id <run_id> [--role <role_id>] [--format text|json] [--attempt <n>] [--suggest-corrections <路径>]

tradingagents adjust --run-id <run_id> [--role <role_id> --ref-id <ref_id> --field <字段> --new-value <值> --reason <原因>] [--file <路径>] [--allow-unverified] [--dry-run]
```

校验、修正与续跑的完整流程见 [`docs/user-guide.zh-CN.md`](docs/user-guide.zh-CN.md)、[`docs/manual-review.zh-CN.md`](docs/manual-review.zh-CN.md) 和 [`docs/validation-guide.zh-CN.md`](docs/validation-guide.zh-CN.md)。

## 发版说明与文档

- [发版说明索引](docs/release-notes/README.md)
- [v1.0.0 发版说明](docs/release-notes/1.0.0.zh-CN.md)
- [项目文档索引](docs/README.md)

## 项目结构

```text
config/          默认 YAML 配置
templates/       内置分析角色及报告模板
i18n/            按领域分层的多语言文案（zh-CN、en-US）
skills/          OpenCode Agent 使用的项目级 skills
tradingagents/   CLI、编排、配置、角色、数据、LLM 和报告实现
docs/            用户、开发、校验和发版文档
examples/        可运行的 provider / role / 校验规则 / 完整团队示例
tests/           内部测试套件和测试插件（不随发行包分发）
```

## 开发流程

本项目采用**示例驱动开发**模式：

```bash
# 1. 离线流程回归（不联网、不调用 LLM）
tradingagents selftest --suite flow

# 2. 离线示例 smoke 检查
python examples/01_minimal_provider/smoke.py
python examples/03_validation_rule/smoke.py

# 3. 离线示例运行（mock provider/LLM，不需要 API Key）
tradingagents run --ticker DEMO --config examples/02_custom_role/config.yaml --plugin-dir examples/02_custom_role
tradingagents run --ticker DEMO --config examples/04_full_team_simple/config.yaml --plugin-dir examples/04_full_team_simple
```

示例目录和 mock 与真实配置对照见 [`examples/README.md`](examples/README.md) 和[插件开发参考](docs/plugin-development.zh-CN.md)。

## 开源协议

本项目采用 [Apache License 2.0](LICENSE) 开源。使用、修改或分发本项目时，请遵守协议条款。

## 致谢

- 本项目的大部分代码在 **DeepSeek** 的协助下完成，感谢 DeepSeek 提供的帮助。
- 感谢 **NVIDIA** 提供的 `nemotron-3-ultra-550b-a55b` 大模型，本项目使用该模型进行测试。
- 感谢 **GitHub Copilot** 在代码优化和多语言处理方面提供的协助。
- 感谢 [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents) 为本项目提供设计灵感。
