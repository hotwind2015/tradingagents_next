# 用户指南

> 面向使用 TradingAgents Next 做股票研究分析的用户。  
> 本文不涉及插件开发；扩展 provider、role 或 validation rule 请阅读 [`plugin-development.zh-CN.md`](plugin-development.zh-CN.md)。

## 1. 这个工具做什么

TradingAgents Next 读取行情、新闻、财务和宏观证据，运行一组分析角色，生成一份带证据引用的研究报告。

它会：

- 采集并保存证据
- 运行市场、情绪、新闻、基本面分析
- 运行多空研究和风险辩论
- 生成报告草稿，由项目经理审核并定稿
- 保存证据、角色输出、审核记录和最终报告

它不会：

- 执行交易
- 提供保证收益的结论
- 替代你自己的投资判断

报告中的方向、情景和价格区间只作为研究参考，不构成投资建议。

## 2. 安装

要求 Python 3.11+。`pyproject.toml` 同时支持 `uv` 和 `pip`，项目没有 `requirements.txt`。

使用 `uv`（在项目根目录执行）：

```bash
uv sync
uv run tradingagents run --ticker AAPL
```

使用 `pip`（可编辑安装，仍然兼容）：

```bash
pip install -e .
```

如需 Anthropic 或 Google 模型：

```bash
# uv
uv sync --extra anthropic
uv sync --extra google

# pip
pip install -e ".[anthropic]"
pip install -e ".[google]"
```

使用 uv 时，后文所有 `tradingagents ...` 命令都可以写成 `uv run tradingagents ...`（或先激活 `.venv`）。`uv sync` 可能会在项目根目录生成 `uv.lock`。

## 3. 第一次运行

### 美股

```bash
tradingagents run --ticker AAPL
```

默认使用 `config/default.yaml`，数据来自 yfinance 和 FRED。推荐配合英文报告使用：

```bash
tradingagents run --ticker AAPL --lang en-US
```

### A 股

```bash
tradingagents run --ticker 300432 --config ./config/default_cn.yaml
```

A 股配置使用 AKShare，不需要 FRED，默认生成中文报告（`zh-CN`）。A 股社交情绪数据当前缺失，报告会明确披露。

### 推荐的数据源 + 报告语言组合

| 数据源 | 市场 | 推荐报告语言 | 说明 |
|---|---|---|---|
| AKShare | A 股 | 中文（`zh-CN`，`config/default_cn.yaml` 默认） | 单位、量词和术语与证据原文一致 |
| Yahoo / yfinance + FRED | 美股 | 英文（`--lang en-US`） | 英文报告引用英文证据来源，单位表达稳定 |

不推荐跨语言报告（例如 A 股生成英文报告或美股生成中文报告）：中英文单位、量词和术语转换无法穷举，容易产生表达偏差。若报告沿用证据原文单位，只要证据绑定正确仍可通过事实校验，但可读性和语言一致性会受影响。

### 配置 API Key（推荐使用 `.env`）

项目根目录提供了 `.env.example`。复制一份并填写：

```bash
# macOS / Linux
cp .env.example .env

# Windows PowerShell
Copy-Item .env.example .env
```

然后编辑 `.env`，至少填写：

```dotenv
# OpenAI 或兼容 OpenAI 协议的模型服务
TRADINGAGENTS_LLM_API_KEY=your-api-key
TRADINGAGENTS_LLM_MODEL=gpt-4o-mini

# 可选：使用兼容 OpenAI 的自定义端点
# TRADINGAGENTS_LLM_BASE_URL=https://your-provider.example/v1

# 仅美股默认配置需要 FRED
TRADINGAGENTS_FRED_API_KEY=your-fred-api-key
```

说明：

- 默认配置通过 `TRADINGAGENTS_LLM_API_KEY` / `TRADINGAGENTS_LLM_MODEL` 读取模型配置；这些 `TRADINGAGENTS_LLM_*` 变量只作为 `models.provider` 主 provider（默认 `openai`）的回退配置
- 如果某个档位在 YAML 中指定了其他 provider（如 `deep.provider: deepseek`），需要在该档位配置 `model`，并通过 `api_key_env` 或 provider 标准环境变量（如 `DEEPSEEK_API_KEY`、`ANTHROPIC_API_KEY`、`GOOGLE_API_KEY`）读取 Key
- `.env.example` 只保留空值；不要把包含真实密钥的 `.env` 提交到版本库
- `TRADINGAGENTS_VALIDATION_BLOCKING=0` 只用于本地调试，正式使用不要开启

## 4. 运行产物

