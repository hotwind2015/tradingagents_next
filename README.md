# TradingAgents Next

English | [简体中文](README.zh-CN.md)

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/hotwind2015/tradingagents_next?style=social)](https://github.com/hotwind2015/tradingagents_next)

TradingAgents Next is a config-driven multi-agent framework for investment research on a specified stock ticker. Inspired by [TradingAgents](https://github.com/TauricResearch/TradingAgents), this project focuses on making the analysis workflow more configurable and extensible through pluggable analyst roles, data providers, and LLM providers.

This project generates research reports only. It does not execute trades and does not provide investment advice.

## Features

- **Configurable analysis teams**: Define analyst roles, team members, model tiers, and required evidence in YAML.
- **Extensible plugins**: Add custom analyst roles, data providers (`DataProvider`), and LLM providers.
- **DAG-based workflow**: Build the execution graph from each role's declared inputs and outputs.
- **Evidence and run records**: Preserve effective configuration, evidence, role outputs, prompts, logs, and reports for traceability.
- **Multilingual reports**: Generate reports in Simplified Chinese or English.

## Architecture and Execution Flow

```mermaid
flowchart TD
    Input["Ticker and YAML recipe"] --> Orchestrator["Analysis orchestration"]
    Orchestrator --> Evidence["Collect required evidence"]
    Evidence --> Analysts["Analyst roles (DAG)"]
    Analysts --> Manager["Project manager synthesizes results"]
    Manager --> Report["Final Markdown report"]
```

The recipe's `team`, `consumes`, and `produces` settings determine which analyst roles run and how they depend on each other. Built-in or custom plugins provide the data sources, roles, and LLMs; Jinja2 templates prepare prompts. Evidence, role outputs, and run records are saved under `runs/<run_id>/`.

### Default Team DAG Example

Analyst roles consume evidence and produce their research independently. The research and risk layers run internal multi-perspective debates, then the reporter drafts the report and the project manager reviews and finalizes it. Branches represent dependencies, not concurrent execution; the actual graph is determined by the recipe.

```mermaid
flowchart TD
    Evidence["Evidence from data providers"] --> Market["Market Analyst: market_outlook"]
    Evidence --> Sentiment["Sentiment Analyst: sentiment_report"]
    Evidence --> News["News Analyst: news_impact"]
    Evidence --> Fundamentals["Fundamentals Analyst: fundamental_score"]

    Market --> Research["Research Manager: multi-round bull/bear debate -> research_conclusion"]
    Sentiment --> Research
    News --> Research
    Fundamentals --> Research

    Market --> Price["Price Structure: price_structure_analysis"]
    Research --> Price

    Research --> Risk["Risk Manager: risk_assessment (three-way debate)"]
    Price --> Risk
    Market --> Risk
    Sentiment --> Risk
    News --> Risk
    Fundamentals --> Risk

    Risk --> Reporter["Reporter: draft report"]
    Reporter --> Review["Project Manager: review + finalize"]
    Review --> Final["Final Markdown/HTML report"]
```

## Requirements

- Python 3.11 or later
- Network access to retrieve market, fundamental, and news data
- An available OpenAI-compatible API and API key for real analysis with the default LLM provider

## Installation

`pyproject.toml` works with both [uv](https://docs.astral.sh/uv/) and pip. Using a virtual environment is recommended to isolate project dependencies.

With uv (from the project root):

```bash
uv sync                        # create/sync the environment from pyproject.toml
uv run tradingagents run --ticker AAPL
```

With pip (editable install, still supported):

```bash
pip install -e .
```

Optional dependencies for Anthropic and Google models:

```bash
uv sync --extra anthropic      # or: pip install -e ".[anthropic]"
uv sync --extra google         # or: pip install -e ".[google]"
```

There is no `requirements.txt`; `pyproject.toml` is the single dependency source for both uv and pip. `uv sync` may generate a `uv.lock` lockfile in the project root. Commands in this README are written as `tradingagents ...`; if you use uv without activating `.venv`, prefix them with `uv run` (for example `uv run tradingagents run --ticker AAPL`).

## Quick Start

### Default Configuration

```bash
tradingagents run --ticker AAPL
```

The default configuration is `config/default.yaml`. It uses `yfinance` for market, fundamental, and news data, `FRED` for macroeconomic indicators, and an OpenAI-compatible LLM provider for analysis. Before running, copy `.env.example` to `.env` and fill in your API keys:

```bash
cp .env.example .env        # macOS/Linux
Copy-Item .env.example .env # Windows PowerShell
```

```dotenv
# LLM (required)
TRADINGAGENTS_LLM_API_KEY=your-api-key
TRADINGAGENTS_LLM_MODEL=gpt-4o-mini
# For a compatible service, configure this as required by your provider:
# TRADINGAGENTS_LLM_BASE_URL=https://your-provider.example/v1

# FRED macroeconomic data (required for full analysis)
TRADINGAGENTS_FRED_API_KEY=your-fred-api-key
# Get a free key at https://fred.stlouisfed.org/docs/api/api_key.html
```

`TRADINGAGENTS_LLM_BASE_URL` is optional. Do not commit a `.env` file containing real credentials.

`TRADINGAGENTS_LLM_API_KEY`, `TRADINGAGENTS_LLM_MODEL`, and `TRADINGAGENTS_LLM_BASE_URL` are fallbacks for the primary provider configured by `models.provider` (default `openai`). A tier that selects a different provider (for example `deep.provider: deepseek`) must set `model` in YAML and reads its key from `api_key_env` or the provider's standard environment variables (`DEEPSEEK_API_KEY` for `deepseek`, `ANTHROPIC_API_KEY` for `anthropic`, `GOOGLE_API_KEY` for `google`, and so on).

For A-share analysis, use `config/default_cn.yaml`. It switches market, fundamental, news, and macro data to AKShare and does not require FRED:

```bash
tradingagents run --ticker 300432 --config ./config/default_cn.yaml
```

The current AKShare plugin has no A-share social-sentiment providers, so the Sentiment Analyst will explicitly disclose that coverage gap.

The A-share market snapshot is enriched with PE/PB, total/circulating market cap, industry, share counts, and listing date from Eastmoney when available. Disable this with `akshare_kline.enrich_valuation` / `enrich_company_info`.

The `quick` and `deep` tiers can use different providers, models, endpoints, and key environment variables. API keys still come from `.env` or environment variables; `config/default.yaml` and user recipes only store endpoints and runtime parameters:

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

`deepseek` is a built-in OpenAI-compatible provider whose default `base_url` is `https://api.deepseek.com`, so the `base_url` line in the example can be omitted. Provider-level runtime parameters such as `rpm`, `tpm`, and `request_timeout` go under `models.provider_args.<provider>`; tier values override `provider_args`.

Built-in providers include the OpenAI-compatible family (`openai`, `deepseek`, `qwen`, `qwen-cn`, `glm`, `glm-cn`, `minimax`, `minimax-cn`, `openrouter`, `mistral`, `kimi`, `groq`, `nvidia`, `ollama`, `xai`, `openai_compatible`), `anthropic`, `google`, and `mock`. Anthropic and Google require optional dependencies: `pip install tradingagents[anthropic]` / `pip install tradingagents[google]`, or with uv `uv sync --extra anthropic` / `uv sync --extra google` (in a checkout, `pip install -e ".[anthropic]"`). When `api_key_env` is omitted, standard provider keys are used (`OPENAI_API_KEY`, `DEEPSEEK_API_KEY`, `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`, and so on).

### Model Selection

Long-form report generation and per-claim evidence citation put a premium on long-context capability, instruction following, and stable number copying. The `quick` tier can use a smaller model; for `deep` (research judge, risk judge, and Reporter), prefer a flagship or near-flagship general model such as the OpenAI GPT-5 series, Anthropic Claude Sonnet/Opus, Google Gemini Pro, DeepSeek V3/R1, or Qwen-Max. Exact model availability depends on your provider.

Language also matters because the report is written in the target output language: English reports (`--lang en-US`) benefit from models with stronger English comprehension and writing (for example ChatGPT/GPT or Claude), while Chinese reports (`--lang zh-CN`, the default) benefit from models with stronger Chinese capability (for example Qwen or DeepSeek). Combine this with the long-context, instruction-following, and number-stability considerations above; no single model is best for every language or provider.

**Recommended data source + report language combinations**: AKShare for A-shares with Chinese reports (`zh-CN`, the default of `config/default_cn.yaml`); Yahoo/yfinance + FRED for US stocks with English reports (`--lang en-US`). Cross-language reports (for example an English report on A-shares) are not recommended: unit, quantifier, and terminology conversions cannot be exhaustively covered and tend to introduce expression drift. See [`docs/configuration.zh-CN.md`](docs/configuration.zh-CN.md) §4.1 (Chinese).

> **Testing note**: In this project's testing, NVIDIA `nemotron-3-ultra-550b-a55b` showed number magnification (for example 17.32 亿元 written as 173.2 亿元), unit/period copying drift, and shorthand citations such as `ev-0002/03` on long reports. This observation is specific to this project's long-report scenario and is not a general verdict on the model's capabilities. The platform's `data_refs`, `report_numeric_scale`, and citation checks catch these issues, but they increase manual review and correction effort. If you use this model or a similar one, prefer a stronger model for the `deep` tier, keep blocking validation enabled, and spot-check amounts, units, and citations in the final report.

### Custom Configuration and Plugins

Pass a YAML recipe with `--config` and load custom plugins with `--plugin-dir`:

```bash
tradingagents run --ticker AAPL --config ./my_config/mock_test.yaml --plugin-dir=./my_plugins
```

See the [Plugin Development Guide](docs/plugin-development.md) for complete provider, LLM, and role examples, Jinja2 templates, and a Mock recipe. The tracked `tests/` suite (excluded from the distributed package) and the `plugins/` example directory are not published inside the PyPI package, so the guide includes examples that you can copy into your own directories.

See the [analysis roadmap](docs/analysis-roadmap.zh-CN.md) (Chinese) for the planned PM orchestration modes, Research Manager debate subgraph, and professional analyst expansion.

## Configuration

The default configuration is in `config/default.yaml`. A user recipe is merged with the defaults and can define:

- `roles`: Role IDs, consumed and produced data types, prompt templates, and model tiers (`quick` or `deep`).
- `team`: Analyst roles and the final project manager role.
- `data.provider_chain`: Ordered data providers for each evidence type.
- `models.provider`: Default LLM provider ID; `models.quick` and `models.deep`: per-tier settings including `provider`, `model`, `base_url`, `api_key_env`, `temperature`, `max_tokens`, `timeout`, and `rpm`; `models.provider_args`: provider-specific advanced parameters, including the optional provider-level `tpm` quota.
- Bounded analysis loops trim history with `langchain_core.messages.trim_messages` and truncate oversized tool results before each request. Optional per-tier controls are `max_context_tokens` (default `900000`), `max_tool_output_tokens` (default `30000`), and `max_context_retries` (default `3`); they can be set under `models.quick` / `models.deep` or `models.provider_args.<provider>`. If a provider still reports a context-length error, the loop retries with a smaller budget.
- `output.lang`: Report language, such as `zh-CN` or `en-US`.
- `prompt_persistence`: Prompt persistence strategy: `full`, `digest`, or `off`.

When a tool result exceeds `max_tool_output_tokens`, the platform truncates it before sending it to the model and logs a message such as `research_manager_bear tool get_evidence_fields truncated from 94563 tokens to fit the model context window`. This is the normal bounded context budget at work, not a bug: the full evidence remains unchanged in `runs/<run_id>/raw/`, and the model can continue reading the fields it needs with `get_evidence_fields`. Adjust the limits with `models.quick.max_tool_output_tokens` / `models.deep.max_tool_output_tokens` (or `models.provider_args.<provider>.max_tool_output_tokens`) and the related `max_context_tokens` / `max_context_retries` keys.

Configuration values can also be overridden from the command line:

```bash
# Generate the report in English
tradingagents run --ticker AAPL --lang en-US

# Override any config key (use dots for nested fields)
tradingagents run --ticker AAPL --set models.deep.model=gpt-4o

# Specify multiple plugin directories
tradingagents run --ticker AAPL --plugin-dir=./my_plugins --plugin-dir=./my_more_plugins
```

## Plugin Extensions

The plugin manager recursively scans Python files in the specified directories. Each plugin class must declare a `plugin_type` and the corresponding ID:

| Plugin type | ID attribute | Purpose |
| --- | --- | --- |
| `provider` (`DataProvider`) | `provider_id` | Supplies evidence required by analyst roles |
| `role` | `role_id` | Performs analysis or synthesizes the final report |
| `llm` | `llm_id` | Calls a large language model |

Provider, role, and LLM IDs in the recipe must match the IDs declared by the plugins. Custom analyst, project manager, and report review prompt templates can be placed in a plugin directory's `templates/` folder and referenced in the role configuration. Templates are rendered with Jinja2. Each `--plugin-dir` contributes a `templates/` search path, for example `./my_plugins/templates/`.

The final report is generated from the default reporter preset's `report_spec.yaml` (`templates/report/default/report_spec.yaml`) and then reviewed by the Project Manager using `templates/review/pm_review_spec.yaml`. Plugin template paths are used for analyst, project manager, and review prompts.

## Run Artifacts and Resuming

By default, each run writes its records to `runs/<run_id>/`, typically including:

- `report/<ticker>_<preset>_<language>_<timestamp>.md` and `.html`: Final analysis report; the unreviewed draft is saved as `report/draft_<ticker>_<preset>_<language>.md`
- `effective_config.yaml`: Effective configuration used for the run
- `evidence_manifest.json` and `raw/`: Evidence manifest and raw data
- `outputs/`: Structured outputs from each role, including `report_review.json`, `data_feedback.json`, `orchestration_plan.json`, and the debate transcripts `research_debate.json` / `risk_debate.json`
- `prompts/`: Prompts saved according to the configured persistence strategy
- `run.log` and `integrity.chain`: Run log and evidence integrity record

If a run is interrupted, resume it with its run ID. The ticker is read from the original run so a resume cannot silently switch symbols; `--ticker` and `--resume` cannot be combined:

```bash
tradingagents run --resume <run_id>
```

## Analyst Orchestration

PM analyst orchestration is configured under `roles.project_manager.args.orchestration`:

```yaml
roles:
  project_manager:
    args:
      orchestration:
        analyst_mode: sequential   # sequential | parallel | auto
        max_parallel: 4
        respect_dependencies: true
```

Analyst dependencies are derived from each role's `consumes` / `produces`; they are not duplicated in the orchestration config. This is the producer/consumer contract applied to orchestration: roles declare what they produce and consume, and PM derives the execution DAG from those contracts.

`max_parallel` is a role concurrency cap. Actual LLM requests are still rate-limited by `models.quick/deep.rpm`; setting `models.provider_args.<provider>.tpm` additionally applies a process-local TPM window based on estimated input tokens. Shared API keys, server-side TPM limits, or provider-side concurrency limits can still produce 429 responses, so keep these settings conservative and rely on the bounded retry wrapper. Output truncation remains an explicit failure; see `docs/long-report-contingency.zh-CN.md` for the long-report plan.

Downstream roles can set `evidence_access` to inherit the upstream citation closure while reading only a bounded subset of cited evidence for verification. They must not discover new evidence, recompute upstream analysis, or broaden their analytical scope.

```yaml
roles:
  risk_manager:
    args:
      evidence_access:
        mode: upstream_transitive
        max_reads: 10
        lineage_depth: 1
```

To inspect the derived plan without running an analysis:

```bash
tradingagents plan --config config/default.yaml
```

The plan lists the topological order, initial ready set, dependency levels, and upstream dependencies. The run log and `outputs/orchestration_plan.json` use the same plan.

### Diagnose-only validation

When developing new analysis capabilities, you can keep deterministic validation running without letting it block downstream roles:

```dotenv
TRADINGAGENTS_VALIDATION_BLOCKING=0
```

- Rules still run and record issues; `status` is downgraded to `warning` and `data_ref_validation.downstream_allowed` stays usable
- PM review `unresolved high-severity` and `impact=analysis` issues no longer block finalization; they are recorded under `validation.suppressed` in `report_review.json` and logged as warnings
- A one-time notice is written to `run.log` when the mode takes effect
- Remove the variable or set it to `1` before any formal evaluation

## CLI Reference

```text
tradingagents run (--ticker <symbol> | --resume <run_id>)
  [--config <YAML path>]
  [--plugin-dir <plugin directory> ...]
  [--lang <language code>]
  [--set KEY=VALUE ...]

tradingagents plan [--config <YAML path>] [--set KEY=VALUE ...] [--format table|json] [--output <path>]

tradingagents status --run-id <run_id> [--format text|json] [--output <path>]

tradingagents selftest --suite flow [--format markdown|json] [--output <path>] [--workdir <path>]

tradingagents feedback [--runs-dir runs] [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--include-unread]

tradingagents evidence {list,show,graph,verify,type-report} ... --task-id <run_id>

tradingagents validation --run-id <run_id> [--role <role_id>] [--format text|json] [--attempt <n>] [--suggest-corrections <path>]

tradingagents adjust --run-id <run_id> [--role <role_id> --ref-id <ref_id> --field <field> --new-value <value> --reason <text>] [--file <path>] [--allow-unverified] [--dry-run]
```

See [`docs/user-guide.zh-CN.md`](docs/user-guide.zh-CN.md), [`docs/manual-review.zh-CN.md`](docs/manual-review.zh-CN.md), and [`docs/validation-guide.zh-CN.md`](docs/validation-guide.zh-CN.md) for validation, adjustment, and resume workflows.

## Release Notes and Documentation

- [Release notes index](docs/release-notes/README.md)
- [v1.0.0 release notes](docs/release-notes/1.0.0.md)
- [Documentation index](docs/README.md) (Chinese)

## Project Structure

```text
config/          Default YAML configuration
templates/       Built-in analyst and report templates
i18n/            Domain-organized translations (zh-CN, en-US)
skills/          Project-level skills for OpenCode agents
tradingagents/   CLI, orchestration, configuration, roles, data, LLM, and reporting
docs/            User, development, validation, and release documentation
examples/        Runnable provider / role / validation-rule / full-team examples
tests/           Internal test suite + test plugins (excluded from distribution)
```

## Development Workflow

This project follows an **Examples-Driven Development** model:

```bash
# 1. Offline flow regression (no network or LLM)
tradingagents selftest --suite flow

# 2. Offline example smoke checks
python examples/01_minimal_provider/smoke.py
python examples/03_validation_rule/smoke.py

# 3. Offline example runs (mock provider/LLM, no API key)
tradingagents run --ticker DEMO --config examples/02_custom_role/config.yaml --plugin-dir examples/02_custom_role
tradingagents run --ticker DEMO --config examples/04_full_team_simple/config.yaml --plugin-dir examples/04_full_team_simple
```

See [`examples/README.md`](examples/README.md) and the [Plugin Development Guide](docs/plugin-development.md#8-runnable-examples) for the example catalog and mock vs real configuration mapping.

## License

This project is released under the [Apache License 2.0](LICENSE). Use, modification, and redistribution are subject to its terms.

## Acknowledgments

- Most of this project's code was developed with assistance from **DeepSeek**. Thank you for the help.
- **NVIDIA** provided the `nemotron-3-ultra-550b-a55b` model used for testing.
- **GitHub Copilot** assisted with code optimization and multilingual support.
- Thanks to [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents) for the design inspiration.
