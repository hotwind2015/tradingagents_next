# Plugin Development Guide

English | [简体中文](plugin-development.zh-CN.md)

This guide documents the supported plugin types and includes copyable interface, template, and recipe examples.

## 1. How Plugins Are Loaded

The project supports three plugin types. The configuration concept `dataprovider` maps to the plugin type `provider` in the current implementation.

| Plugin purpose | `plugin_type` | Required ID attribute | Core interface |
| --- | --- | --- | --- |
| Analyst role or project manager | `role` | `role_id` | `prepare_context()`, `parse_output()` |
| Evidence data provider (`DataProvider`) | `provider` | `provider_id` | `fetch(DataRequest)` |
| Large language model | `llm` | `llm_id` | `get_chat_model()` |

At runtime, pass one or more plugin directories with `--plugin-dir`. Python files are scanned recursively. Plugin classes must be constructible without arguments and declare the appropriate `plugin_type` and ID. A custom plugin overrides an already registered plugin of the same type and ID.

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

Plugin directories are passed explicitly on the command line; do not rely on the unused `plugindir` YAML field. Relative config and template paths are resolved from the current working directory, so run commands from the project root.

## 2. Analysis Workflow

1. The recipe's `team` selects the analyst roles and the final project manager.
2. Analyst roles declare the evidence they need with `consumes`. The data router selects providers in the order specified by `data.provider_chain` and stores the returned evidence in the current run directory.
3. The system builds a DAG from each role's `consumes` and `produces` declarations. Each role renders a YAML prompt spec (with Jinja2 expressions inside the prompts) and runs a bounded LangChain tool loop over local evidence.
4. Analysis results are parsed into `RoleOutput` objects and saved under `runs/<run_id>/outputs/`.
5. The Reporter produces a draft report, the project manager reviews it with `templates/review/pm_review_spec.yaml`, applies section patches, and writes the final Markdown/HTML report.

Keep evidence type names consistent: `data.required`, `RawEvidence.evidence_type`, and analyst `consumes` values should use the same names. Provider IDs in `provider_chain` must match each provider's `provider_id`. A role's `produces` values should match the `consumes` values of downstream roles, usually the project manager.

## 3. Data Provider Example

A data provider implements the `DataProvider` interface. Declare the evidence types it supports and return a list of `RawEvidence` objects from `fetch()`. When a source is unavailable, returns no records, or has an empty result, return an empty list `[]` instead of a placeholder `RawEvidence` with an empty or `error` / `withheld` payload; `DataRouter` skips such results and writes neither raw evidence files nor `evidence_manifest.json` items. The run is aborted only when every provider for a required evidence type raises an error.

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
                summary="Mock data: revenue grew 15% year over year and net income grew 8%.",
                raw_payload={"revenue_growth": 0.15},
            )
        ]
```

`DataRequest` includes `evidence_type`, `ticker`, `as_of`, and `params`. A production provider can read credentials or other settings in its no-argument constructor and use `fetch()` to call an external data source.

## 4. LLM Provider Example

An LLM plugin must implement `get_chat_model()` and return a LangChain `BaseChatModel`. The framework selects the `quick` or `deep` client from the role's `model_tier` and injects the same model into analysis, PM, and reporting. `BaseLLMClient` provides a compatibility `invoke()` implementation, so plugins do not need to write one.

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
                        "narrative": "This is a mock analysis; no real model is called.",
                        "cited_evidence": [],
                    },
                    ensure_ascii=False,
                )
            ]
        )
```

Plugin constructors receive `provider`, `model`, `base_url`, `api_key`, `temperature`, `max_tokens`, `timeout`, `rpm`, optional `tpm`, and any extra keys from `models.provider_args`. Legacy plugins that only implement `invoke()` now receive an explicit migration error instead of failing mysteriously at runtime.