```text
runs/<run_id>/
  evidence_manifest.json     # 证据清单
  raw/                       # 原始证据
  prompts/                   # 实际使用的提示词
  outputs/                   # 各角色输出、审核摘要、数据反馈
  report/                    # 报告草稿、审核 attempt、最终报告
  run.log                    # 运行日志
```

最终报告通常在：

```text
runs/<run_id>/report/<ticker>_<preset>_<lang>_<run_id>.md
runs/<run_id>/report/<ticker>_<preset>_<lang>_<run_id>.html
```

最终报告末尾默认包含“附：报告修订记录”表格，汇总 PM 审核修订和 `adjust` 人工修正，列出修订方式、对象、原内容、修订后内容和原因。该附录由代码生成，不参与正文引用/章节校验；同时会写一份 `report/adjustment_log.md`。

如需关闭，可覆盖 Reporter 参数：

```bash
tradingagents run --ticker AAPL \
  --set roles.report_generator.args.include_adjustment_log=false
```

### 关于运行日志中的工具输出截断提示

运行日志中可能出现类似提示：

```text
research_manager_bear 工具 get_evidence_fields 输出从 94563 tokens 截断以适配模型上下文窗口
```

这是平台的有界上下文预算机制：当单次工具结果超过 `max_tool_output_tokens`（默认 `30000` tokens）时，平台会在发给模型前截断并提示模型改用 `get_evidence_fields` 按字段读取。它属于正常保护行为，不是程序错误，也不代表证据丢失或数据被篡改——完整证据仍原样保存在 `runs/<run_id>/raw/`，模型仍可继续读取需要的字段或按字段提取。

如需调整限制，可在配置中设置：

```yaml
models:
  deep:
    max_tool_output_tokens: 40000   # 默认 30000
    max_context_tokens: 900000      # 默认 900000
    max_context_retries: 3          # 默认 3
```

也可以按 provider 设置 `models.provider_args.<provider>.max_tool_output_tokens`（档位配置会覆盖 provider_args）。调高会增加单次请求的 token 消耗，建议结合模型上下文窗口谨慎调整。

## 5. 常用配置

完整配置说明见 [`configuration.zh-CN.md`](configuration.zh-CN.md)。

最常见的调整：

```bash
# 指定配置
tradingagents run --ticker AAPL --config ./config/default.yaml

# 指定输出语言
tradingagents run --ticker AAPL --lang en-US

# 临时覆盖配置
tradingagents run --ticker AAPL --set models.deep.model=gpt-4o

# 指定插件目录
tradingagents run --ticker AAPL --plugin-dir ./my_plugins
```

`--set` 适合临时实验；长期配置请写入自己的 YAML 文件。

### 5.1 模型选择建议

`quick` 档位用于分析师、辩论方等轻量调用；`deep` 档位用于研究裁决、风险裁决和报告生成。报告阶段需要跨多个分析师输出做长上下文汇总并逐条引用证据，建议 `deep` 使用旗舰或次旗舰通用模型，例如 OpenAI GPT-5 系列、Anthropic Claude Sonnet/Opus、Google Gemini Pro、DeepSeek V3/R1、Qwen-Max 等，具体可用型号以你的服务商为准。

报告使用目标输出语言，语言能力也值得考虑：英文报告（`--lang en-US`）建议使用对英文理解和写作能力更强的模型，如 ChatGPT / Claude；中文报告（`--lang zh-CN`，默认）建议使用对中文能力更强的模型，如 Qwen / DeepSeek。请与长上下文、指令遵循和数字稳定性建议结合考虑，没有单一模型在所有语言和 provider 上都最优。默认推荐 A 股（AKShare）+ 中文报告、美股（Yahoo/yfinance）+ 英文报告，不推荐跨语言报告。

测试中观察到 NVIDIA `nemotron-3-ultra-550b-a55b` 在长报告里出现过数值放大（如 17.32 亿 → 173.2 亿）、单位/期间抄写偏差和 `ev-0002/03` 这类引用简写；该观察仅针对本项目的长报告场景，不代表模型在其他任务上的整体表现。平台校验会拦截这些问题，但需要人工修正。若使用该模型或同类模型，建议只放在 `quick` 档位，或出报告后重点核对金额、单位和证据引用；排查和修正流程见 [`validation-guide.zh-CN.md`](validation-guide.zh-CN.md)。

## 6. 分析过程中的人工审核

系统会做两类检查：

1. **角色输出的数据引用校验**：`data_refs` 中的数值、单位、期间、证据 ID 是否成立。
2. **最终报告审核**：引用、必需章节、交易建议措辞、披露项和数字错误。

