# TradingAgents 开发规范 (AGENTS.md)

> 供所有 AI Agent 和人类开发者遵循的开发规范，确保代码风格、架构模式、i18n 使用的一致性。

---

## 1. CLI 命令结构规范

### 目录结构
```
tradingagents/cli/
├── main.py                 # 入口：仅负责参数解析、i18n 初始化、分发
├── commands/
│   ├── __init__.py
│   ├── run.py              # run 子命令实现
│   └── evidence.py         # evidence 子命令组实现
└── commands/evidence/      # 如有子命令再细分
```

### 核心原则
| 规则 | 说明 |
|------|------|
| **命令即文件** | 每个顶级子命令 = `commands/` 下一个 `.py` 文件 |
| **入口极简** | `main.py` 只做：i18n 初始化 → 解析参数 → 分发到对应 `run_xxx_command()` |
| **命令注册函数** | 每命令文件导出 `add_xxx_subparser(subparsers, i18n)` 和 `run_xxx_command(args, i18n)` |
| **i18n 显式传递** | 所有命令函数签名必须包含 `i18n: I18n` 参数，**禁止**在命令内部调用 `get_i18n()` |

### 示例：`run.py`
```python
def add_run_subparser(subparsers, i18n):
    parser = subparsers.add_parser("run", help=i18n.t("cli.subcommands.run.help"))
    parser.add_argument("--ticker", required=True, help=i18n.t("cli.subcommands.run.ticker_help"))
    ...

def run_run_command(args, i18n):
    ...
```

### `main.py` 分发模板
```python
def main():
    argv = sys.argv[1:]
    set_i18n(_requested_language(argv))
    i18n = get_i18n()
    parser = _build_parser(i18n)
    args = parser.parse_args(argv)

    if args.command == "run":
        sys.exit(run_run_command(args, i18n))
    elif args.command == "evidence":
        sys.exit(run_evidence_command(args, i18n))
```

---

## 2. i18n 多语言规范

### 翻译文件结构
```
i18n/
├── zh-CN.yaml
└── en-US.yaml
```

### Key 命名规范
| 场景 | Key 格式 | 示例 |
|------|----------|------|
| CLI 全局 | `cli.xxx` | `cli.description` |
| 顶层命令 | `cli.subcommands.<command>.*` | `cli.subcommands.run.help` |
| 子命令与参数 | `cli.subcommands.<group>.*` | `cli.subcommands.evidence.list_help` |
| 表格列标题 | `cli.subcommands.<group>.col_*` | `cli.subcommands.evidence.col_id` |
| 运行时消息 | `run.xxx` / `cli.subcommands.evidence.*` | `run.started` |

### 使用规则
| 场景 | 正确做法 | ❌ 禁止 |
|------|----------|---------|
| 命令注册时 | `help=i18n.t("cli.subcommands.evidence.help")` | 硬编码中文/英文 |
| 运行时打印 | `print(i18n.t("cli.subcommands.evidence.verify_ok", task_id=...))` | 直接 `print("OK...")` |
| 表格表头 | `i18n.t("cli.subcommands.evidence.col_id")` | 硬编码 "ID" |

### 语言切换
- 全局 `--lang` 参数放在**主 parser**，不在子命令下
- `_requested_language(argv)` 在创建 parser 前解析，传给 `set_i18n()`

### 2.4 命名空间前缀变量模式（推荐）

当同一命名空间下有**大量 key**（如 `cli.subcommands.evidence.*` 下 20+ 个 key）时，**强制使用前缀变量 + lambda** 避免重复拼接：

#### ✅ 推荐写法
```python
def add_evidence_subparser(subparsers: argparse._SubParsersAction, i18n: I18n) -> None:
    # 1. 定义命名空间前缀
    node = "cli.subcommands.evidence"
    n = lambda k: f"{node}.{k}"   # 单行 lambda，简洁

    parser = subparsers.add_parser(
        "evidence",
        help=i18n.t(n("help")),           # -> cli.subcommands.evidence.help
        description=i18n.t(n("help")),
    )
    sub = parser.add_subparsers(dest="evidence_action", required=True)

    # 子命令参数
    p_list.add_argument("--task-id", required=True, help=i18n.t(n("task_id_help")))
    # ...
```