Built-in providers include the OpenAI-compatible family (`openai`, `deepseek`, `qwen`, `glm`, `minimax`, `openrouter`, `ollama`, and others), `anthropic`, `google`, and `mock` for local validation. API keys come from `.env` or environment variables; endpoints and runtime parameters come from `models.quick`, `models.deep`, and `models.provider_args`. Anthropic and Google require optional dependencies:

```bash
pip install tradingagents[anthropic]
pip install tradingagents[google]
```

## 5. Analyst Role and Project Manager Examples

An analyst role uses `LangChainAnalystMixin` to render a YAML prompt spec and run a bounded tool loop. `parse_output()` converts the final model response into a `RoleOutput`.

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

A project manager orchestrates analysts, receives the Reporter draft, reviews it, and writes the final report. The built-in `ProjectManager` already implements the `analysts -> reporters -> pm_review -> finalize` workflow, so a custom project manager should normally reuse it and customize the review through `templates/review/pm_review_spec.yaml` instead of replacing the workflow:

```python
from tradingagents.roles.project_manager import ProjectManager


class CustomProjectManager(ProjectManager):
    plugin_type = "role"
    role_id = "custom_pm"
    # Reuse the built-in workflow; the review prompts and rules come from YAML.
    template = "review/pm_review_custom.yaml"
```

The executor looks up the project manager plugin using `team.project_manager`. For a custom project manager, use the same ID for its key under `roles`, `team.project_manager`, and the plugin class's `role_id`.

When defining a custom project manager, use the same ID for the `roles` key, `team.project_manager`, and the plugin class `role_id`. `examples/02_custom_role` and `examples/04_full_team_simple` follow this convention.

## 6. Jinja2 Templates

The context returned by an analyst's `prepare_context()` is rendered into its YAML prompt spec. The runner also injects `ticker` and `output_language`. Every variable referenced in the spec must be present in its context.

File: `my_plugins/templates/analysts/mock_fundamentals_spec.yaml`

```yaml
max_tool_rounds: 2
max_output_repairs: 1
prompts:
  system: |-
    You are the Fundamentals Analyst. Analyze {{ ticker }} using the local
    evidence tools and write in {{ output_language }}.
    Allowed evidence types: {{ allowed_evidence_types | join(", ") }}.
    Use only evidence from this run; never invent values or evidence IDs.
  user: |-
    Produce a fundamental assessment for {{ ticker }}. Cite evidence IDs as [ev-XXXX].
    Return one JSON object with fundamental_score, narrative, and cited_evidence.
  forced_final: |-
    Do not request more tools. Return the final JSON object now.
  output_repair: |-
    Return one valid JSON object with fundamental_score, narrative, and cited_evidence.
```

Template paths in role configuration are relative to the `templates/` directory, for example `analysts/mock_fundamentals_spec.yaml`. Plugin `templates/` directories are searched before the built-in `templates/` directory; use unique template names to avoid collisions. Plugin `templates/` directories are searched for analyst, project manager, and report review prompts. The final report is generated from the reporter preset's `report_spec.yaml` and reviewed by the Project Manager using `templates/review/pm_review_spec.yaml`.

Project manager review template: `my_plugins/templates/review/pm_review_custom.yaml`

```yaml
max_tool_rounds: 1
max_output_repairs: 1
forbidden_terms:
  en: ["BUY", "SELL", "HOLD", "stop loss", "target price", "position size"]
disclosure_groups:
  - ["Analytical Bias"]
  - ["Confidence"]
  - ["Data Coverage"]
prompts:
  system: |-
    Review the draft report for {{ ticker }} in {{ output_language }}.
    Check objectivity, evidence citations, balanced coverage, data limitations,
    analyst coverage, and the absence of trading instructions.
  user: |-
    Analyst outputs: {{ analyst_outputs | tojson }}
    Validation errors: {{ validation_errors | tojson }}
    Draft report:
    {{ draft_report }}
  forced_final: |-
    Do not request more tools. Return the review JSON now.
  output_repair: |-
    Return one valid review JSON object with verdict, issues, analytical_bias,
    confidence, section_patches, cited_evidence, data_gaps, and review_summary.
```

