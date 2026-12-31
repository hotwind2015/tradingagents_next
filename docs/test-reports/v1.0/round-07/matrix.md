# v1.0 Round 07 测试矩阵（run.log warning/日志文案 i18n 复查 followup2）

> 状态图例：`pending` / `running` / `passed` / `failed` / `blocked`。

| ID | Type | Scope | Status | Bugs | Evidence |
|---|---|---|---|---|---|
| R07-V1 | diff 审阅 | 9 文件 / 2302cf3 | passed | - | 仅文案来源迁移，机器契约/逻辑/门禁/格式不变；契约串跳过符合文档 |
| R07-V2 | i18n 一致性 + 只增 key | zh/en 709 key | passed | - | 709/709、291 源码引用、调用点占位符 0 缺口、669→709 removed=0 value_changed=0 |
| R07-V3 | py_compile + pytest | 6 py + 目标套件 | passed | - | py_compile exit 0；254 passed；tests/ 未入库 |
| R07-V4 | 双语离线日志/CLI 抽查 | zh-CN / en-US | passed | - | 真实代码路径渲染 + 6 条 legacy 英文逐字一致 + CLI rc 一致 + 无 raw key |
| R07-V5 | Round 06 不回退 | 豁免行/产物 | passed | - | adjustment_log.py 未改；12 passed；旧/新 run 产物 SHA 匹配 |

## 进度

- V1–V5：5 / 5 passed
- bug：0 open / 0 fixed-needed
- 改动文件：恰 9 个（未 commit/push/tag）

## 执行日志

- V1（通过）：`git diff 2302cf3` 9 文件审阅；`failure_kind`、JSON 字段、`closest_matches`、
  `suggestion_adjustment`、校验分支、默认阻断、异常类型、退出码、数据格式全部不变；
  en-US 与原英文逐字一致；`report/validation.py` 契约串保持英文原样且文件未改，符合
  `docs/i18n-output-audit.zh-CN.md` §8.1 说明。
- V2（通过）：`i18n_audit.py`：zh/en 各 709 叶子 key，0 缺失/非字符串/占位符不匹配；
  291 源码 `.t()` 引用全存在；6 改动 py 调用点占位符 0 缺口；669→709 只增不改
  （removed=0 / value_changed=0）。
- V3（通过）：`py_compile` 6 文件 exit 0；pytest 254 passed in 19.25s；`tests/` 经
  `.gitignore:225` 忽略、`git ls-files tests/` = 0，本地断言调整未入库。
- V4（通过）：`offline_spotcheck.py` 真实代码路径（data_refs/canonical/stocktwits/
  日志模板）+ CLI 双语子进程；zh 无硬编码英文句子、无 raw key；en 6 条 legacy 英文逐字
  保留；stocktwits 失败返回 `[]`；CLI help rc=0 / missing rc=1，退出码一致。
- V5（通过）：豁免行展示代码未改且 12 passed；旧 run 6 文件 SHA 全匹配；新 run 报告
  LF 归一化 sha 与 `full_sha256` 一致，attempt 2 approved / validation.after=[]。