#### ❌ 禁止写法
```python
# 重复拼接，易错、难改、难读
help=i18n.t("cli.subcommands.evidence.list_help")
help=i18n.t("cli.subcommands.evidence.task_id_help")
# ...
```

#### 适用场景
| 场景 | 是否强制 |
|------|----------|
| 同一命名空间下 **≥ 5 个 key** | ✅ 强制 |
| 临时/一次性 key | 可直接写全路径 |
| 跨命名空间引用 | 写全路径，不建议跨空间复用 lambda |

#### 原则小结
| 原则 | 说明 |
|------|------|
| **前缀变量名** | 推荐 `node` / `ns` / `prefix`，语义清晰 |
| **lambda 命名** | 推荐单字母 `n` / `k` / `key`，简洁 |
| **定义位置** | 函数开头，紧跟 docstring 之后 |
| **命名空间分隔** | 用 `.` 分隔，与 YAML key 一致 |

---

## 3. Provider 插件开发规范

### 目录约定
```
plugins/
└── sources/
    └── yfinance/
        ├── __init__.py          # 可选：统一导出
        ├── kline.py             # provider_id="yfinance_kline", provides={"market_raw_kline"}
        ├── news.py              # provider_id="yfinance_news", provides={"news_raw"}
        └── fundamentals.py      # provider_id="yfinance_fund", provides={"fundamentals_enriched"}
```

### 核心约定
| 规则 | 说明 |
|------|------|
| **文件 = Provider** | 一个 `.py` = 一个 Provider，必须声明 `provider_id` |
| **provides 精准声明** | `provides = {"market_raw_kline"}` 只声明本文件产出的类型 |
| **能力声明** | 在类上定义 `capabilities: dict[str, ProviderCapability]` |
| **插件目录优先级** | 本地 `--plugin-dir` > `pip install` 包 > 官方内置 |

---

## 4. Evidence / 基因链 规范

### 数据模型字段
| 字段 | 类型 | 说明 |
|------|------|------|
| `metadata.processing_level` | `ProcessingLevel` | `raw`/`enriched`/`derived` |
| `metadata.quality_scores` | `dict[str, float]` | 质量评分 |
| `metadata.processing_chain` | `list[str]` | 处理步骤链路 |
| `lineage` | `list[str]` | 祖先证据 ID 列表（基因链） |

### API 使用
```python
# 正向溯源
ctx.evidence.get_lineage(ev_id)      # -> ["ev-0001", "ev-0002"]
# 反向追踪
ctx.evidence.get_descendants(ev_id)  # -> ["ev-0003", "ev-0004"]
# 按层级筛选
ctx.evidence.get_by_level("market_data", "raw")
```

---

## 5. Git 提交规范

### Commit Message 格式
```
<type>: <subject>

<body>

<footer>
```

| type | 说明 |
|------|------|
| `feat` | 新功能 |
| `fix` | Bug 修复 |
| `refactor` | 重构（无功能变更） |
| `docs` | 文档更新 |
| `test` | 测试相关 |
| `chore` | 构建/工具/依赖更新 |

### 示例
```
feat(cli): add evidence list/show/graph/verify commands

- New evidence CLI group with list/show/graph/verify subcommands
- Full i18n support for zh-CN/en-US
- DOT/JSON graph output for evidence DAG

Closes #123
```

---

## 6. 测试规范

| 层级 | 工具 | 运行命令 |
|------|------|----------|
| 单元/回归 | pytest | `.venv/Scripts/python.exe -m pytest -q tests/<相关测试文件>.py` |
| 独立 smoke 脚本 | Python 直接执行 | `.venv/Scripts/python.exe tests/<具体 smoke 文件>.py` |
| 语法检查 | py_compile | `.venv/Scripts/python.exe -m py_compile <修改的 Python 文件>` |
| CLI 集成 | 直接调用 CLI | `.venv/Scripts/python.exe -m tradingagents.cli.main --lang zh-CN evidence ...` |

优先运行覆盖改动的最小测试集；只有定向测试暴露问题或改动范围较大时再扩大验证范围。独立 smoke 脚本应指定具体文件，不要把通配符路径直接传给 Python。`tests/` 在本项目中被 Git 忽略，里面的测试可用于本地验证，但 Agent 不得为提交测试而修改忽略策略或强制添加测试文件；确需调整测试资产管理方式时应先与用户确认。