默认情况下，被拒绝的核心事实会阻断下游；`partial` 会保留 warning，但允许继续。报告的已知限制会写入报告。

`data_refs` 校验分两条路径：

- **直接引用证据数据**：报告值与单位只要能确认与证据内容一致（同值、同语言原文或可确认的等价单位表达）即接受，不再要求单位必须存在于全局单位注册表；跨维度冲突（如把股数写成金额）、可确认的 10x 量级错误和精度造假仍会被拒绝。证据原文是近似/阈值表达（如“近九成”“千万级”“近52万手”“超千万元”）且报告沿用原文时标记 `partial` 并保留 warning，不阻断。
- **派生计算值**（带 `formula` / `inputs` 或计算标记）：由程序严格校验公式、输入引用、量纲/单位换算、计算结果与期间/口径，公式错误、量纲不一致或结果偏差会拒绝并要求修正。

`partial` 的常见来源包括：近似/阈值引用、方向词推断符号（如“下跌 6.38%”）、路径唯一恢复、情景假设、近似输入派生以及人工确认豁免（V-005）。

人工审核是目前相对需要手工处理的环节。典型流程：

```bash
# 1. 看 run 卡在哪
tradingagents status --run-id <run_id>

# 2. 看校验结果
tradingagents validation --run-id <run_id>

# 3. 生成修正建议
tradingagents validation --run-id <run_id> \
  --suggest-corrections runs/<run_id>/suggestions.json

# 4. 检查并修改 suggestions.json（确认 manual_review 项）
# 5. 预览
tradingagents adjust --run-id <run_id> \
  --file runs/<run_id>/suggestions.json --dry-run

# 6. 应用并继续
tradingagents adjust --run-id <run_id> \
  --file runs/<run_id>/suggestions.json
tradingagents run --resume <run_id> --config <原配置>
```

`adjust` 不会覆盖原始输出，而是追加 `manual_adjustments`，并清理下游缓存。

完整的逐步说明、`suggestions.json` 示例、报告定稿失败处理和安全规则见：

- [`manual-review.zh-CN.md`](manual-review.zh-CN.md)：人工审核与修正指南（用户版）
- [`validation-guide.zh-CN.md`](validation-guide.zh-CN.md)：校验内部规则、`failure_kind` / `reason_code` 和 raw 证据排查

## 7. 查看运行状态和恢复

```bash
tradingagents status --run-id <run_id>
tradingagents status --run-id <run_id> --format json
```

输出阶段、完成角色、Reporter、PM 审核、最终报告、审核尝试、最近错误和建议下一步。

`--resume` 会复用已有角色缓存；修改配置后能否安全复用缓存，目前需要你自己确认。修复数据或报告问题后，推荐流程是：

```text
validation -> 检查/修改 suggestions -> adjust -> run --resume
```

## 8. Agent 环境中的 skills

如果你使用 OpenCode 等支持 skills 的 Agent 环境，可以直接使用：

- `@flow-verify`：跑离线流程回归
- `@run-audit`：只读审计一个 run，并判断能否安全 resume
- `@validation-triage`：汇总校验失败并预览修正
- `@derived-value-audit`：审计派生值公式/依赖/narrative 一致性
- `@report-finalize-triage`：诊断最终报告校验错误并生成文本型修正建议
- `@session-bridge`：在测试与实现 session 之间传递结构化问题与修复结果
- `@full-run`：一只标的一键全流程（市场/配置/语言建议 → `run` → 审计与校验 → 确认后修订 → `run --resume` → 最终报告）；默认在需要修订时停下等你确认，`--auto-apply` 只应用无歧义建议

详见 [`skills.zh-CN.md`](skills.zh-CN.md)。

## 9. 已知限制

- A 股社交/股吧情绪数据缺失，Sentiment Analyst 以公司新闻为主
- AKShare 东方财富接口可能限流；快照估值补充可以关闭
- 长报告可能触发模型输出长度限制
- 报告审核暂不自动重写全文；失败后需要人工判断
- 不提供交易执行、组合管理或回测

## 10. 下一步

- 先运行一次美股或 A 股分析，查看 `runs/<run_id>/report/`
- 遇到校验失败，用 `validation` 和 `adjust` 处理
- 需要扩展数据或角色，阅读 [`plugin-development.zh-CN.md`](plugin-development.zh-CN.md)
- 需要了解流程和缓存，阅读 [`flow-architecture.zh-CN.md`](flow-architecture.zh-CN.md)
- 版本变化见[发版说明](release-notes/README.md)