## 7. Mock Recipe Example

The minimal recipe below connects a Mock data provider, analyst role, and LLM. Save it as `my_config/mock_test.yaml` and place the plugin classes shown above under `my_plugins/`.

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

Run it with:

```bash
tradingagents run --ticker AAPL --config ./my_config/mock_test.yaml --plugin-dir ./my_plugins
```

This example uses a Mock provider and Mock LLM, so it does not require a real model API key. If the provider also returns Mock data, no market-data service is needed. In a real role, parse the actual model response and cite only `evidence_id` values present in the evidence manifest.

## 8. Runnable examples

The `examples/` directory provides progressively deeper examples. Examples do not have to use the product's LangChain/LangGraph role implementations; start with `RoleBase` + `.j2` + a plain LLM message.

| Example | What it demonstrates | How to run |
| --- | --- | --- |
| `examples/01_minimal_provider` | Minimal `DataProvider` and canonical news payload | `python examples/01_minimal_provider/smoke.py` |
| `examples/02_custom_role` | Custom role + `.j2` + plain LLM message + simple PM | `tradingagents run --ticker DEMO --config examples/02_custom_role/config.yaml --plugin-dir examples/02_custom_role` |
| `examples/03_validation_rule` | Deterministic validation rule | `python examples/03_validation_rule/smoke.py` |
| `examples/04_full_team_simple` | Three analysts + simple PM, offline with mock provider/LLM | `tradingagents run --ticker DEMO --config examples/04_full_team_simple/config.yaml --plugin-dir examples/04_full_team_simple` |

`02` and `04` use a mock provider and mock LLM, so they do not require an API key. Examples follow the current main branch; before a v1.0 release, re-run `plan` and the example smoke commands on the release commit.

## 9. Testing & Mock Plugin Isolation Rules

**Critical**: Test and mock code must never leak into production packages (`tradingagents/`).

| ❌ Forbidden | ✅ Required |
|--------------|-------------|
| Defining `Mock*`, `Test*`, `Fake*` classes in `tradingagents/` | Place test plugins in `tests/plugins/` or `examples/XX_xxx/plugins/` |
| Importing mock implementations from production modules | Load test plugins via `--plugin-dir tests/plugins` or `--plugin-dir examples/.../plugins` |
| Shipping mock code in PyPI package | Keep `tests/` and `examples/` out of distribution |

### Directory Structure for Test Plugins

```
tests/
└── plugins/
    ├── providers/
    │   └── mock_provider.py
    ├── llm/
    │   └── mock_llm.py
    └── roles/
        └── mock_roles.py
```

### Usage in Tests

```python
from tradingagents.run.plugin_manager import PluginManager
from pathlib import Path

pm = PluginManager()
pm.discover_all([Path(__file__).parent / "plugins"])
MockLLM = pm.get("llm", "mock")
llm = MockLLM()
```

### Examples as Living Tests

Each example in `examples/XX_xxx/` contains a complete, runnable plugin set under `plugins/`. These serve dual purpose:
- **Documentation**: Users copy them as starting points
- **Regression tests**: CI runs `tradingagents dev test --plugin-dir examples/XX_xxx/plugins --mock`

This ensures examples stay working and demonstrate real plugin patterns.

## 10. Examples-Driven Development Workflow

### Standard R&D Flow

Every change follows a **two-stage verification** pipeline:

```mermaid
graph LR
    A[Code/Config Change] --> B[Mock Test<br/>examples/XX_xxx]
    B --> C{Logic OK?}
    C -- No --> A
    C -- Yes --> D[Real Network Test<br/>config/default.yaml]
    D --> E{Result Expected?}
    E -- No --> A
    E -- Yes --> F[Commit/Release]
```

### Mock vs Real Configuration Mapping