---

## 7. 提交前检查清单

- [ ] 代码通过 `py_compile` 语法检查
- [ ] 运行与改动直接相关的定向测试；确无可运行测试时说明原因
- [ ] CLI 或用户可见消息变更时，验证 `--lang en-US` 和 `--lang zh-CN`
- [ ] CLI 帮助、错误和状态消息通过 `i18n.t()`；角色提示词及报告内容放在相应 prompt/config 中，不要求逐句做 CLI i18n
- [ ] 新增 i18n key 已同步添加到 `zh-CN.yaml` 和 `en-US.yaml`
- [ ] 新文件有模块级 docstring（中文）
- [ ] 新命令遵循 `commands/` 目录结构和注册模式
- [ ] 不擅自修改 `.gitignore` 中对 `tests/` 的忽略，也不强制添加该目录文件

---

## 8. Jinja2 模板规范

### 反斜杠转义规则

在 Jinja2 模板（`.j2` 文件）的**纯文本区域**（非 `{{ ... }}`/`{% ... %}` 表达式内）出现字面量反斜杠时，**必须写双反斜杠 `\\`**：

| 场景 | ❌ 错误写法 | ✅ 正确写法 | 说明 |
|------|-------------|-------------|------|
| 模板文本中的换行符提示 | `with \n for newlines` | `with \\n for newlines` | 单 `\` 会被词法分析器当成转义字符报错 |
| JSON 示例字符串中的换行 | `"line1\nline2"` | `"line1\\nline2"` | 模板源码里写 `\\n`，渲染后输出给 LLM 的是字面量 `\n` |
| Windows 路径等其他反斜杠 | `C:\Users` | `C:\\Users` | 同理 |

**报错示例**：
```
TemplateSyntaxError: unexpected char '\\' at 2232
```
这是 Jinja2 词法分析器（`env.parse(source)`）在解析模板源码时，遇到未转义的单反斜杠导致的。

### 模板搜索优先级

- **插件模板目录优先**（`--plugin-dir` 下的 `templates/`）
- **主框架模板目录兜底** (`templates/`)
- 该优先级由 Orchestrator 按顺序构造 `PromptRenderer` 搜索路径；渲染器使用列表中先匹配到的模板。
- 当前统一实现位于 `tradingagents/prompt/renderer.py`；Report、PM 和 Analyst 的文件模板都应复用它，不要引用不存在的 `report/renderer.py`。

### Jinja2 语法禁忌（极易踩坑）

| ❌ 禁止写法 | 原因 | ✅ 正确替代 | 示例位置 |
|------------|------|------------|----------|
| `{{ [expr for x in list] }}` | **Python 列表推导式**不被 Jinja2 表达式支持 | `{% for x in list %}{{ expr }}{% if not loop.last %}, {% endif %}{% endfor %}` 或自定义 filter | `report.j2:6` |
| `{{ dict_comp }}` | Python dict/set 推导式同理不支持 | 改用 for 循环或 filter | - |
| `{% if x in dict %}` | Jinja2 `in` 只能测序列/映射键，不能测值 | 用 `dict.get(x)` 或自定义 test | - |

> **原则**：模板表达式 `{{ ... }}` 只能用 Jinja2 原生语法（变量、filter、test、简单运算），**任何 Python 专有语法（推导式、lambda、walrus `:=`、match-case 等）全部禁止**。

### 自定义 Filter 注册规范

在 `tradingagents/prompt/renderer.py` 中注册自定义 filter 时：

| 规则 | 说明 | 示例 |
|------|------|------|
| **有意覆盖内置 filter** | 只有确实需要项目特定行为时才覆盖，避免无意改变 Jinja2 语义 | `env.filters["tojson"] = tojson_filter` |
| **透传明确支持的参数** | 模板若需 `indent` 等选项，filter 应接收并传递这些参数 | `def tojson_filter(obj, **kwargs): return json.dumps(obj, **kwargs)` |
| **让错误显式可见** | 序列化或渲染失败应明确报错，不要用宽泛异常捕获返回看似成功的字符串 | 不要 `except Exception: return str(obj)` |
| **补充缺失内置 filter** | Jinja2 无 `zip`、`groupby` 等，需自行注册 | `env.filters['zip'] = lambda *it: list(zip(*it))` |

当前 `tojson` filter 支持 `ensure_ascii`；如新增模板选项，需同步扩展实现并添加覆盖测试。

### i18n Key 管理规范

| 规则 | ❌ 错误示例 | ✅ 正确示例 |
|------|-------------|-------------|
| **同一层级 key 不可重复** | `report.analyst_views` 出现两次（字符串 + dict），后者覆盖前者导致类型错 | 扁平化所有 key，嵌套结构改用 `report.analyst_views.mkt` 等子 key |
| **所有叶子值必须为字符串** | `analyst_views: {mkt: "市场"}` 导致 `i18n.t("report.analyst_views")` 取到 dict 报错 | 叶子节点全为字符串，嵌套只用于分组，不直接取值 |
| **模板用到的 key 必须双语言同步** | zh-CN 有 `action_plan`，en-US 没有 | 新增 key 时同步更新 `zh-CN.yaml` 和 `en-US.yaml` |

---

## 9. Evidence Schema 与模板取值路径规范

### 9.1 证据文件结构

每条证据保存在 `runs/<run_id>/raw/ev-XXXX.json`。当前文件由 `EvidenceStore` 写入，顶层包含标准 `EvidenceItem` 元数据和 `raw_payload`：

| 字段 | 说明 |
|------|------|
| `evidence_id`、`evidence_type`、`provider`、`method` | 证据身份和来源 |
| `params`、`metadata`、`summary`、`lineage` 等 | 证据元数据；具体字段以 EvidenceItem schema 为准 |
| `raw_payload` | Provider 返回的原始业务载荷，结构随 provider 和 method 而异 |

当前 `EvidenceStore` **不会**生成 `_template_meta`、`jinja_paths` 或 `_evidence_meta`。不要要求模板作者依赖这些字段，也不要把它们描述成当前 raw 文件格式。

### 9.2 Schema 与字段发现

- 使用 Evidence 的 `list_evidence_types` / `get_evidence_schema` 工具查看当前 run 中实际存在的 provider、method、字段结构及共享语义配置状态。
- `tradingagents evidence type-report --task-id <run_id>` 用于审阅共享类型配置对当前 run 的覆盖情况；它会报告候选草稿，但不自动写入或覆盖正式配置。
- 实际 provider schema 必须按 provider/method 分开展示。共享 `fields` 是通用语义提示，不代表所有 provider 都实际提供这些字段，也不是 raw payload 的校验清单。
- JSON 中嵌入 CSV 时，CSV 列不属于 JSON 顶层键；需要明确识别并报告 CSV 格式和列名。只有实际解析/读取到的字段才能作为可用字段呈现。

### 9.3 模板取值规范

按实际 provider schema 或 raw 文件确认字段后，在 Jinja 模板中使用括号语法访问可能与 dict 方法冲突的键：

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

> **强制**：键名可能冲突 dict 方法（`values`、`keys`、`items` 等），**必须用 `ev.raw_payload["key"]` 而非 `ev.raw_payload.key`**。

### 9.4 Provider 合规要求

- `RawEvidence.raw_payload` 必须是可 JSON 序列化的 dict。
- Provider payload 保持来源结构；索引/schema 工具反映实际字段，不得假设 EvidenceStore 会添加模板元数据或改写 payload。
- 新增 provider 专属字段说明时，应通过 provider schema 或对应的共享 evidence-type 配置明确表达；共享配置只放跨角色成立的数据语义。

## 10. Evidence 提取工具规范

- 证据工具只读取当前 run 的 `evidence_manifest.json` 和 `raw/` 文件；工具调用期间禁止重新调用 DataProvider 或联网补数。
- 显式调用 `get_evidence(evidence_id)` 时，将所指 raw 文件中的完整 `raw_payload` 原样返回，不做结构归一化或默认截断；较大的 payload 会消耗更多上下文/token。只有模型明确需要字段级提取时才调用 `get_evidence_fields`。
- `evidence_type` 是数据语义类型，`provider`/`method` 是来源信息。同一 evidence type 可有多个 provider，但 schema 必须按 provider 分组展示，不能把某个 provider 独有字段描述成所有来源共有。
- 共享类型定义放在 `config/evidence_types/`，与运行配置共用根目录、按用途分子目录，按数据领域组织文件（例如 `market.yaml`、`fundamentals.yaml`），由 Analyst、PM 和 Reporter 共用。角色特定的分析视角、`analysis_hint`、`output_schema` 和提示词仍属于角色配置，不得写入共享数据语义。
- 每个共享类型文件使用 `evidence_types` 根节点；类型键为工具向模型公开的 canonical type，`description` 和 `fields` 提供跨角色成立的数据语义，`aliases` 声明来源 evidence type 到 canonical type 的映射。来源类型有歧义时可以按 `provider_id`/`method` 限定：

```yaml
evidence_types:
  market_raw_indicators:
    description: Technical indicator values calculated from market price data.
    aliases:
      - evidence_type: market_indicators
    fields:
      rsi: Relative strength index when supplied.
  fundamentals_raw_income:
    description: Income statement data.
    aliases:
      - evidence_type: financials_raw
        provider_id: yfinance_fundamentals
        method: yf_income_statement
