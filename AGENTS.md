# TradingAgents 开发规范 (AGENTS.md)

> 供所有 AI Agent 和人类开发者遵循的开发规范，确保代码风格、架构模式、i18n 使用的一致性。

---

## 0. 项目阶段与必读入口

在开始处理分析、编排、角色或数据提供者相关任务前，先按以下顺序建立上下文：

1. 阅读本文件
2. 阅读 [`docs/README.md`](docs/README.md)（文档索引和当前阶段）
3. 阅读 [`docs/flow-architecture.zh-CN.md`](docs/flow-architecture.zh-CN.md)（端到端流程、状态、缓存、resume 和失败边界）
4. 阅读 [`docs/analysis-roadmap.zh-CN.md`](docs/analysis-roadmap.zh-CN.md)（分析能力演进路线图）
5. 涉及插件、provider、role 开发时，再阅读 [`docs/plugin-development.zh-CN.md`](docs/plugin-development.zh-CN.md)

当前阶段：**v1.0 稳定化（发版准备，功能冻结）**

v1.0 定位为“核心分析稳定版”：冻结新分析能力，集中稳定性、测试、文档和发版；专业分析师、A 股社交情绪等进入 v1.x。当前真实 run 测试矩阵 Round 01–08、10、11、12、13 均已通过（Round 09 因网络中断停止，非程序 bug，用户 2026-12-19 决定放弃本次 run；Round 10 合并测试通过；Round 11 NVIDIA 模型 13/13 美股 `en-US` 通过；Round 12 九只 A 股 2026-12-26 全部通过并完成独立报告审计；Round 13 十只（5 旧 + 5 新；A 股 `zh-CN` 5 + 美股 `en-US` 5）2026-12-29~30 在默认阻断下 10/10 通过，BUG-R13-001..021 中 20 个 `fixed_verified`、BUG-R13-009 `open` observation 归 §6.9，修复与报告已提交，见 `docs/test-reports/v1.0/README.md` 与 `docs/test-reports/v1.0/round-13/`），双语 `1.0.0` 正式发版说明已更新至 2026-12-31 状态。2026-12-26 晚间用户线下新跑 3 只仅 1 只通过（1/3），用户决定**在 v1.0 发版前调整 `data_refs` 校验重点**：直接引用证据数据按证据内容与单位一致即接受（不再要求单位进全局注册表），派生计算继续严格校验公式/量纲/结果；默认推荐 AKShare+A 股→中文报告、Yahoo+美股→英文报告，不推荐跨语言报告（2026-12-29 已验收通过并同步更新用户文档）。详见 `docs/analysis-roadmap.zh-CN.md` §6.8.9。**发版后首个重点攻坚专项为校验机制重构与 validation rule 框架整合**（`docs/analysis-roadmap.zh-CN.md` §6.9）：不再在现有 `data_refs.py` 上零星折腾，而是以“共享内核 + 子规则 + 统一仲裁”重新抽象校验机制，并评估 `data_refs` 聚合器与独立规则框架两种机制的整合。§6.8.9 调整已于 2026-12-29 完成设计实现、BUG-DRD-001..012 全部修复复验、四只全新真实 run（300308/600392/002011/AAPL 英文）报告审计通过并更新用户文档；`v1.0.0` 已发布（2026-12-31，tag 与 GitHub Release 见 `docs/release-checklist.zh-CN.md`）；全流程分析 skill `full-run`（`skills/full-run/`，默认确认门禁 + `--auto-apply` 仅应用无歧义修订）已于 2026-12-31 落地，发版前候选工作已完成。

推进顺序：

1. v1.0 发版前校验调整（§6.8.9）与 Round 13 十只回归：已于 2026-12-29/30 验收通过（直接引用绑定证据、派生计算严格校验；Round 13 10/10 passed）；用户文档已同步
2. v1.0 正式发版收尾：已完成（2026-12-31，`v1.0.0` tag 与 GitHub Release 已发布）
3. **发版后首个重点攻坚专项（§6.9）**：校验机制重新抽象 + validation rule 框架整合——共享内核（日期/单位量纲/数值匹配/公式求值/锚点/路径解析）+ 子规则（binding/direct/derived/report_*/领域口径）+ 统一仲裁（同一 ref 单一主判定、同一 failure 单一 owner、冲突检测、集中配置），并评估两种机制的整合方案；报告数值审核（§6.7）与 B 方案单位分域注册表（§6.8.8）作为该专项的文本侧子项/单位子系统接入
4. v1.x 规划：真实样本扩展与校验规则小幅迭代（metric-aware 匹配作为候选方案记录，暂不排期；详见 `docs/analysis-roadmap.zh-CN.md` §6.6）
5. AKShare 备用源/跨进程退避与 A 股新闻、政策、行业、社交情绪数据覆盖

当前优先级：v1.0 发版准备收尾。§6.8.9 的校验方向调整（直接引用绑定证据、派生计算严格校验）已于 2026-12-29 验收通过并同步更新用户文档，Round 13 十只回归已于 2026-12-30 全部通过（10/10 passed，BUG-R13 20 `fixed_verified` / 1 `open` observation）并已提交；全流程分析 skill `full-run` 已于 2026-12-31 落地；`v1.0.0` 已于 2026-12-31 发布；发版后按 §6.9 启动校验机制重构与规则框架整合专项。Round 01–08、Round 10、Round 12 九只已通过；晚间 3 只新标的曾仅 1/3 通过，暴露直接引用单位/量词/近似表达/路径口径过严，已由 §6.8.9 调整解决（BUG-DRD-001..012 全部 `fixed_verified`，四只全新真实 run 报告审计通过）。validation 规则其余仍只按真实 run 暴露的表达差异小幅迭代（新启发式先 warning，连续多轮无误报后再考虑阻断），不新增专业分析师。辩论属于**可复用的分析方法**（`tradingagents/roles/debate.py`），新增辩论式角色应复用它，不要复制实现。

当前已稳定：

- PM 审核与 finalize 工作流
- PM 编排配置（`sequential / parallel / auto`）、`tradingagents plan`
- YAML + Jinja2 分析师提示词
- Reporter 草稿 + PM 审核 + 确定性校验
- data_refs + 可插拔校验规则的"校验 → adjust → resume"闭环
- §6.8.9 校验方向（直接引用按证据内容与单位一致接受；派生计算由 `derived_refs.py` 严格复算；近似/阈值/方向/路径恢复/情景假设 `partial` 不阻断；跨维度/10x/精度造假/派生错误阻断）
- §6.9 发版后专项入口已记录：校验机制重构（共享内核 + 子规则 + 统一仲裁）与 validation rule 框架整合评估；`tests/` 已规范化并纳入 Git（语义命名 pytest 测试集，旧本地测试归档于 `.planning/archive/tests-pre-normalization-20261229/`）；东财直连客户端 `_em_client.py`（`curl-cffi`）
- canonical payload 归一化与 provider schema 校验
- 上下文预算、工具结果截断与 provider 级 TPM 限流
- Research Manager 多轮多空辩论（默认 2 轮，bull/bear 独立 + rebuttal + judge 综合）
- Risk Manager 三方风险辩论（aggressive/conservative/neutral + judge，固定单轮）
- 只读 run 流程状态 `tradingagents status` 与离线流程回归 `tradingagents selftest --suite flow`
- V-005 逐项人工确认豁免（`confirmed: true` + `allow_unverified: true`，仅作用于对应 `data_refs`，状态 `partial`）与报告修订记录附录
- CLI/日志/异常用户可见文案 i18n（`zh-CN` / `en-US` key 对齐）
- 项目级 Agent skills（`skills/flow-verify`、`skills/run-audit`、`skills/validation-triage`、`skills/derived-value-audit`、`skills/report-finalize-triage`、`skills/session-bridge`、`skills/full-run`）
- 美股与 A 股配置分离、A 股 AKShare 预置配置

已知延后项：