| Aspect | Mock Stage (`examples/XX_xxx/`) | Real Stage (`config/default.yaml`) |
|--------|----------------------------------|------------------------------------|
| **Recipe** | `examples/XX_xxx/recipe.yaml` | `config/default.yaml` |
| **Data Provider** | `mock` | `yfinance` (or production provider) |
| **LLM** | `mock` llm | `openai` / compatible API |
| **Plugin Loading** | `--plugin-dir examples/XX_xxx/plugins` | Official entry_points (zero config) |
| **Run Command** | `tradingagents dev test --mock` | `tradingagents run` |

### Examples Catalog (Standardized)

| Example | Mock Test Focus | Real Test Verification |
|---------|-----------------|------------------------|
| `01_minimal` | Core orchestration, evidence flow, report gen | Basic team with built-ins |
| `02_custom_role` | Role plugin, `configure()`, new `prepare_context` | Custom analyst in real team |
| `03_custom_provider` | Provider plugin, `provider_args`, `get_raw()` | Real data source integration |
| `04_custom_llm` | LLM plugin, `provider_args` passthrough | Production LLM (OpenAI/Azure/etc.) |
| `05_args_extension` | Full `args`/`provider_args`/`model provider_args` chain | Production configs with custom params |
| `06_rich_context` | `get_raw()`, `get_prior_fields()`, shared state, LangGraph prep | Real analysis with full context |
| `07_langgraph_analyst` | Analyst internal StateGraph | Complex multi-step reasoning |
| `08_plugin_packaging` | entry_points, local override, versioning | PyPI publish, team sharing |
| `09_full_team` | Full ensemble: all roles, multi-provider, multi-model | Production-grade run |

### Three-Stage Validation Command

Each example **must** pass all three stages:

```bash
# 1. Spec validation (plugin contracts)
tradingagents dev validate --plugin-dir examples/XX_xxx/plugins

# 2. Mock test (logic verification, no network)
tradingagents dev test --plugin-dir examples/XX_xxx/plugins --ticker AAPL --mock

# 3. Real run (end-to-end with real data/LLM)
tradingagents run --ticker AAPL --config examples/XX_xxx/recipe.yaml --plugin-dir examples/XX_xxx/plugins
```

### CI Integration

```yaml
# .github/workflows/ci.yml (concept)
- name: Validate All Examples
  run: |
    for ex in examples/*/; do
      tradingagents dev validate --plugin-dir "$ex/plugins"
      tradingagents dev test --plugin-dir "$ex/plugins" --ticker AAPL --mock
    done
```

### Mock Maintenance Principle

> **Mock evolves with logic** — When you change orchestration, context, or plugin contracts, update the corresponding mock plugins in `examples/XX_xxx/plugins/` **in the same PR**. This keeps mock tests as accurate regression guards.

### Directory Structure Standard

```
examples/
├── 01_minimal/
│   ├── recipe.yaml
│   ├── plugins/          # Optional: only if custom plugins needed
│   └── README.md
├── 02_custom_role/
│   ├── plugins/
│   │   └── roles/
│   │       └── my_analyst.py
│   ├── recipe.yaml
│   └── README.md
...
├── shared/
│   ├── mock_data/        # Shared mock payloads for --mock mode
│   └── scripts/
│       └── run_all_examples.sh
```

---

This convention ensures **mock tests are first-class citizens**, not afterthoughts, and prevents the "mock drift" problem where mocks become stale and give false confidence.

## 11. Evidence Schema & Template Value Paths

When a run executes, fetched evidence is saved under `runs/<run_id>/raw/ev-XXXX.json`. The file contains the serialized `EvidenceItem` fields and the provider's `raw_payload`.

### 11.1 Evidence JSON Structure

The top level contains evidence identity/provenance fields (such as `evidence_id`, `evidence_type`, `provider`, and `method`), available parameters and metadata, and `raw_payload`. The payload shape is provider- and method-specific.

