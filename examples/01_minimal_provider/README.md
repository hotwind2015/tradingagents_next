# 01 Minimal Provider

展示最小的 `DataProvider` 插件：只实现 `provider_id`、`provides` 和 `fetch()`，返回一条确定性的 `news_raw` 证据。

## 文件

```text
01_minimal_provider/
  providers/static_news.py   # provider 实现
  smoke.py                   # 离线 smoke 测试
```

## 运行

在项目根目录：

```bash
python examples/01_minimal_provider/smoke.py
```

预期输出：

```text
ok: static_news provider returned 1 canonical news record
provider_id=static_news provides=['news_raw']
```

## 如何接入完整 run

在配置的 `data.provider_chain` 中使用：

```yaml
data:
  provider_chain:
    news_raw: ["static_news"]
```

然后用 `--plugin-dir examples/01_minimal_provider` 启动 run：

```bash
tradingagents run --ticker DEMO \
  --config <your-config.yaml> \
  --plugin-dir examples/01_minimal_provider
```

完整可运行的 role + provider 组合见 `02_custom_role`。

## 约定

- `provides` 只声明本 provider 真正产出的 evidence type
- `raw_payload` 必须可 JSON 序列化
- `news_raw` 使用 canonical 结构：`schema_version`、`symbol`、`articles`
- 示例数据仅用于演示，不代表真实市场信息
