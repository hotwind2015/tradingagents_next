"""上下文裁剪与工具输出截断测试。"""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from tradingagents.llm.context import (
    prepare_messages_for_request,
    truncate_tool_output,
)


class _FakeLLM:
    def get_num_tokens_from_messages(self, messages):
        return sum(max(1, len(str(m.content)) // 4) for m in messages)


def test_truncate_tool_output_includes_shape_hint():
    result = truncate_tool_output(
        '{"values": [1, 2, 3], "meta": {"source": "x"}}',
        40,
    )

    assert "truncated from" in result
    assert "Top-level data" in result
    assert "values(3 items)" in result


def test_prepare_truncates_large_tool_message_and_records_audit():
    messages = [
        SystemMessage(content="system"),
        HumanMessage(content="question"),
        AIMessage(
            content="",
            tool_calls=[{"name": "get_evidence", "args": {}, "id": "call-1"}],
        ),
        ToolMessage(
            content='{"values": "' + ("x" * 400_000) + '"}',
            tool_call_id="call-1",
            name="get_evidence",
        ),
    ]
    audit = {}

    prepared = prepare_messages_for_request(
        messages,
        llm=_FakeLLM(),
        max_context_tokens=8_000,
        max_response_tokens=100,
        max_tool_output_tokens=1_000,
        role_id="TEST",
        audit=audit,
    )

    tool_messages = [m for m in prepared if isinstance(m, ToolMessage)]
    assert tool_messages
    assert "truncated from" in tool_messages[-1].content
    assert any(
        event["kind"] == "tool_output_truncated"
        for event in audit.get("events", [])
    )


def test_prepare_trims_history_when_over_budget():
    messages = [
        SystemMessage(content="system rules"),
        HumanMessage(content="old question " * 100),
    ]
    for index in range(10):
        messages.append(AIMessage(content=f"old answer {index} " * 100))
    messages.append(HumanMessage(content="latest question"))
    audit = {}

    prepared = prepare_messages_for_request(
        messages,
        llm=_FakeLLM(),
        max_context_tokens=500,
        max_response_tokens=50,
        max_tool_output_tokens=100,
        role_id="TEST",
        audit=audit,
    )

    assert len(prepared) < len(messages)
    assert any(
        event["kind"] == "context_trimmed"
        for event in audit.get("events", [])
    )


def test_already_truncated_tool_output_is_not_truncated_again():
    truncated = truncate_tool_output("row " * 10_000, 800)
    messages = [
        SystemMessage(content="system"),
        HumanMessage(content="question"),
        AIMessage(
            content="",
            tool_calls=[{"name": "get_evidence", "args": {}, "id": "call-1"}],
        ),
        ToolMessage(
            content=truncated,
            tool_call_id="call-1",
            name="get_evidence",
        ),
    ]
    audit = {}

    prepare_messages_for_request(
        messages,
        llm=_FakeLLM(),
        max_context_tokens=8_000,
        max_response_tokens=100,
        max_tool_output_tokens=1_000,
        role_id="TEST",
        audit=audit,
    )

    assert audit == {}


def test_prepare_fallback_keeps_latest_tool_exchange():
    messages = [
        SystemMessage(content="system rules"),
        HumanMessage(content="question"),
        AIMessage(
            content="",
            tool_calls=[{"name": "get_evidence", "args": {}, "id": "call-1"}],
        ),
        ToolMessage(
            content="data " * 5_000,
            tool_call_id="call-1",
            name="get_evidence",
        ),
    ]

    prepared = prepare_messages_for_request(
        messages,
        llm=_FakeLLM(),
        max_context_tokens=300,
        max_response_tokens=50,
        max_tool_output_tokens=100,
        role_id="TEST",
    )

    tool_messages = [m for m in prepared if isinstance(m, ToolMessage)]
    assert tool_messages
    assert tool_messages[-1].tool_call_id == "call-1"
    assert any(
        isinstance(m, AIMessage) and bool(m.tool_calls) for m in prepared
    )


def test_normal_request_has_no_audit_events():
    messages = [
        SystemMessage(content="system"),
        HumanMessage(content="short question"),
    ]
    audit = {}

    prepared = prepare_messages_for_request(
        messages,
        llm=_FakeLLM(),
        max_context_tokens=8_000,
        max_response_tokens=100,
        max_tool_output_tokens=1_000,
        role_id="TEST",
        audit=audit,
    )

    assert prepared == messages
    assert audit == {}