The current `EvidenceStore` does **not** generate `_template_meta`, `jinja_paths`, or `_evidence_meta`. Do not rely on or document those as part of the current file format.

### 11.2 Discovering the Actual Schema

- Use the Evidence tools `list_evidence_types` and `get_evidence_schema` to inspect evidence available in the current run, including provider/method-specific fields and shared documentation status.
- Run `tradingagents evidence type-report --task-id <run_id>` to review shared evidence-type configuration coverage. It can report candidate configuration but does not write or overwrite the official configuration.
- Keep provider schemas separate. Shared `fields` describe cross-provider semantics when available; they are not a required-field list and do not imply every provider returns every field.
- If JSON contains embedded CSV, identify its CSV columns explicitly. CSV columns are not JSON top-level fields, and should only be reported as available when actually parsed or inspected.

### 11.3 Using Payloads in Jinja2 Templates

Inspect the actual provider schema or raw file before referencing fields. Use bracket notation for dictionary keys that may conflict with methods such as `values`, `keys`, or `items`:

```jinja2
{% for ev in evidence %}
- [{{ ev.evidence_id }}] {{ ev.summary }}
{% if ev.raw_payload["values"] is mapping %}
  **Key Values (last 5 days):**
  {% for k, v in (ev.raw_payload["values"].items() | list)[-5:] %}
  - {{ k }}: {{ v }}
  {% endfor %}
{% endif %}
{% endfor %}
```

### 11.4 Provider Best Practice

When implementing a new `DataProvider`, ensure `RawEvidence.raw_payload` is a **JSON-serializable dict**. Report-critical evidence types must use the canonical schemas below rather than passing provider-specific variations (`Close` / `close` / `c`, CSV / list, `"N/A"` strings) through to the model.

`DataRouter` calls `tradingagents/providers/canonical.py` before persisting evidence. Recognized source shapes are normalized; unrecognized payloads fall back to the original payload with `run.canonical_payload_failed`, and schema violations are logged as `run.canonical_schema_warning`.

### 11.5 Canonical Payload Contract

Canonical fields use lowercase `snake_case`. Numeric fields must be JSON numbers or `null`, never formatted strings such as `"N/A"` or `"1.2B"`. Time series are sorted ascending by date.

> The field mappings in `canonical.py` only support the known source shapes of existing preset providers. They are not an extensible field-alias registry. New providers should emit canonical payloads directly instead of adding more provider variants to the mapping table.

#### `market_raw_kline`

One canonical `data` list; no `csv` or `sample` previews.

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

Store the full requested window. Do not persist `head(N)` previews.

#### `market_indicators`

```json
{
  "schema_version": "1",
  "indicator": "rsi",
  "config": {"func": "rsi", "window": 14, "col": "close"},
  "as_of_date": "2026-12-08",
  "look_back_days": 365,
  "values": {"2026-12-08": 51.195, "2026-12-07": null}
}
```

#### `market_verified_snapshot`

Flat numeric fields; the `snapshot` text block is not a canonical field.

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
  "indicators": {"rsi": 51.195},
  "recent_closes": {"2026-12-08": 3.8}
}
```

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

`data` is sorted ascending. Text-only providers such as FRED must also provide structured `data`; `report` is supplementary.

#### Common `source_path` examples

```text
market_raw_kline         -> data.242.close
market_indicators        -> values.2026-12-08
market_verified_snapshot -> price
news_raw                 -> articles.0.summary
macro_raw                -> data.0.value
```

#### Provider-specific types

`financials_raw`, `fundamentals_raw`, `insider_raw`, and `sentiment_social_*` are not semantically normalized across providers yet. They must still be JSON-serializable dicts, document their fields and units in the provider schema, and keep the `financials_raw` envelope (`statement_type`, `freq`, `csv`). Statement line-item names may remain provider-native. Do not present provider-specific fields as canonical fields.

Every provider change must include canonical payload tests and a `DataRouter` persistence test.