- 港股（HK/Yahoo）数据缺口：v1.0 标记为 `unsupported` / 已知限制，运行时提前中止留到 v1.x
- `narrative_amount_scale` 仍为启发式 warning（非阻断、`requires_confirmation=true`），只识别中文 `亿元/亿`，英文 narrative 需人工抽查；metric-aware 金额匹配候选暂不排期（§6.6）
- `data_refs.value` 合同要求单个数字；原生区间 schema（`value_max`）未实现，区间/文本由提示词和 output_repair 约束；派生值已按 §6.8.9 严格校验（`tradingagents/evidence/derived_refs.py`：四则算式、inputs ref_id、量纲代数、期间/口径、近似输入精度、容差，统一 `derived_unverified` + `reason_code`），`skills/derived-value-audit` 复用同一求值器；`report_numeric_scale._collect_refs` 仍只收 `verified` refs
- 直接引用按证据内容与单位一致即接受（不查单位注册表；`units.yaml` 仅用于已注册同维度等价换算与派生量纲），近似/阈值锚点/方向推断/全文兜底/路径唯一恢复为 `partial + warning`（不冒充 `verified`）；`partial` 的 period/basis 未独立核验不阻断；非逐字 `quote` 匹配未严格绑定 period/最新行（§6.7/§6.9 v1.x 目标）；已知非阻断观察项（`走低/走高` 与英文方向词、`计算方式` 派生标记、`元/股` 表格行裸数字路径、英文报告免责声明模板硬编码中文）记录在 `docs/test-reports/v1.0/data-refs-direction/README.md`，发版后按需处理
- 用户文档（`README.zh-CN.md`、`README.md`、`docs/user-guide.zh-CN.md`、`docs/configuration.zh-CN.md`、`docs/user-faq.zh-CN.md`、`docs/manual-review.zh-CN.md`）已同步 §6.8.9 校验方向说明与默认同语言报告组合（AKShare+A 股→中文报告、Yahoo+美股→英文报告，不推荐跨语言报告）
- **发版后重点攻坚专项（§6.9）**：校验机制重新抽象为“共享内核 + 子规则 + 统一仲裁”，并评估 `data_refs` 聚合器与 validation rule 框架两种机制的整合；报告非结构化数值审核（§6.7，报告数字抽取/两级对账）与 B 方案单位分域注册表（§6.8.8）并入该专项，v1.0 发版前不实施
- AKShare 东方财富接口限流、缓存和备用源策略（已实现进程级 TTL 缓存、限流/网络失败冷却与 `_em_client.py` 东财直连客户端（`curl_cffi` Chrome 指纹、会话预热、子域轮换、随机延时）；备用源与跨进程退避仍待办）
- A 股新闻、政策、行业和社交情绪数据覆盖
- 固定报告头部格式（暂不强制）
- 慢速 provider 默认 `models.deep.request_timeout` 为 600s（可通过 `--set` 覆盖）

维护要求：阶段目标、优先级或长期架构决策发生变化时，必须同步更新 `docs/analysis-roadmap.zh-CN.md` 和 `docs/README.md`，确保新会话能主动找到最新上下文。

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
| 异常/日志中的用户可见文案 | 使用 `i18n.t(...)` 并同步 zh-CN/en-US key；CLI 命令显式传入 `i18n`，库层按现有模块模式使用 `get_i18n().t()` | 硬编码中文/英文或只在单语言文件新增 key |
| 表格表头 | `i18n.t("cli.subcommands.evidence.col_id")` | 硬编码 "ID" |

### 语言切换
- 全局 `--lang` 参数放在**主 parser**；`run` 子命令保留兼容的 `--lang`（`default=argparse.SUPPRESS`），两种位置等价，新脚本优先使用全局形式。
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

### 2.5 语言注册表（强制）

语言相关映射与语言码解析**必须**走全局注册表 `tradingagents/config/languages.py`，
不得在 CLI、Orchestrator、角色、报告生成或漂移检查等模块散落硬编码 dict / 条件分支
（如 `{"zh-CN": "中文", "en-US": "English"}.get(lang, "中文")`、
`"简体中文" if ctx.lang == "zh-CN" else "English"`）。

| 规则 | 说明 |
|------|------|
| **单一事实源** | canonical 码、别名、i18n 显示 key、提示词语言词、漂移语言类均在注册表一项中声明 |
| **统一入口** | `normalize_language()` 归一为 canonical 码；`resolve_language()` 返回 `LanguageSpec`；提示词用 `language_prompt_word()`，漂移检查用 `language_drift_class()` |
| **未知语言显式报错** | 未知值抛 `ValueError`（文案走 i18n `errors.unknown_language`），禁止静默回退到某种语言 |
| **canonical 贯穿** | `output.lang` 持久化/传递 canonical 码（`zh-CN` / `en-US`）；报告文件名、HTML `lang`、附录元数据与正文语言一致 |
| **新增语言** | 注册表加一项 + i18n 双 catalog 加键，不改消费点代码 |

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
| **canonical payload** | 报告关键证据类型必须符合 `tradingagents/providers/canonical.py` 的 canonical schema；详见 §9.4 和 `docs/plugin-development.zh-CN.md` §9.5 |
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

优先运行覆盖改动的最小测试集；只有定向测试暴露问题或改动范围较大时再扩大验证范围。独立 smoke 脚本应指定具体文件，不要把通配符路径直接传给 Python。

**测试资产纳管（2026-12-29 用户确认）**：主仓库 `tests/` 已取消整目录忽略并纳入 Git 跟踪，仅保留规范 pytest 测试集、最小测试插件与夹具（`tests/mock`、`tests/plugins`、`tests/recipes`、`tests/report_configs` 等），文件按语义命名（不再使用内部版本号/BUG 编号作为文件名）。原本地 `tests/`（含 `tests/manual/` 轮次脚本、历史 run 夹具与临时产物）整体归档于 `.planning/archive/tests-pre-normalization-20261229/`（嵌套独立仓库，**不进入主仓库**，不得 `git add -f`）。`pytest` 配置位于 `pyproject.toml` 的 `[tool.pytest.ini_options]`（`testpaths = ["tests"]`、`python_files = ["test_*.py"]`）。所有新建/修改的测试文件需有模块级中文 docstring；不要把真实 run 产物、密钥、大体积夹具或手工测试脚本加入 `tests/`。

### 6.0 tests 目录使用规范（长期原则）

`tests/` 是纳入 Git 管理的规范测试资产，下列原则为长期要求，后续新增/修改测试一律遵守：

| 原则 | 说明 |
|------|------|
| **纳入 Git 管理** | 新测试文件必须可独立运行、可复现，能被 `git` 正常跟踪；不得依赖被忽略路径或 `git add -f`。 |
| **自包含** | 测试用 `tmp_path` 内联证据/数据构造场景，**不依赖 `runs/` 下的历史真实 run**；需要真实 run 的一次性验证材料留归档，不进 `tests/`。 |
| **语义化命名** | 文件名体现测试主题（如 `test_data_refs_direction_matrix.py`），不使用内部版本号、轮次编号或 BUG 编号。 |
| **模块级中文 docstring** | 每个测试文件顶部说明覆盖类别与用途。 |
| **提炼而非照搬** | 从归档矩阵（如 `.planning/archive/.../data-refs-direction`）提炼回归用例时，要核对原始证据/锚点后再内联还原，确保语义准确（例如「接近九成」锚点 ≈90%，而非任意百分比）。 |
| **归档只作参考** | `.planning/archive/` 下的脚本（如 `inject_counterexamples.py`）是一次性验证材料，仅作历史参考；常规回归直接用 `tests/` 下提炼后的 pytest，不再去归档目录跑。 |
| **改动配回归覆盖** | 修 bug 需补定向测试（正例 + 反例），并跑定向测试、反例矩阵与 `selftest --suite flow`，确认「该拒的仍拒」（错值/10x/错量纲/反向方向不得被误接受）。 |
| **不自动提交** | 测试与代码改动完成后等待用户确认再提交；提交信息用英文 Conventional Commits。 |

> 记录：2026-12-29 由 Round 13 测试会话与主对话确认，`tests/evidence/test_data_refs_direction_matrix.py` 为提炼示例。

### 6.0.1 校验失败的处理分类（长期原则）