```

- 若同一 source type 有多个 alias selector，工具按 evidence type、provider 和 method 精确匹配；匹配时优先采用限定条件最多的 selector，无法区分的冲突映射会显式报错。provider-specific payload schema 始终独立保留，不因 canonical type 归并而混合。
- 共享类型配置描述优先于 raw/provider 描述；工具结果仍保留原始 provider 描述。两者都不存在时描述留空，不编造默认业务语义。
- `list_evidence_types` 和 `get_evidence_schema` 必须显式标注共享语义配置状态；缺少配置时继续暴露实际 provider/method schema，并提醒模型不要推断未配置的字段含义。
- 使用 `tradingagents evidence type-report --task-id <run_id>` 检查当前 run 的类型配置覆盖情况。报告可列出未映射的 source type、provider/method 选择器缺项、映射冲突和观察到的实际字段，并给出候选草稿；它不得自动写入或覆盖 `config/evidence_types/`。报告中的 provider 字段不能直接视为跨来源共享语义。
- 工具返回当前证据实际可确认的 `params`、`metadata`、日期范围、频率、单位和记录数；无法确认的值应标记为未知，不得从 provider 名称或配置提示推断。
- JSON 中嵌入 CSV 的 payload 必须显式报告 CSV 列，并通过字段工具按列提取；不得把 CSV 列误报为 JSON 顶层字段。大数据返回应有行数上限并报告是否截断。
- Analyst 构造证据工具时应传入该角色的 `consumes` 作为 `allowed_evidence_types`，并默认关闭 `include_analysis_outputs`；证据类型范围必须由工具运行时对列表、搜索、schema 和 raw 提取一并执行，不能只依赖提示词约束。Reporter 等确需跨角色读取的场景保留显式宽范围配置。
- DataRouter 只接受 provider 声明 `provides` 的请求类型，并校验返回的 `RawEvidence.evidence_type` 与请求一致；写入 manifest 时保留 provider 返回的 `params`。

## 11. PM / Team 调度边界

- Orchestrator 负责配置、插件、证据采集与上下文准备，随后调用 PM；不得在 Orchestrator 中编排 Analyst 或 Reporter。
- PM 使用同步 LangGraph `StateGraph` 串联 Analyst、PM 决策和 Reporter 节点；分析师先按 `consumes` / `produces` 稳定拓扑排序，同一批可执行角色遵循 Team 配置顺序。缺少角色配置或存在依赖环时必须显式失败。图内不启用 checkpointer，resume 继续依赖 RoleRunner 的逐角色输出缓存。
- Reporter 是 PM workflow 的子步骤，不得注册为 Orchestrator 的顶层节点。
- `team.report_generator` 是首选配置入口，值为 `roles` 中定义的 Reporter role ID。PM 通过 `run_team()` 安排 Reporter，平台 `RoleRunner` 负责实例化、缓存、上下文注入和产物保存。
- 若 Team 未配置 Reporter，可兼容 PM `args.reporters` / `args.reporter` 中的单个内联配置；多份内联配置必须转换为独立的 Team role 配置，避免共用角色缓存和产物路径。
- PM 决策先持久化，再进入 Reporter 步骤。resume 命中 PM 缓存时仍应运行或复用 Analyst 和 Reporter 输出，使报告失败后可以只恢复未完成步骤。
- 标准 Reporter 在写盘前校验证据引用 ID 和非空产物；仅当 `reporter.required_sections` 配置为非空列表时才校验固定 Markdown 章节标题。只允许一次基于校验问题的修订，仍不合格时必须显式终止；修订次数和校验结果写入报告元数据，不进行无界自我反思或默认增加独立审核模型调用。
- Reporter preset 的 `report_spec.yaml` 是该 preset 的配置入口，集中定义 Jinja2 system/user/forced-final/revision 提示词、有界工具轮次/修订次数及可选的 `required_sections`；未配置固定章节时由模型根据资料组织结构，提示词仍应要求覆盖适用的分析维度并明确披露缺失数据。先用 Jinja2 渲染，再交给 LangChain `ChatPromptTemplate`，不得在 Python 中维护平行的提示词正文。修订次数最多为 1。
- Reporter 详细执行日志由 `roles.report_generator.args.verbose` 控制，默认 `false`；启用后记录模型请求、工具调用和耗时。警告与错误不受此开关影响，始终写入 run 日志；不要用全局 LangChain debug 或 `print()` 输出运行诊断。
- Market Analyst 的详细执行日志由 `roles.market_analyst.args.verbose` 控制，默认 `false`；启用后记录模型请求、工具名/参数和耗时。警告与错误始终记录，不受 verbose 开关影响。
- PM 决策与 Reporter 通过校验的引用都要写入 manifest 的 citations；先按 evidence ID 校验，再按 `(evidence_id, section)` 去重。

## 12. RoleRunner / RoleOutput 合同

- 角色统一通过同步 `analyze(AnalystContext) -> RoleOutput` 执行。分析师可在此方法内部使用 LangChain 或同步 LangGraph 子流程；Team/RoleRunner 只负责传入上下文并缓存标准输出，不依赖子流程节点。异步 `ainvoke` 暂不属于现有合同。
- Reporter 与 `market_analyst` 使用 YAML/Jinja2 模板拆分 system/user 消息，再通过 LangChain `ChatPromptTemplate` 构造消息；Market Analyst 的参考配置为 `templates/analysts/market_spec.yaml`。它用同步、有界的工具调用循环按需读取当前 run 的市场证据，不使用 LangGraph，也不在分析时调用 Provider。其他 Analyst 和 PM 仍可能使用旧 `.j2`/单次客户端路径；不要假设全角色迁移已完成。
- 单阶段 Analyst 不因采用 LangChain 就额外引入 LangGraph；仅当角色确有多步分支/辩论流程时才实现内部同步图。工具轮次必须由提示配置或代码明确设上限；耗尽后执行无工具的最终综合，工具错误应记录并明确反馈，未知工具/越界证据访问必须失败或返回明确错误。
- 若 Analyst 的最终结构化输出无法解析，最多执行一次 YAML/Jinja 配置的无工具格式修复；仍不符合合同必须显式失败，不得用空字段或默认结论伪装成功。
- Analyst 的 YAML/Jinja 模板应同时作为 RoleRunner 校验和持久化的 `role.template`，`analyze()` 使用同一份渲染配置生成实际消息；不得在 Python 中维护另一套提示正文。配置至少拆分 system/user，并对工具轮次等运行边界进行校验。
- `tradingagents/run/role_runner.py` 负责角色插件实例化与配置、模型层级选择、提示词校验/持久化、上下文注入、run-local 缓存和输出落盘。新增角色执行入口优先复用 `RoleRunner`，避免在 Orchestrator 中复制执行闭包。
- `RoleRunner` 通过 `llm_service.resolve(tier)` 提供 `model_config`，通过 `llm_service.client(tier)` / `llm_service.chat_model(tier)` 注入 `llm_client` 和 `langchain_llm`；不得再保留自建客户端或全局共享 deep 模型的旁路。
- PM workflow 不直接访问 `PluginManager` 或 `StateManager`；通过注入的 `role_runner` 和 `role_output_persister` 调度角色与保存 PM 决策。提示词校验和持久化也应复用 `RoleRunner`。
- 缓存仍按同一 `run_id` 和 `role_id` 复用，不做配置差异检查或自动失效；Reporter 输出独立于 PM 决策保存，便于 resume 时只重试未完成步骤。

## 13. LLM 初始化、限流与重试

- `tradingagents/llm` 是唯一的 LLM provider 扩展入口。Orchestrator 通过 `LLMService.from_recipe()` 按 `models.quick` / `models.deep` 解析并初始化两套客户端，再向角色上下文注入 `llm_service`、`llm_clients` 和当前档位的 `langchain_llm`。
- LLM 插件必须实现 `get_chat_model() -> BaseChatModel`；`invoke()` 由 `BaseLLMClient` 提供兼容实现。只实现 `invoke()` 的旧插件必须得到明确的迁移错误，不得静默降级。
- API Key 通过 `.env` / 环境变量提供（`api_key_env` 或 provider 标准变量）；端点与运行参数通过 `models.*` 和 `models.provider_args` 配置，YAML 不应作为密钥的唯一来源。
- 角色、PM、Reporter 不得自行创建 LLM 客户端或读取 `TRADINGAGENTS_LLM_*`；RoleRunner 按角色 `model_tier` 注入对应的 client 和 ChatModel。
- 新增 provider 时在 `tradingagents/llm` 增加客户端文件并在 `registry.py` 注册；OpenAI 兼容族复用 `OpenAICompatibleClient` 和 `provider_specs`。
- 所有 provider 的同步/异步请求共享 `tradingagents.llm.rate_limiter.get_limiter()`，限流 key 默认按 provider 隔离；429、502、503、504 使用有界指数退避，SDK 自身重试关闭。
- 进程内 RPM 只能控制本进程发出的请求，无法统计其他进程或共用 API key 的调用，也不能绕过服务端 token/quota 限制；收到 429 时仍须保留明确错误和有限重试。

## 14. Agent 工作与计划管理

### 复杂任务主动维护计划

- 对涉及多文件/多阶段实现、架构调整或需要连续沟通决策的任务，Agent 应主动创建或更新仓库根目录 `plan.md`，不必等待用户单独要求“写计划”。简单问答、单点小修和纯检索任务不强制创建计划。
- 开始前检查现有 `plan.md` 和工作区状态；若已有计划仍对应当前工作，应在原计划上持续更新。不得覆盖其他仍在进行的任务计划；确需并行时使用有清晰主题的独立计划文件，并注明与主计划的关系。
- 计划应简洁记录问题与目标、范围/排除项、已确认的决策和假设、分阶段工作项、验收/验证标准及当前状态；不写时间估算，也不把尚未确认的猜测写成用户决策。
- 在讨论和实施过程中，遇到用户澄清、范围变化、重要发现或实现方案调整时，及时同步更新计划；已完成项、验证结果、剩余工作和阻塞原因也应准确反映。继续工作前重读计划，避免按过期方案实施。
- 计划用于协作和交接，不构成额外审批门槛：用户已明确要求实现时，可在形成并记录可执行方案后继续；只有关键行为选择仍有实质歧义时才先向用户确认。
- 根目录 `plan.md` 和 `plan-*.md` 默认是本地任务工作稿，不纳入 Git；需要长期共享的决策应整理到本文件、`docs/`、Issue 或 PR。只有明确需要团队共同维护的路线图才提交计划文档。

### 实施与交接

- 修改前阅读本规范及相关代码，检查 `git status`；保留用户已有的工作区改动，不回滚或覆盖无关内容。
- 采用与请求匹配的最小改动，复用现有架构；运行覆盖改动的定向测试或检查。无法验证时明确说明限制，不得把未验证的工作表述为已通过。
- **Commit 规范**：提交信息**必须用英文**，遵循 Conventional Commits（`type(scope): subject`），`type` 取值见「Git 提交规范」；不在 build/自动化模式下自动提交，所有提交需经用户确认。
- **不自动提交**：Agent 在 build/代码模式下完成修改后，**禁止自动执行 git commit**；必须等待用户明确要求才提交。
- 最终交接简洁列出主要改动、验证结果和未完成/阻塞项；计划文件需与实际实现状态一致。

---

> **更新规则**：修改架构模式、i18n 用法、目录结构、**模板规范、Evidence Schema、PM/Reporter 调度边界、角色执行合同、LLM 限流重试或 Agent 协作规范**时，**必须同步更新本文档**。
