# 常用配置参考

> 面向使用者的运行时配置说明。插件/provider/role/validation rule 的扩展字段见 [`plugin-development.zh-CN.md`](plugin-development.zh-CN.md)。

## 1. 配置文件与加载顺序

默认配置：

- 美股：`config/default.yaml`
- A 股：`config/default_cn.yaml`

加载顺序：

```text
config/default.yaml
  -> --config 指定的用户 YAML（覆盖同名项）
  -> --set KEY=VALUE / --lang 命令行覆盖
```

`config/default_cn.yaml` 本身是在 `default.yaml` 基础上覆盖 A 股数据源和角色证据范围。

```bash
tradingagents run --ticker AAPL --config ./my.yaml --set models.deep.model=gpt-4o
```

## 2. 模型配置

```yaml
models:
  provider: openai
  quick:
    provider: openai
    model: gpt-4o-mini
    temperature: 0.1
    max_tokens: 2000
    api_key_env: OPENAI_API_KEY
  deep:
    provider: openai
    model: gpt-4o
    temperature: 0.2
    max_tokens: 8000
    api_key_env: OPENAI_API_KEY
  provider_args:
    openai:
      rpm: 30
      # tpm: 200000
```

说明：

- `quick` 用于分析师、辩论方等轻量调用
- `deep` 用于研究裁决、Risk judge、Reporter 等重调用
- 报告生成对数字和引用稳定性要求高，`deep` 建议使用旗舰或次旗舰通用模型
- 测试观察：NVIDIA `nemotron-3-ultra-550b-a55b` 出现过数值放大、单位/期间偏差和引用简写，建议仅用于轻量档位或换用更强模型
- `api_key_env` 指定读取哪个环境变量；不写时按 provider 标准变量读取
- `rpm` 是进程内请求限流；`tpm` 是 provider 级 token 限流（可选）
- 兼容 OpenAI 的端点通过 `base_url` 配置

## 3. 数据源配置

```yaml
data:
  provider_chain:
    market_raw_kline: ["yfinance_kline"]
    market_verified_snapshot: ["yfinance_snapshot"]
    market_indicators: ["yfinance_kline"]
    news_raw: ["yfinance_news"]
    global_news_raw: ["yfinance_news"]
    macro_raw: ["fred_macro"]
    fundamentals_raw: ["yfinance_fundamentals"]
    financials_raw: ["yfinance_fundamentals"]
    insider_raw: ["yfinance_fundamentals"]
    sentiment_social_stocktwits: ["stocktwits_social"]
    sentiment_social_reddit: ["reddit_social"]
```

A 股配置把上述来源替换为 AKShare，并移除社交情绪类型。

`provider_args` 用于 provider 级参数，例如：

```yaml
data:
  provider_args:
    akshare_kline:
      look_back_days: 365
      adjust: "qfq"
      sources: ["sina", "tx", "em"]
      snapshot_sources: ["sina", "em"]
      enrich_valuation: true
      enrich_company_info: true
    akshare_news:
      article_limit: 20
      global_lookback_days: 7
```

## 4. 输出语言

```yaml
output:
  lang: "zh-CN"   # 或 en-US
```

也可以命令行覆盖：

```bash
tradingagents run --ticker AAPL --lang en-US
```

## 5. 分析师编排

```yaml
roles:
  project_manager:
    args:
      orchestration:
        analyst_mode: sequential   # sequential | parallel | auto
        max_parallel: 4
        respect_dependencies: true
```

- `sequential`：按拓扑顺序逐个执行，默认
- `auto`：按依赖层级分批，同层并行
- `parallel`：按 ready 集合动态调度

运行前可以只读查看：

```bash
tradingagents plan --config config/default.yaml
```

## 6. 辩论配置

Research Manager：

```yaml
roles:
  research_manager:
    args:
      debate:
        max_rounds: 2
        history_mode: last_round
        max_history_chars: 8000
        history_earlier_turn_chars: 1200
        max_key_points: 10
        max_evidence_per_claim: 3
        max_citations_per_turn: 24
```

- `max_rounds` 支持 1–3，默认 2
- `history_mode` 默认 `last_round`，可选 `full`

Risk Manager 固定单轮，不扩展 `max_rounds`。

## 7. 证据访问范围

```yaml
roles:
  risk_manager:
    args:
      evidence_access:
        mode: upstream_transitive
        max_reads: 10
        lineage_depth: 1
```

支持：`none`、`own`、`upstream_direct`、`upstream_transitive`、`all`。

下游角色以上游分析为主，原始证据只用于核验。

## 8. 校验模式

默认核心事实阻断。仅本地调试时可设置：

```dotenv
TRADINGAGENTS_VALIDATION_BLOCKING=0
```

该模式会记录 warning 但不阻断下游和定稿。正式使用和 v1.0 默认必须保持拦截开启。

## 9. 报告

报告模板与 preset 由 `roles.report_generator` 配置决定，默认：

```yaml
roles:
  report_generator:
    template: "report/default/report_spec.yaml"
    args:
      preset: "default"
```

报告产物在 `runs/<run_id>/report/`，审核历史在 `report/attempts/`。

最终报告默认在末尾追加“附：报告修订记录”表格，列出系统/人工修订的对象、原内容、修订后内容和原因。该开关属于 Reporter 参数，默认 `true`，默认配置文件中不写出；需要关闭时用命令行或自定义配置覆盖：

```bash
tradingagents run --ticker AAPL \
  --set roles.report_generator.args.include_adjustment_log=false
```

```yaml
roles:
  report_generator:
    args:
      include_adjustment_log: false
```

关闭后不追加附录，也不生成 `report/adjustment_log.md`。修改该开关后，已有 run 需要重新生成报告（新 run，或清理 PM/Reporter 缓存后 resume）才会生效。

## 10. 环境变量

推荐从项目根目录的 `.env.example` 复制：

```bash
cp .env.example .env       # macOS/Linux
Copy-Item .env.example .env # Windows PowerShell
```

常用变量：

```dotenv
TRADINGAGENTS_LLM_API_KEY=
TRADINGAGENTS_LLM_MODEL=
TRADINGAGENTS_LLM_BASE_URL=
TRADINGAGENTS_FRED_API_KEY=
TRADINGAGENTS_ALPHAVANTAGE_API_KEY=
TRADINGAGENTS_LANG=zh-CN
TRADINGAGENTS_LOG_LEVEL=INFO
# TRADINGAGENTS_VALIDATION_BLOCKING=0   # 仅调试
```

其他 provider 使用标准变量或配置中的 `api_key_env`。`.env.example` 只保留空值；不要把真实密钥提交到版本库。