遇到 `data_refs` / 规则校验 `rejected` 时，**测试会话与主会话必须先对问题分类，再决定处理路径**，不得一遇到拒绝就默认「程序误判、去改程序」，也不得默认「用 `--allow-unverified` 绕过」。分类依据是当前校验规则的基本原则（§6.8.9 直接引用按证据内容与单位一致接受；派生计算严格复算；跨维度/10x/精度造假/方向相反阻断）。

| 类别 | 判定依据 | 处理路径 |
|------|----------|----------|
| **模型输出错** | ref 的 value/unit/quote/metric 与证据不符（抄错、写错单位、漏派生公式、编造数字） | `adjust` 修正为证据支持的值（优先），或 `adjust --file` 用 `fields` 原子改多字段；不删证据 |
| **校验器误拒** | ref 的语义与证据完全一致、有逐字 quote 支持，但被规则拒绝（如「百分点」未注册导致符号推断被挡） | **改程序**（最小改动 + 定向正反例 + 回归矩阵 + `selftest --suite flow`） |
| **无法人工修正 / 修正会降低可信度** | 只能靠 `--allow-unverified` 绕过校验，但该值有确定性证据支持；或改 ref 会让报告与证据不一致（如把 `-3.11` 改成 `+3.11`） | **改程序**（这是改程序的唯一正当理由：程序误判且人工修正不可行/会损害可信度） |
| **已知非阻断观察项** | 已在 `docs/test-reports/v1.0/<round>/README.md` §5 登记，只记录不阻断 | 记录，不当作新 bug |

判断要点：

- **先问「这个 ref 的语义是否真的对、有没有逐字 quote 支持」**，再问「规则是不是误判」——顺序反了就会为了迁就旧断言而放宽语义。
- **人工修正（`adjust`）优先于改程序**：能通过修正 ref（值/单位/公式/证据）让语义正确的，不改校验器。
- **改程序的门槛**：必须同时满足「属于程序误判」+「人工修正无法完成，或虽可绕过校验但会降低报告可信度」；只满足其一仍应走 `adjust` 或记录为观察项。
- **`--allow-unverified` 是最后手段**，仅用于确实无法由证据验证、且用户显式确认的项；不得用它绕过确定性证据支持的修正，也不得用它替代程序修复。
- **对 bug 报告（含测试会话的 `expected` 建议）先独立复核**，不把报告里的"建议方向"当权威；报告写"建议改程序"也要先用上面分类表核对一遍。

> 记录：2026-12-29 由主对话与程序会话在 BUG-R13-003 复盘中确认（该 bug 属「校验器误拒」，此前一度按"改 metric/unit 绕过"考虑，被主对话拉回先做问题分类）。

### 6.1 依赖管理规范（uv）

项目根目录 `pyproject.toml` 同时服务 `uv` 和 `pip`，**没有** `requirements.txt`，也不要新建或维护 `requirements.txt`。

| 场景 | 正确做法 | 禁止做法 |
|------|----------|----------|
| 新增运行依赖 | `uv add <package>`（由 uv 更新 `pyproject.toml` 及锁文件如生成） | 手改 `pyproject.toml` 依赖清单、裸 `pip install` 修改项目依赖 |
| 新增可选依赖 | `uv add --optional anthropic <package>`（可选组名以 `pyproject.toml` 的 `[project.optional-dependencies]` 为准） | 手改 optional-dependencies 列表 |
| 移除依赖 | `uv remove <package>`（可选依赖按 uv 支持的组参数移除） | 手动删除依赖条目 |
| 安装/同步环境 | `uv sync`（可选依赖 `uv sync --extra anthropic` 等） | 用 `pip install` 覆盖项目环境后不回写依赖声明 |
| 临时排查第三方包 | 明确说明为临时排查，不写入项目依赖；结束后清理 | 把临时 `pip install` 当作项目依赖变更 |

同步安装/运行示例：`uv sync`、`uv run tradingagents run --ticker AAPL`；传统 `pip install -e .` 仍保持兼容。文档中的依赖示例命令不要实际执行 `uv add`。

---

## 7. 提交前检查清单

- [ ] 代码通过 `py_compile` 语法检查
- [ ] 运行与改动直接相关的定向测试；确无可运行测试时说明原因
- [ ] CLI 或用户可见消息变更时，验证 `--lang en-US` 和 `--lang zh-CN`
- [ ] CLI 帮助、错误和状态消息通过 `i18n.t()`；角色提示词及报告内容放在相应 prompt/config 中，不要求逐句做 CLI i18n
- [ ] CLI 捕获展示的异常文案和运行日志中的用户可见文案通过 `i18n.t()`（CLI 命令显式传入 `i18n`，库层按现有模式使用 `get_i18n().t()`）；不改变异常类型、错误语义、退出码和校验逻辑
- [ ] 新增 i18n key 已同步添加到 `zh-CN.yaml` 和 `en-US.yaml`
- [ ] 新文件有模块级 docstring（中文）
- [ ] 新命令遵循 `commands/` 目录结构和注册模式
- [ ] `tests/` 变更仅包含规范 pytest 测试与最小夹具，不带入真实 run 产物、手工脚本或 `.planning/` 归档内容；不得 `git add -f` 强制添加被忽略路径
- [ ] 依赖变更通过 uv 管理（`uv add` / `uv remove`，不手改 `pyproject.toml` 依赖清单，不新建 `requirements.txt`）

---

## 8. Jinja2 模板规范

### 反斜杠转义规则

在 Jinja2 模板或 YAML 提示词配置（`.yaml` / `.j2` 文件）的**纯文本区域**（非 `{{ ... }}`/`{% ... %}` 表达式内）出现字面量反斜杠时，**必须写双反斜杠 `\\`**：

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
- 内置角色提示词统一使用 `templates/**/*.yaml`（提示词内部嵌入 Jinja2）；`.j2` 仅保留给 `RoleBase.analyze` 通用回退和自定义插件，不再作为内置角色的默认模板。
- 当前统一实现位于 `tradingagents/prompt/renderer.py`；Report、PM 和 Analyst 的文件模板都应复用它，不要引用不存在的 `report/renderer.py`。

### Jinja2 语法禁忌（极易踩坑）

| ❌ 禁止写法 | 原因 | ✅ 正确替代 | 示例位置 |
|------------|------|------------|----------|
| `{{ [expr for x in list] }}` | **Python 列表推导式**不被 Jinja2 表达式支持 | `{% for x in list %}{{ expr }}{% if not loop.last %}, {% endif %}{% endfor %}` 或自定义 filter | 任意 Jinja2 模板 |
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
| `raw_payload` | 报告关键类型使用 canonical schema；provider-specific 类型保留其文档化结构 |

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
- Provider 无法提供数据（抓取失败、无记录或空结果）时必须返回空列表 `[]`，不得返回空载荷或只带 `error` / `withheld` 标记的占位 `RawEvidence`；`DataRouter` 会过滤这类占位载荷并跳过落盘，不写入 `runs/<run_id>/raw/` 或 `evidence_manifest.json`。缺少该证据类型时由分析师按数据缺口披露，不得伪造数据。
- 报告关键类型（`market_raw_kline`、`market_indicators`、`market_verified_snapshot`、`news_raw`、`global_news_raw`、`macro_raw`）必须归一化到 `tradingagents/providers/canonical.py` 约定的 canonical schema；字段统一小写 `snake_case`，数值为 JSON number 或 `null`，时间序列按日期升序。详细合同见 `docs/plugin-development.zh-CN.md` §9.5。
- Provider payload 必须保存请求窗口内的完整数据，不得只保存 `head(N)` 预览；下游计算（如技术指标）必须读取完整数据，不能复用预览字段。
- `financials_raw` 应提供最小信封字段 `statement_type` / `freq` / `csv`，并尽量补充 `periods` / `period_format` / `row_count` / `sort` / `latest_data_date`；缺失时只记录 `run.canonical_envelope_warning`，不阻断分析。单位白名单与维度由 `config/validation/units.yaml` 提供，配置缺失或格式错误时回退内置常量。
- `DataRouter` 落盘前统一调用 canonicalization；转换失败回退原始 payload 并记录 `run.canonical_payload_failed`，不符合 canonical schema 时记录 `run.canonical_schema_warning`。新增 provider 不得把 `Close`/`close`/`c`、CSV/list、`N/A` 字符串等差异直接留给模型处理。
- `canonical.py` 的字段映射只兼容现有预置 provider 的已知源结构，不是可扩展的 alias 注册表；新增 provider 应直接输出 canonical payload。
- `financials_raw`、`fundamentals_raw`、`insider_raw`、`sentiment_social_*` 暂不做跨 provider 语义归一化，但必须可 JSON 序列化、在 provider schema 中说明字段和单位；`financials_raw` 保持 `statement_type`、`freq`、`csv` envelope，行项目名称可保留 provider 原始标签。
- 新增 provider 专属字段说明时，应通过 provider schema 或对应的共享 evidence-type 配置明确表达；共享配置只放跨角色成立的数据语义。

