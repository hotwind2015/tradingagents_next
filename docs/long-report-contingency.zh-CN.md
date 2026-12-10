# 长报告输出限制预案（备案）

> 状态：**未实现，仅备案**。当前版本遇到输出截断仍显式失败。
> 更新时间：2026-12-09

## 1. 当前行为

Reporter 和各个 LLM 角色都使用 `max_tokens` 控制单次输出。若 provider 返回：

```text
finish_reason = length
```

平台会立即抛出明确错误，例如：

```text
response was truncated by max_tokens; increase max_tokens or reduce the prompt/response size
```

不会自动续写，也不会把截断内容当成完整报告继续审核。这样可以避免：

- 报告在句子或章节中间被截断却未被发现；
- 自动续写重复上一段内容；
- 续写时丢失证据引用或破坏 JSON 结构；
- PM 审核基于不完整草稿给出错误结论。

## 2. 为什么会遇到

长报告、更多分析师输出、更多证据引用和更严格的章节要求都会增加输出 token。单纯调大 `max_tokens` 只能推迟问题，不能根治，而且不同 provider 对单次输出有硬上限。

`stream()` / `astream()` 只改变接收方式，不会突破 `max_tokens`。流式接收适合展示进度和降低感知延迟，但不能替代输出长度控制。

## 3. 后续可选方案

### 方案 A：按章节生成（首选）

利用 Reporter preset 的 `required_sections` 或 `sections`，把报告拆成多个独立请求：

```text
section 1 prompt -> draft section 1 -> validate
section 2 prompt -> draft section 2 -> validate
...
platform assembles sections -> PM review -> final validation
```

要求：

- 每个章节有独立的 token 预算和证据范围；
- 章节之间共享必要的前文摘要，但不复制全文；
- 引用按章节校验，最终统一去重；
- 平台负责确定性拼接，模型不负责拼装全文；
- 某章失败时可以只重跑该章。

这是最符合当前“证据链 + 确定性校验 + PM 审核”架构的方案，优先考虑。

### 方案 B：显式续写（仅在必要时）

对纯文本报告，可以在 `finish_reason=length` 后发起一次“从最后一个完整句子继续”的请求：

- 只适用于非 JSON、非结构化输出；
- 必须携带最后一段完整文本作为上下文；
- 平台检测重复前缀并去重；
- 续写次数有上限；
- 续写后仍要重新执行引用和结构校验。

不建议用于结构化 JSON 输出，也不建议默认开启。

### 方案 C：流式接收

使用 `stream()` / `astream()`：

- 改善长输出的进度展示；
- 提前发现空输出或明显异常；
- 不能提高 `max_tokens`；
- 不能替代章节拆分。

## 4. 触发条件与决策标准

出现以下情况时再启动实现：

1. 多个 run 因 `finish_reason=length` 失败；
2. 单章报告在合理 `max_tokens` 下仍持续超限；
3. 报告章节数量增加，单次请求已不适合承载全文；
4. 需要按章节展示、重试或人工修正。

实现前应先补充：

- Reporter preset 的章节级 token 预算；
- 章节级引用与披露校验；
- 章节拼接后的最终一致性校验；
- 失败章节的缓存与 resume 行为。

## 5. 当前建议

- 保持显式失败，不自动续写；
- 优先通过减少无关证据、按需读取字段、控制章节长度来降低输出；
- 当报告确实需要更长时，再按方案 A 实现章节生成。
