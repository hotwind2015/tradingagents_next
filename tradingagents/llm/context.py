"""有界 LangChain 工具循环的上下文裁剪与工具结果截断。"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
    trim_messages,
)

from tradingagents.llm.rate_limiter import message_tokens
from tradingagents.utils import get_i18n

logger = logging.getLogger(__name__)

DEFAULT_MAX_CONTEXT_TOKENS = 900_000
DEFAULT_MAX_RESPONSE_TOKENS = 32_000
DEFAULT_MAX_TOOL_OUTPUT_TOKENS = 30_000
DEFAULT_MAX_CONTEXT_RETRIES = 3
MIN_CONTEXT_TOKENS = 16_000
TRUNCATION_NOTICE = "\n\n...[truncated to fit context]...\n\n"
_TOOL_TRUNCATION_HINT = (
    "\n\n[Tool output truncated from {before} tokens to fit the model context "
    "window; use get_evidence_fields with specific fields or evidence IDs for "
    "exact values.{shape}]"
)

_TOKEN_ENCODER = None
_TOKEN_ENCODER_READY = False


def _token_encoder():
    global _TOKEN_ENCODER, _TOKEN_ENCODER_READY
    if not _TOKEN_ENCODER_READY:
        _TOKEN_ENCODER_READY = True
        try:
            import tiktoken

            _TOKEN_ENCODER = tiktoken.get_encoding("cl100k_base")
        except Exception:
            _TOKEN_ENCODER = None
    return _TOKEN_ENCODER


def record_event(audit: dict[str, Any] | None, kind: str, **payload: Any) -> None:
    """只有实际发生截断、裁剪或重试时才写入审计事件。"""
    if audit is None:
        return
    audit.setdefault("events", []).append({"kind": kind, **payload})


def count_tokens(text: str) -> int:
    """估算文本 token 数；tiktoken 不可用时按 4 字符/token 回退。"""
    text = text or ""
    encoder = _token_encoder()
    if encoder is not None:
        try:
            return len(encoder.encode(text))
        except Exception:
            pass
    return max(1, len(text) // 4)


def _truncate_tokens(text: str, max_tokens: int) -> str:
    """保留头尾并插入显式截断标记。"""
    if not text or max_tokens <= 0:
        return "" if text else text
    encoder = _token_encoder()
    if encoder is not None:
        try:
            tokens = encoder.encode(text)
            if len(tokens) <= max_tokens:
                return text
            head = max(1, max_tokens * 2 // 3)
            tail = max(0, max_tokens - head)
            head_text = encoder.decode(tokens[:head])
            tail_text = encoder.decode(tokens[-tail:]) if tail else ""
            return f"{head_text}{TRUNCATION_NOTICE}{tail_text}"
        except Exception:
            pass
    max_chars = max(1, max_tokens * 4)
    if len(text) <= max_chars:
        return text
    head_chars = max(1, max_chars * 2 // 3)
    tail_chars = max(0, max_chars - head_chars)
    return f"{text[:head_chars]}{TRUNCATION_NOTICE}{text[-tail_chars:]}"


def _json_shape_hint(text: str, max_keys: int = 20) -> str:
    """为被截断的 JSON 工具结果生成顶层结构提示。"""
    try:
        data = json.loads(text)
    except Exception:
        return ""
    if isinstance(data, dict):
        parts = []
        for key, value in list(data.items())[:max_keys]:
            if isinstance(value, list):
                size = f"{len(value)} items"
            elif isinstance(value, dict):
                size = f"{len(value)} keys"
            else:
                size = type(value).__name__
            parts.append(f"{key}({size})")
        return ", ".join(parts)
    if isinstance(data, list):
        return f"list with {len(data)} items"
    return type(data).__name__


def truncate_tool_output(text: str, max_tokens: int) -> str:
    """截断工具结果，并提示模型改用字段级查询。"""
    before = count_tokens(text)
    shape = _json_shape_hint(text)
    shape_hint = f" Top-level data: {shape}." if shape else ""
    notice = _TOOL_TRUNCATION_HINT.format(before=before, shape=shape_hint)
    budget = max(1, max_tokens - count_tokens(notice) - count_tokens(TRUNCATION_NOTICE))
    return _truncate_tokens(text, budget) + notice


def _token_counter(llm) -> Callable[[Any], int]:
    def counter(payload: Any) -> int:
        messages = payload if isinstance(payload, list) else [payload]
        return message_tokens(llm, messages)

    return counter


def _minimal_fallback(messages: list[Any], llm, budget: int) -> list[Any]:
    """trim_messages 丢掉最新消息时的兜底：保留 system、首个 human 和最新工具轮次。"""
    last = messages[-1]
    tail: list[Any] = [last]
    if isinstance(last, ToolMessage):
        for message in reversed(messages[:-1]):
            if isinstance(message, AIMessage) and any(
                call.get("id") == last.tool_call_id
                for call in (message.tool_calls or [])
            ):
                tail = [message, last]
                break

    base: list[Any] = []
    system = next(
        (message for message in messages if isinstance(message, SystemMessage)),
        None,
    )
    if system is not None:
        base.append(system)
    human = next(
        (message for message in messages if isinstance(message, HumanMessage)),
        None,
    )
    if human is not None and human not in tail:
        base.append(human)
    base.extend(tail)

    other = sum(message_tokens(llm, [message]) for message in base[:-1])
    available = max(1, budget - other - 100)
    last = base[-1]
    if message_tokens(llm, [last]) > available:
        if isinstance(last, ToolMessage):
            base[-1] = ToolMessage(
                content=truncate_tool_output(str(last.content), available),
                tool_call_id=last.tool_call_id,
                name=last.name,
            )
        else:
            base[-1] = last.model_copy(
                update={"content": _truncate_tokens(str(last.content), available)}
            )
    return base


def prepare_messages_for_request(
    messages: list[Any],
    *,
    llm,
    max_context_tokens: int,
    max_response_tokens: int,
    max_tool_output_tokens: int,
    role_id: str,
    audit: dict[str, Any] | None = None,
) -> list[Any]:
    """先截断过大的工具结果，再用 LangChain trim_messages 裁剪历史。"""
    reserve = min(max_response_tokens, max(1, max_context_tokens // 4))
    budget = max(1, max_context_tokens - reserve)
    # 留出截断提示的余量，避免插入时已截断的结果在请求前再次触发截断。
    configured_tool_cap = max(1, max_tool_output_tokens - 200)
    tool_cap = min(configured_tool_cap, max(1_000, budget - 4_000))

    adjusted = list(messages)
    for index, message in enumerate(adjusted):
        if not isinstance(message, ToolMessage):
            continue
        before = message_tokens(llm, [message])
        if before <= tool_cap + 200:
            continue
        truncated = truncate_tool_output(str(message.content), tool_cap)
        adjusted[index] = ToolMessage(
            content=truncated,
            tool_call_id=message.tool_call_id,
            name=message.name,
        )
        record_event(
            audit,
            "tool_output_truncated",
            tool=message.name or "unknown",
            tokens_before=before,
            tokens_after=message_tokens(llm, [adjusted[index]]),
        )

    try:
        trimmed = trim_messages(
            adjusted,
            max_tokens=budget,
            token_counter=_token_counter(llm),
            strategy="last",
            include_system=True,
            start_on="human",
        )
    except Exception as exc:
        logger.warning(
            get_i18n().t(
                "llm.trim_failed", role_id=role_id, error=exc
            )
        )
        trimmed = []

    if not trimmed or trimmed[-1] is not adjusted[-1]:
        trimmed = _minimal_fallback(adjusted, llm, budget)

    if len(trimmed) < len(adjusted):
        record_event(
            audit,
            "context_trimmed",
            messages_before=len(adjusted),
            messages_after=len(trimmed),
            max_tokens=budget,
        )
        logger.warning(
            get_i18n().t(
                "llm.context_trimmed",
                role_id=role_id,
                before=len(adjusted),
                after=len(trimmed),
                max_tokens=budget,
            )
        )
    return trimmed


def budget_kwargs(model_config: dict[str, Any] | None) -> dict[str, Any]:
    """把模型配置转换为工具循环共用的预算参数。"""
    model_config = model_config or {}
    return {
        "max_context_tokens": _int_setting(
            model_config.get("max_context_tokens"),
            DEFAULT_MAX_CONTEXT_TOKENS,
        ),
        "max_response_tokens": min(
            _int_setting(
                model_config.get("max_tokens"),
                DEFAULT_MAX_RESPONSE_TOKENS,
            ),
            DEFAULT_MAX_RESPONSE_TOKENS,
        ),
        "max_tool_output_tokens": _int_setting(
            model_config.get("max_tool_output_tokens"),
            DEFAULT_MAX_TOOL_OUTPUT_TOKENS,
        ),
        "max_context_retries": _int_setting(
            model_config.get("max_context_retries"),
            DEFAULT_MAX_CONTEXT_RETRIES,
        ),
    }


def _int_setting(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def reduce_context_budget(previous: int) -> int:
    """超限后快速降到一个保守窗口，避免连续大请求重试。"""
    target = min(previous // 2, 100_000)
    if previous > MIN_CONTEXT_TOKENS:
        target = max(target, MIN_CONTEXT_TOKENS)
    return max(1, target)


def is_context_length_error(error: Exception) -> bool:
    """判断异常是否属于输入上下文超限，可在裁剪后重试。"""
    text = str(error).lower()
    return any(
        marker in text
        for marker in (
            "context length",
            "context_length_exceeded",
            "maximum context",
            "too many tokens",
            "input is too long",
            "prompt is too long",
        )
    )