## 10. Evidence 提取工具规范

- 证据工具只读取当前 run 的 `evidence_manifest.json` 和 `raw/` 文件；工具调用期间禁止重新调用 DataProvider 或联网补数。
- 显式调用 `get_evidence(evidence_id)` 时，将所指 raw 文件中的完整 `raw_payload` 返回，不做结构归一化或默认截断；顶层记录列表按日期键降序（最新在前）返回，**只在读取时排序，raw 文件不改写**；较大的 payload 会消耗更多上下文/token。只有模型明确需要字段级提取时才调用 `get_evidence_fields`。
- `get_evidence_fields` 支持单条与批量提取：`evidence_id` 读取单条并保持旧返回结构；`evidence_ids` 批量读取指定记录；`evidence_type` 按 canonical 或来源类型批量读取当前角色可访问的整族证据。批量结果通过 `max_records` 限制条数并用 `truncated` 标记截断，逐条返回错误而不中断整次调用。分析师提示词应优先引导按证据类型批量读取，允许模型自行选择具体 ID 或单条读取。
- LangChain 分析师在发送提示词前注入当前 run 的证据索引：按 canonical evidence type 分组列出 evidence ID、摘要标识和该记录实际可请求的顶层字段。索引来自 manifest/indexer，不要求 DataProvider 额外声明元数据；模型应直接使用索引中的精确 ID 调用 `get_evidence_fields`，不得编造 ID。
- LangChain 分析师在每次分析结束后做只读的证据覆盖检查：记录实际读取的 evidence ID，统计未读证据及其类型，写入 `RoleOutput.fields["evidence_coverage"]` 并以 warning 记录未读清单。该检查仅用于诊断和报告数据限制，不终止分析，也不得据此伪造结论。
- `consumes` / `produces` 只表达依赖和执行顺序；原始证据访问权限由 `roles.<role>.args.evidence_access` 单独声明。支持 `none`、`own`、`upstream_direct`、`upstream_transitive`、`all`，并可用 `max_reads` / `lineage_depth` 限制读取。
- 运行时自动计算三层范围：`citation_scope`（自身直接证据 + 上游引用闭包）、`read_scope`（自身直接证据 + 直接上游引用 + 有界 lineage）、`verified_scope`（实际读取记录）。不手工维护 evidence ID。`upstream_*` 模式必须消费其他 team role 的分析结果；否则打印 warning 并回退为 `own` 或 `none`。上游模式只提供 `get_evidence` / `get_evidence_fields` 等只读工具，不提供 `list_evidence` 发现入口。
- 下游角色以上游分析为主要输入；原始证据只用于核验，不得发现新证据、重新计算上游指标/估值或扩大分析范围；发现冲突必须显式披露，并继续使用原始 evidence ID。
- 分析师的 `data_suggestions` 统一为对象列表（`category`、`suggested_evidence_type`、`suggestion`、`reason`、`priority`，可选 `fields`、`coverage`、`impact`）；字符串形式由 `tradingagents/evidence/data_feedback.py` 规范化兼容。PM 在 Reporter 之前做确定性聚合，去重并写入 `runs/<run_id>/outputs/data_feedback.json`。
- 聚合结果使用 `evidence_coverage` 和 manifest 区分 `unread_existing`（已有证据未读）、`insufficient_fields`（已有类型字段/频率不足）和 `missing_capability`（当前没有该类数据）。报告只能展示后两类中的高/中优先级项，并标注为平台数据改进建议；`unread_existing` 不得写成数据缺失。
- `tradingagents feedback` 汇总多个 run 的 `outputs/data_feedback.json`，按证据类型/类别、状态和优先级统计跨 run 的数据需求；默认排除 `unread_existing`，用于 provider 和证据类型建设，不参与单次报告生成。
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
- JSON 中嵌入 CSV 的 payload 必须显式报告 CSV 列，并通过字段工具按列提取；不得把 CSV 列误报为 JSON 顶层字段。大数据返回应有行数上限并报告是否截断；CSV 字段提取按 `报告日` / `report_date` / `date` 等期间列选择最新 N 行，不依赖 provider 的文件顺序，并通过 `csv_row_selection` 标注选择策略。JSON 列表证据（`holders`、`transactions`、macro `data` 等）同样按 `date` / `公告日期` / `截至日期` 选择最新 N 行，并通过 `records_row_selection` 标注选择策略。
- Analyst 构造证据工具时应传入该角色的 `consumes` 作为 `allowed_evidence_types`，并默认关闭 `include_analysis_outputs`；证据类型范围必须由工具运行时对列表、搜索、schema 和 raw 提取一并执行，不能只依赖提示词约束。Reporter 等确需跨角色读取的场景保留显式宽范围配置。
- DataRouter 只接受 provider 声明 `provides` 的请求类型，并校验返回的 `RawEvidence.evidence_type` 与请求一致；写入 manifest 时保留 provider 返回的 `params`。落盘前必须调用 `tradingagents/providers/canonical.py` 归一化报告关键类型，并按 canonical schema 校验；失败或不合规只能显式告警/回退，不能静默接受 provider 结构差异。

## 11. PM / Team 调度边界

- Orchestrator 负责配置、插件、证据采集与上下文准备，随后调用 PM；不得在 Orchestrator 中编排 Analyst 或 Reporter。
- `--resume` 与 `--ticker` 互斥；续跑标的必须从 `evidence_manifest.json` 的 `ticker` 读取，旧 run 未记录时按证据摘要中的 `for <ticker>` 回退推断。禁止用续跑参数覆盖原始标的，否则报告文件名和内容会使用不同标的。
- PM 使用同步 LangGraph `StateGraph` 串联 Analyst、Reporter 草稿、PM 审核和最终落盘：`analysts -> reporters(draft) -> pm_review -> finalize`。分析师先按 `consumes` / `produces` 稳定拓扑排序，同一批可执行角色遵循 Team 配置顺序。缺少角色配置或存在依赖环时必须显式失败。图内不启用 checkpointer，resume 继续依赖 RoleRunner 的逐角色输出缓存。
- `roles.project_manager.args.orchestration` 支持 `analyst_mode`（`sequential` 默认 / `parallel` / `auto`）、`max_parallel` 和 `respect_dependencies`。`auto` 按拓扑层级分批、同层线程池并行，`parallel` 按 ready 集合动态调度；依赖继续由角色 `consumes` / `produces` 推导，不在编排配置中重复声明。并行模式必须通过 `RoleRunner` 的输出锁和角色实例锁保护共享状态，单个角色失败必须显式传播。
- 辩论式分析统一实现在 `tradingagents/roles/debate.py`：配置读取与校验、阶段提示词渲染、单方执行（有界工具、格式修复、引用上限）、judge 执行和 transcript 落盘。新增辩论式角色必须复用它，不要复制执行代码。
- Research Manager 的多空辩论在 `analyze()` 内部执行多轮：第 1 轮 `bull_opening -> bear_opening`，第 2..N 轮 `bull_rebuttal -> bear_rebuttal`，最后由 judge 综合（`max_rounds` 支持 1–3，默认 2）。Bull/Bear 不作为 Team 顶层角色。配置位于 `roles.research_manager.args.debate`，提示词在同一条 `research_manager_spec.yaml` 的 `debate.bull` / `debate.bear` / `debate.bull_rebuttal` / `debate.bear_rebuttal` / `debate.judge` 段；完整 transcript 写入 `outputs/research_debate.json`，对外 `ResearchManager` 输出合同保持不变。每轮 turn 写入 `round` 和 `phase`；`history_mode`（默认 `last_round`，可选 `full`）控制历史上下文，`max_history_chars` 是总长度上限，默认 `last_round` 下更早轮次按 `history_earlier_turn_chars` 截断。Bull/Bear 使用 `key_points: [{claim, evidence_ids}]`，`cited_evidence` 由平台从 key_points 汇总；Judge 使用 `key_evidence_summary: [{claim, evidence_ids}]` 并据此派生最终引用，避免全量复制上游引用。`max_key_points` / `max_evidence_per_claim` 控制引用结构，`max_citations_per_turn` 仅作为安全上限，超限时告警但不静默裁剪论点。
- Risk Manager 的三方风险辩论在 `analyze()` 内部执行 `aggressive -> conservative -> neutral -> risk_judge`，三方独立调用且不作为 Team 顶层角色。配置位于 `roles.risk_manager.args.debate`，提示词在同一条 `risk_manager_spec.yaml` 的 `debate.aggressive` / `debate.conservative` / `debate.neutral` / `debate.judge` 段；transcript 写入 `outputs/risk_debate.json`，对外 `RiskManager` 输出合同保持不变。当前 `max_rounds` 只支持 1，`>1` 显式报错；本阶段不给 Risk Manager 增加 `data_refs`。
- 辩论阶段的 `max_key_points` / `max_evidence_per_claim` / `max_citations_per_turn` 必须渲染进提示词，不能只作为事后告警阈值；否则模型不知道上限，会持续超限。
- 角色输出语言由 `output_language` 控制。system 和 user 消息都应重申目标语言（尤其是 user 消息），避免模型跟随证据或上游分析的语言；`RoleRunner` 对 narrative 的明显语言漂移只记录 warning，不阻断流程。
- PM 在运行开始时构建编排计划，写入 `outputs/orchestration_plan.json` 并记录日志；`tradingagents plan` 使用同一份推导逻辑做只读展示，不得另建一套依赖配置或绕过 `consumes` / `produces` 契约。
- 角色 `prepare_context()` 注入的上游输出必须出现在该角色的 `consumes` 中，否则依赖图、resume 顺序和证据引用范围会不一致。当前 `research_manager` 消费四个基础分析师，`trader` 消费 `research_conclusion`、`market_outlook` 和市场原始证据，`risk_manager` 消费研究和价格结构结果。
- `RoleSpec.consumes` / `produces` 的解析优先级：配置中显式写出的值优先（包括空列表 `[]`）；字段缺失时才回退到角色类的默认属性。Orchestrator 在插件加载后、`plan` 在构建编排前统一调用 `fill_role_contracts()`，确保依赖图、配置校验和证据访问范围使用同一份有效合同。
- Reporter 是 PM workflow 的子步骤，不得注册为 Orchestrator 的顶层节点。
- `team.report_generator` 是首选配置入口，值为 `roles` 中定义的 Reporter role ID。PM 通过 `run_team()` 安排 Reporter，平台 `RoleRunner` 负责实例化、缓存、上下文注入和产物保存。
- Reporter spec 解析（`team.report_generator` / PM 内联 `args.reporters`）、Reporter 调度、草稿引用（`report_validation.cited_evidence_ids`）与 PM 引用收集都在 PM 内完成；Orchestrator 不解析 Reporter spec，只把 PM finalize 输出的 `citations` 写入 manifest。
- 若 Team 未配置 Reporter，可兼容 PM `args.reporters` / `args.reporter` 中的单个内联配置；多份内联配置必须转换为独立的 Team role 配置，避免共用角色缓存和产物路径。
- Reporter 只生成草稿并做确定性校验，不执行内部 LLM 修订；PM 审核结果先持久化，再进入 finalize。resume 命中 PM 缓存时仍应运行或复用 Analyst 和 Reporter 输出，使报告失败后可以只恢复未完成步骤。PM review 缓存与草稿绑定：审核结果记录 `draft_sha256`，resume 时若当前 Reporter 草稿摘要不一致，必须丢弃缓存并重新审核，禁止把旧审核的 issues/章节补丁应用到新草稿。
- PM 审核使用 `templates/review/pm_review_spec.yaml`（YAML + Jinja2），通过有界只读证据工具检查客观性、引用、多空平衡、数据限制、角色覆盖、交易语言是否标注为情景参考以及结构完整性；输出 `verdict`、`issues`、`analytical_bias`、`confidence`、`section_patches`、`literal_replacements`、`data_gaps`、`review_summary`。审核最多一次无工具格式修复。
- 章节补丁必须提交目标章节的完整正文。`apply_section_patches_detailed()` 会拒绝把大段正文替换成短摘录（保留不足 50%）或删除两个及以上子标题的补丁：审核阶段触发一次格式修复，finalize 阶段把补丁标记为 `rejected`、保留原章节并计入校验错误。不得让模型只返回一个子章节就静默覆盖整节。
- `literal_replacements` 用于精确修正错误数字、证据 ID 或名称，每条包含 `scope`（`section` / `context` / `report`）、`old`、`new`、可选 `expected_occurrences`、`fixes_issues`、`evidence_ids`。`section` 只替换目标章节，`context` 需前后文匹配，`report` 必须声明预期出现次数；平台按顺序应用并验证匹配数、替换数、作用域内是否残留旧值，以及 `occurrence=all` 时全文是否仍有旧值。替换失败或残留不得静默放行。`new` 不得包含 `old`；否则替换后旧文本仍存在，应在 `normalize_literal_replacements()` 阶段拒绝并触发一次 review 格式修复，而不是拖到 finalize 失败。同一 `old` 出现在多个章节时，应使用 `report` scope + 总 `expected_occurrences`，或为每个实际包含它的章节各生成一条；不得把 replacement scope 指向不包含 `old` 的章节。`old` 在原草稿中根本不存在时标记为 `stale_target` 并计入校验错误，不得伪装成 `already_satisfied`；只有原草稿包含 `old`、但章节补丁已把它移除时才视为已满足。`evidence_ids` 只接受 `ev-*`；`df-*` 等 data-feedback ID 会被过滤并记录 warning，不得因此中止审核。`cited_evidence` 同理，但未知 `ev-*` 仍须显式失败。
- PM issue 必须区分 `impact`：`text_only` 表示单纯抄错、引用 ID 或名称错误，不影响任何分析结论；`analysis` 表示错误数据可能改变或已经影响分析师结论、研究结论、价格结构、风险评估或情景设定。未被修复覆盖的 `impact=analysis` 问题默认失败并提示，由用户决定是否重新分析，不自动重跑；若问题已被已应用的 `section_patches` / `literal_replacements` 通过 `_issue_addressed()` 覆盖（例如用户接受修复后重跑 finalize），则不再阻断定稿，但审核记录仍保留原始 issue 与 `impact`。`TRADINGAGENTS_VALIDATION_BLOCKING=0` 时降级为 `validation.suppressed` 并允许定稿。
- `_issue_addressed()` 同时接受章节补丁和已应用的字面替换：章节匹配优先按章节号（如 `4.1`），再按标题文本；替换可通过 `fixes_issues` 或问题描述中的 `old` 文本关联。高风险问题与 `impact=analysis` 问题未被覆盖时，`finalize_report()` 必须失败。
- 报告审核历史必须保留在 `runs/<run_id>/report/attempts/<NNN>/`（至少 `draft.md` 和 `review.json`，通过时再包含 `final.md`/`final.html`），并在 `report/review_history.json` 维护 attempt 索引和最终报告指针。首次启用 attempt 布局时，旧的 `outputs/report_review.json` 必须迁移到 `report/attempts/000_legacy/`，不得直接覆盖。`outputs/report_review.json` 仅作为兼容入口，写入最新 attempt 摘要、`attempt_path` 和 `history_path`，不得覆盖或替代不可变的 attempt 历史。
- `outputs/report_review.json` 兼容摘要至少包含 `schema_version`、`review_id`、`attempt`、run/ticker/preset、审核角色与模型档位、草稿路径/`sha256`、审核内容、章节补丁与字面替换的应用明细、校验前后状态、最终报告路径与 `sha256`。校验失败时也必须写入，便于复盘。
- PM 只输出章节补丁和字面替换，不重写全文；`finalize_report()` 用代码应用补丁与替换，并调用 `tradingagents/report/validation.py` 重新校验引用、必需章节、禁止交易建议词和必需披露项。校验失败时写入 attempt 历史、`outputs/report_review.json`、记录 `run.log` 错误并显式抛错，不得把草稿当作最终报告。
- Reporter preset 的 `report_spec.yaml` 是该 preset 的配置入口，集中定义 Jinja2 system/user/forced-final 提示词、有界工具轮次及可选的 `required_sections`；未配置固定章节时由模型根据资料组织结构，提示词仍应要求覆盖适用的分析维度并明确披露缺失数据。默认 preset 的 `required_sections` 使用纯数字（`1`–`7`），`validate_report()` 按标题编号校验，不依赖标题文本语言；提示词要求章节标题使用 `{{ output_language }}` 并保留编号，避免英文报告沿用中文章节标题。先用 Jinja2 渲染，再交给 LangChain `ChatPromptTemplate`，不得在 Python 中维护平行的提示词正文。
- 最终报告以“分析倾向：偏积极/中性/偏谨慎”为主。如报告包含买卖方向、价格区间、止损/目标价或仓位示例，必须明确标注为情景参考，并在报告开头或结尾保留免责声明（仅供参考、不构成投资建议、风险自担）。禁止保证收益、稳赚不赔、必涨必跌、零风险或内幕消息等表述。
- Reporter 详细执行日志由 `roles.report_generator.args.verbose` 控制，默认 `false`；启用后记录模型请求、工具调用和耗时。警告与错误不受此开关影响，始终写入 run 日志；不要用全局 LangChain debug 或 `print()` 输出运行诊断。
- 最终报告默认追加由代码生成的“附：报告修订记录”表格（`roles.report_generator.args.include_adjustment_log` 默认 `true`，不写入默认配置，可用 `--set` 或自定义配置关闭）。表格只列修订方式、角色、对象、原内容、修订后内容和原因；内容来自 PM 章节补丁/字面替换与各角色 `manual_adjustments`，不调用 LLM。同一角色/字段的连续人工修订按净变更合并为一行（后一条 `old` 等于前一条 `new` 时合并，并标注合并次数），未改变展示值或最终回到原值的修订不列出；完整步骤仍保留在角色输出的 `manual_adjustments` 中。附录用 `<!-- adjustment-log:start/end -->` 隔离，`validate_report()` 与 `citation_review_notes()` 先剥离附录，`report_numeric_scale` 只校验正文；同时写 `report/adjustment_log.md`，并在 `report_review.json` 记录 `adjustment_log.included/count/path/body_sha256/full_sha256`。
- Market Analyst 的详细执行日志由 `roles.market_analyst.args.verbose` 控制，默认 `false`；启用后记录模型请求、工具名/参数和耗时。警告与错误始终记录，不受 verbose 开关影响。
- PM 审核与 Reporter 草稿中通过校验的引用都要写入 manifest 的 citations；先按 evidence ID 校验，再按 `(evidence_id, section)` 去重。引用识别兼容 `[ev-0001]`、`（ev-0001）`、`(ev-0001)`、`【ev-0001】` 和裸 `ev-0001` 形式；`ev-XXXX`、`ev-NNNN`、`ev-000X` 等模板占位符不报硬错误，但写入 `validation.manual_review` 供人工复核。

## 12. RoleRunner / RoleOutput 合同

- 角色统一通过同步 `analyze(AnalystContext) -> RoleOutput` 执行。分析师可在此方法内部使用 LangChain 或同步 LangGraph 子流程；Team/RoleRunner 只负责传入上下文并缓存标准输出，不依赖子流程节点。异步 `ainvoke` 暂不属于现有合同。
- Reporter、`market_analyst`、其他 Analyst 与 PM 审核均使用 YAML/Jinja2 模板拆分 system/user 消息，再通过 LangChain `ChatPromptTemplate` 构造消息；Market Analyst 的参考配置为 `templates/analysts/market_spec.yaml`，PM 审核的参考配置为 `templates/review/pm_review_spec.yaml`。它们用同步、有界的工具调用循环按需读取当前 run 的证据，不在分析时调用 Provider。Reporter 的全部分析师输出由 `_prompt_context` 直接注入初始提示词，工具只用于补充原始证据，不依赖模型逐个抓取分析师输出。
- PM 审核复用 `LangChainAnalystMixin` 的有界工具循环和一次格式修复，但审核产物是 `verdict + issues + section_patches` 等审核字段，不是分析师结论；最终报告由 `finalize_report()` 应用补丁后落盘。
- 单阶段 Analyst 不因采用 LangChain 就额外引入 LangGraph；仅当角色确有多步分支/辩论流程时才实现内部同步图。工具轮次必须由提示配置或代码明确设上限；耗尽后执行无工具的最终综合，工具错误应记录并明确反馈，未知工具/越界证据访问必须失败或返回明确错误。
- 若 Analyst 的最终结构化输出无法解析，最多执行一次 YAML/Jinja 配置的无工具格式修复；仍不符合合同必须显式失败，不得用空字段或默认结论伪装成功。
- Analyst 的 YAML/Jinja 模板应同时作为 RoleRunner 校验和持久化的 `role.template`，`analyze()` 使用同一份渲染配置生成实际消息；不得在 Python 中维护另一套提示正文。配置至少拆分 system/user，并对工具轮次等运行边界进行校验。
- `tradingagents/run/role_runner.py` 负责角色插件实例化与配置、模型层级选择、提示词校验/持久化、上下文注入、run-local 缓存和输出落盘。新增角色执行入口优先复用 `RoleRunner`，避免在 Orchestrator 中复制执行闭包。
- 分析师输出在 narrative 之外应提供 `data_refs`：每条包含 `ref_id`、`metric`、`value`、`unit`、`period`、`basis`、`evidence_ids`，并尽量提供 `quote` 或 `source_path`；派生指标提供 `formula` 和 `inputs`。`quote` 支持映射条目写法（如 `values["2026-12-08"]: 51.19`），校验器会解析路径并核对键和值，不能只靠文本包含匹配。验证器不要求也不写入默认 `kind` 字段；通过 `formula`/`inputs`/quote 计算标记自动区分直接引用与派生计算。
- `validate_data_refs()` 是单一入口流水线：绑定检查（`unknown_evidence`/`evidence_unavailable`）→ 情景假设 `partial` → 派生（`parse_derived_spec`/`evaluate_derived_ref`，递归求值与环检测，失败 `derived_unverified` + `reason_code`/`suggestion_adjustment`）→ 直接引用（`quote` 逐字/映射 → `source_path` 含字符串字段检索 → 证据全文兜底 `partial` → 近似/阈值锚点 → 跨维度/10x/精度/方向拒绝）。`source_path` 恢复仅限当前读取视图内按 period + 字段/basis + 值唯一确认，降级 `partial + source_path_recovered`；原路径指向语义冲突字段（同比 vs 环比、归母 vs 合并、当月 vs 累计）仍拒绝，不做模糊全文恢复。
- 直接引用按基础单位比较但不查全局注册表：同值同单位字面一致即接受（含 `万手`/`手` 等未注册量词与字符串字段内数值）；已注册同维度单位（`17.3 亿元` 与 `1,730,000,000 RMB` 等价、`ratio↔%`、`成↔%`）可等价换算判 `verified`；未知单位只认字面，不做跨单位换算；`units.yaml` 仅用于等价换算与派生量纲（v1.0 冻结）。`3007372026年`、`30073711月` 等 ticker+日期拼接串不参与数值扫描和 closest_matches。近似/阈值/量级锚点（“超千万元”“近千万”“近52万手”“近九成”“千万级”）取锚点值并标 `partial + warn_approximate_claim`/`threshold_claims`，不阻断；改写成无依据精确值（89.3%、52.3 万手）判 `precision_unverified` 拒绝。负号可由“跌/下跌/减少”等方向词推断并记 `sign_inferred` warning；与原文方向相反拒绝。明确 10x/0.1x（`value_scale_mismatch`/`value_scale_ambiguous`）、跨维度（`unit_dimension_mismatch`）、路径/口径冲突（`source_path_mismatch`/`basis_mismatch`）仍阻断。`RoleRunner` 通过 `tradingagents/evidence/data_refs.py` 做确定性校验，结果写入 `fields["data_ref_validation"]`（`verified` / `partial` / `rejected` / `missing`，以及人工确认豁免列表 `exempted`）。缓存角色输出在 resume 时会重新执行 data_refs 校验，且统一按新规则严格校验（不做旧版宽松兼容）。
- 人工修正通过 `tradingagents adjust` 追加 `manual_adjustments`，不覆盖原始输出；修正必须重新通过证据校验，默认拒绝未验证值，只有 `--allow-unverified` 才保存为 `manual_override`。修正后删除下游 `outputs/<role>.json` 缓存，强制后续角色重跑，避免继续使用旧结论。`adjust` 同时支持 `narrative` / `research_conclusion` / `bull_case` / `bear_case` / `risk_assessment` 等文本字段的修正，并重新执行 data_refs 校验；支持 `--file` 批量 JSON 修正，每条记录写入 `source`（`cli` / `file`）、`source_file` 和 `confirmed`。`manual_review` 项只有 `confirmed: true` 且补充具体 `field`/`new_value`/`reason` 后才会被 `adjust --file` 执行；需要同时改数值和单位时可在同一条修正里提供 `new_unit`（例如 `value: 17.3` + `new_unit: 亿元`）。
- 逐项人工确认豁免（V-005）：`adjust --file` 的 `manual_review` / `adjustments` 条目若要对单条 `data_refs` 拒绝项做人工豁免，必须同时设置 `confirmed: true` 与 `allow_unverified: true`（只写 `allow_unverified` 显式报错）；CLI 单项 `--allow-unverified` 视为对该条 ref 的显式确认。豁免记录保存 `allow_unverified`、规范化完整快照 `ref_after` 和原始拒绝 `original_rejection`；`validate_output_data_refs` 仅对 `status=manual_override`、`allow_unverified` 与 `confirmed` 均为真、且当前 ref 与 `ref_after` 完全一致的记录生效，任何后续字段修改都会使豁免失效、需重新确认；旧的无快照 `manual_override` 记录不自动豁免。`unknown_evidence` 不可豁免（必须修正 `evidence_ids`），其余 `data_refs` 失败类型可人工确认豁免；豁免项从 `rejected` 移入 `exempted`，角色状态为 `partial`（不冒充 `verified`）、`downstream_allowed=true`，仅作用于 `data_refs`，不影响其他 `rule_validation` 规则、PM 审核或 finalize 校验。`--suggest-corrections` 生成的 `manual_review` 默认 `allow_unverified: false`；`validation` 文本/JSON 展示 `exempted` 明细；报告修订附录对 `manual_override` 即使 `old == new` 也列为“人工确认豁免”并带原拒绝类型与人工理由。
- `data_ref_validation.downstream_allowed=false` 时，`RoleRunner` 在运行非基础分析师角色前必须阻断并明确提示；修复上游事实或叙述后重新校验，才能继续下游。
- `data_ref_validation.rejected` 必须包含 `failure_kind`、`reason_code`、`report`、`closest_matches`、`suggestion`，必要时包含 `suggestion_adjustment`；日志按角色分组，直接显示报告值、证据值、quote 和修正建议。`tradingagents validation --run-id <run_id>` 汇总本次 run 的 data_refs/规则校验，并读取最新（或 `--attempt` 指定）报告审核 attempt，输出报告阶段校验结果与 `report_fixes`；`--suggest-corrections <path>` 生成 `adjustments` + `manual_review` + `report_fixes` 建议文件，供用户判断后交给 `tradingagents adjust --file`。规则级文本错误（如 `narrative_amount_scale`）在 `adjustments` 中以 `field` + `old_text` + `new_value` 出现；启发式规则候选（`details.requires_confirmation=true`，例如 `narrative_amount_scale`）只写入 `manual_review`，必须由用户确认后才可应用；阈值引用若数值等于解析出的边界会被标记 `partial`，不生成删除建议。`report_fixes` 复用 PM `literal_replacements` schema（`scope` / `old` / `new` / `expected_occurrences` / `evidence_ids`），`report_numeric_scale` 等报告规则通过 `details` 提供上述字段。`manual_review` 项必须包含 `required_fields`、`recommended_field`、`alternative_fields` 和空白的 `field`/`new_value`/`reason`；`recommended_field` 只是修正方向提示，不能替代用户填写具体值。排查 raw 证据、failure_kind 和 adjust/resume 的完整流程见 `docs/validation-guide.zh-CN.md`。
- 校验不通过时当前 run 必须停止，不能带 rejected 数据继续下游；推荐流程是 `validation` 查看原因 -> 用户检查/修改建议 -> `adjust` 修正 -> `--resume` 从受影响角色之后继续。`adjust` 后下游缓存失效，原始角色输出只追加 `manual_adjustments`，不覆盖。
- 同一 run 目录使用进程锁 `.run.lock` 保护：`run` / `run --resume` 启动时获取，`adjust` 获取失败时拒绝执行并提示先停止运行。锁基于操作系统文件锁，进程退出自动释放；诊断信息写入 `.run.lock.info`。不要在 run 执行期间并发 adjust。
- 项目级 skills 在 `run --resume` 前必须运行 `skills/run-audit/scripts/assess_resume.py`；`resume_allowed=false` 时不得续跑。必需证据无法获取（例如 HK/Yahoo 数据缺口）时报告缺失类型并停止，不得循环 resume。skills 不得设置 `TRADINGAGENTS_VALIDATION_BLOCKING=0`、修改 `.env` 或用 validation-only 绕过校验门禁。
- 确定性校验统一通过 `tradingagents/validation/` 规则框架执行。规则可放在 `config/validation_rules/` 或 `plugins/validation_rules/`，支持 YAML 和 Python；每条规则必须声明 `id`、`enabled`、`stage`、`roles`、`severity`、`blocking`，执行顺序为 `priority` 升序、同优先级按 `rule_id` 字母序。规则冲突暂不自动消解，由规则作用域、开关和 severity 逐案处理。内置 `data_refs` 是第一个基础规则；`news_fund_flow_scale`、`profit_attribution`、`period_label`、`narrative_amount_scale`、`report_numeric_scale` 作为预置外部规则放在 `config/validation_rules/`。`narrative_amount_scale` 以 warning 形式提示 Research/Risk/价格结构等下游分析文本中疑似 10x 的亿元金额（扁平数字索引只能给出候选值，`requires_confirmation=true`，不阻断也不自动改写）；`report_numeric_scale` 在 `finalize_report` 的 `report_final` 阶段运行，已支持单位归一（`元/万元/亿元/亿`、`billion/million CNY`）与同角色同 metric 多日 refs 聚合 10x 检查。校验结果写入 `fields["rule_validation"]` 并参与下游阻断。
- 本地调试新分析能力时可用 `TRADINGAGENTS_VALIDATION_BLOCKING=0`（环境变量或 `.env`）进入"仅校验不拦截"模式：规则照常执行并记录 issues，`issue.blocking` 强制为 false、`status` 降级为 warning、`data_ref_validation.downstream_allowed` 强制为 true。该开关同时作用于 PM 审核的 `unresolved high-severity`、`impact=analysis` 门禁，以及 `finalize_report()` 的最终校验错误（引用、章节、禁用词、披露项、字面替换未生效）：问题写入 `report_review.json` 的 `validation.suppressed` / `validation.suppressed_errors`、`validation.after` 保留原始错误，`warnings` 与 `run.log` 记录 warning，但不再阻止定稿。默认必须保持拦截开启，不得写入默认配置或把它当作绕过质量校验的常规手段。说明见 `docs/validation-guide.zh-CN.md` §10.1。
- 已经通过 logging 写入 `run.log` 后继续抛出的异常，应在抛出前调用 `tradingagents.logging.mark_error_logged()` 标记；`run` 子命令只对未标记异常补充终端错误输出，避免同一个错误在终端重复打印。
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
- 有界工具循环进入模型前必须先做确定性上下文处理：工具结果超过 `max_tool_output_tokens`（默认 30000）时截断并提示改用 `get_evidence_fields`；历史消息用 `langchain_core.messages.trim_messages` 按 token 裁剪。不得默认用 LLM 摘要改写证据内容。
- `models.provider_args.<provider>.tpm` 可选，属于 provider 级配置；配置后 LLM 包装层按估算输入 token 做进程内 TPM 窗口，未配置时只做 RPM 限流。TPM 只是近似控制，不能替代服务端配额。
- provider 仍返回上下文超限时，预算减半后有限重试（`max_context_retries`，默认 3），不能第一次 400 就直接终止角色。只有实际发生截断、历史裁剪或重试时，才把事件写入角色输出 `fields["context_budget"]`；正常请求不记录审计事件。
- 输出被 `max_tokens` 截断时保持显式失败，不自动续写；长报告后续按章节生成，预案见 `docs/long-report-contingency.zh-CN.md`。
- PM 的 `max_parallel` 只限制角色并发，不绕过 LLM RPM limiter；并发 LLM 请求仍按 provider 的限流间隔排队。共享 API key、TPM 或 provider 侧并发上限仍可能触发 429，需保守配置 `max_parallel` / `rpm` 并依赖有界重试。

## 14. Agent 工作与计划管理

### 复杂任务主动维护计划

- 对涉及多文件/多阶段实现、架构调整或需要连续沟通决策的任务，Agent 应主动创建或更新 `.planning/plan.md`，不必等待用户单独要求“写计划”。仓库根目录的 `plan.md` 只是指向该文件的指针，不写入计划内容。简单问答、单点小修和纯检索任务不强制创建计划。
- 开始前检查现有 `.planning/plan.md` 和工作区状态；若已有计划仍对应当前工作，应在原计划上持续更新。不得覆盖其他仍在进行的任务计划；确需并行时使用有清晰主题的独立计划文件，并注明与主计划的关系。
- 计划应简洁记录问题与目标、范围/排除项、已确认的决策和假设、分阶段工作项、验收/验证标准及当前状态；不写时间估算，也不把尚未确认的猜测写成用户决策。
- 在讨论和实施过程中，遇到用户澄清、范围变化、重要发现或实现方案调整时，及时同步更新计划；已完成项、验证结果、剩余工作和阻塞原因也应准确反映。继续工作前重读计划，避免按过期方案实施。
- 计划用于协作和交接，不构成额外审批门槛：用户已明确要求实现时，可在形成并记录可执行方案后继续；只有关键行为选择仍有实质歧义时才先向用户确认。
- `.planning/plan.md`、`.planning/plan-*.md` 是本地任务工作稿，由 `.planning/` 内的独立仓库管理，**不进入主仓库**；仓库根目录的 `plan.md` 只是指向它的指针文件（同样被主仓库忽略）。需要长期共享的决策应整理到本文件、`docs/`、Issue 或 PR。只有明确需要团队共同维护的路线图才提交计划文档。
- `.planning/` 是嵌套在项目目录内的**独立 Git 仓库**，只管理本地工作稿（`plan.md`、按任务隔离的子计划、问题登记和快照），主仓库通过 `.gitignore` 忽略。它记录过程，主仓库记录结论；定稿内容仍须上浮到本文件或 `docs/`。
- 禁止在主仓库使用 `git add -f` 提交 `.planning/`、`plan*.md` 或其他本地工作稿，这是唯一会把草稿写入发布历史的路径。发版前必须用 `git ls-files | Select-String '(^|/)plan[^/]*\.md$|^\.planning/'` 确认输出为空，并把 `.planning` 远端限定为私有仓库。

### 实施与交接

- 开发与测试使用独立对话/session（可由主 session 创建子 session 承担其中一侧）；实现 session 负责代码、配置、模板、定向测试和 `[PROGRAM_FIXED]`，测试 session 负责真实 run、验证报告与 bug YAML，并通过 `session-bridge` 交接（协议见 `docs/test-reports/README.md` 与 `skills/session-bridge/SKILL.md`）；主对话保留决策、协调和用户沟通。
- 修改前阅读本规范及相关代码，检查 `git status`；保留用户已有的工作区改动，不回滚或覆盖无关内容。
- 采用与请求匹配的最小改动，复用现有架构；运行覆盖改动的定向测试或检查。无法验证时明确说明限制，不得把未验证的工作表述为已通过。
- **Commit 规范**：提交信息**必须用英文**，遵循 Conventional Commits（`type(scope): subject`），`type` 取值见「Git 提交规范」；不在 build/自动化模式下自动提交，所有提交需经用户确认。
- **不自动提交**：Agent 在 build/代码模式下完成修改后，**禁止自动执行 git commit**；必须等待用户明确要求才提交。
- 最终交接简洁列出主要改动、验证结果和未完成/阻塞项；计划文件需与实际实现状态一致。

## 15. 发版说明规范

### 文件与命名

- 发版说明统一放在 `docs/release-notes/`，版本号以 Git tag 为准。
- 双份为准源：`<version>.md`（英文）与 `<version>.zh-CN.md`（中文）；预览版用 `<version>-preview[.N]`，正式版使用不带后缀的 `<version>`，两者可并存且互不覆盖。
- 版本累积后维护 `docs/release-notes/README.md` 作为版本索引（版本号、发布日期、预览/正式、两份文件链接）。

### 双语一致性（强制）

| 规则 | 说明 |
|------|------|
| 章节对应 | 中英文的标题层级、编号（Highlights / New Features 1..N / Migration Guide / Stats 等）必须一一对应 |
| 不译内容 | 命令、CLI 参数、配置键、文件路径、evidence ID、角色 ID、数字与统计口径一律保留原样 |
| Stats 对齐 | 提交数、文件数、增删行数、模块数、命令数在两版中必须完全一致 |
| 状态声明 | 预览版必须显式标注 preview / pre-release 及不建议生产使用；正式版标注正式发布 |
| 导航 | 英文版顶部提供中文导航链接（仓库内写 `**中文版**：[…](https://github.com/<owner>/<repo>/blob/main/docs/release-notes/<version>.zh-CN.md)` 绝对链接；GitHub Release body 中相对链接无法解析，必须使用绝对 URL）；中文版可选提供反向链接 |

### 内容结构

按以下顺序组织，缺项应说明原因而非删除：

1. 标题 + 状态 + 对比基线 + 变更规模
2. 🎯 Highlights（领域/摘要表格）
3. ✨ New Features（按能力编号，含角色变化表格）
4. 🔧 Improvements & Fixes（类型/说明表格）
5. 📦 Dependency Changes（无变化时明确写"无新增依赖"）
6. 🔄 Migration Guide（含破坏性变更与配置迁移步骤）
7. 📊 Stats（提交数、文件数、增删行数、新增模块与命令）
8. 🧪 Verified（仅写实际执行过的检查；未跑 E2E 必须显式标注）
9. ⚠️ Known Limitations（与 roadmap 的延后项对齐）

### 发布流程

- 顺序固定为：**文件落盘 → 人工预览确认 → 打 tag → 建 Release**；不得先发 Release 再补文件。
- Release body 直接使用英文全文，顶部保留中文导航；Release body 内所有链接（中文导航、证据/文档引用）必须使用 `https://github.com/<owner>/<repo>/blob/main/...` 绝对 URL（GitHub Release 页面无法解析相对路径）；仓库不可公开访问时，改为 `<details>` 折叠中文全文，内容必须与 `.zh-CN.md` 完全一致。
- 预览版：tag 带 `-preview` 后缀，创建 Release 时必须加 `--prerelease`，避免占用 `Latest`；正式版不得复用预览版 tag。
- 建议先 `gh release create <tag> --draft [--prerelease] --notes-file <file>` 检查排版，确认后再 `gh release edit <tag> --draft=false`。
- 未安装 `gh` 或需要脚本化时，可通过 GitHub API 创建 Release；同一 tag 只能有一个 Release，禁止用新 Release 覆盖历史说明。

---

> **更新规则**：修改架构模式、i18n 用法、目录结构、**模板规范、Evidence Schema、PM/Reporter 调度边界、角色执行合同、LLM 限流重试、发版说明规范或 Agent 协作规范**时，**必须同步更新本文档**。
