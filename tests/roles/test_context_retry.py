"""有界 LangChain 工具循环的上下文超限重试测试。"""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage

from tradingagents.llm.context import count_tokens, is_context_length_error
from tradingagents.roles.langchain_base import LangChainAnalystMixin


class _FakeTool:
    name = "get_evidence"

    def invoke(self, args):
        return "ok"


class _ContextErrorOnceLLM:
    def __init__(self):
        self.token_counts: list[int] = []

    def bind_tools(self, tools):
        return self

    def get_num_tokens_from_messages(self, messages):
        return sum(count_tokens(str(m.content)) for m in messages)

    def invoke(self, messages):
        self.token_counts.append(
            sum(count_tokens(str(m.content)) for m in messages)
        )
        if len(self.token_counts) == 1:
            raise RuntimeError(
                "This model's maximum context length is 1000 tokens. "
                "However, your messages resulted in 5000 tokens."
            )
        return AIMessage(content="done")


def test_is_context_length_error_matches_provider_messages():
    assert is_context_length_error(
        RuntimeError(
            "Error code: 400 - This model's maximum context length is 1048576 tokens"
        )
    )
    assert is_context_length_error(
        RuntimeError("context_length_exceeded: reduce the prompt")
    )
    assert not is_context_length_error(RuntimeError("429 rate limit"))


def test_tool_loop_retries_with_smaller_context_budget():
    llm = _ContextErrorOnceLLM()
    messages = [HumanMessage(content="evidence " * 5_000)]
    audit = {}

    result = LangChainAnalystMixin._invoke_with_tools(
        llm=llm,
        tools=[_FakeTool()],
        messages=messages,
        max_tool_rounds=1,
        forced_final_prompt="finish",
        role_id="TEST",
        max_context_tokens=4_000,
        max_response_tokens=100,
        max_tool_output_tokens=500,
        max_context_retries=1,
        audit=audit,
    )

    assert result == "done"
    assert len(llm.token_counts) == 2
    assert llm.token_counts[1] < llm.token_counts[0]
    assert any(
        event["kind"] == "context_retry" for event in audit["events"]
    )


def test_no_tools_path_retries_with_smaller_context_budget():
    llm = _ContextErrorOnceLLM()
    messages = [HumanMessage(content="evidence " * 5_000)]
    audit = {}

    result = LangChainAnalystMixin._invoke_without_tools(
        llm,
        messages,
        role_id="TEST",
        max_context_tokens=4_000,
        max_response_tokens=100,
        max_tool_output_tokens=500,
        max_context_retries=1,
        audit=audit,
    )

    assert result == "done"
    assert len(llm.token_counts) == 2
    assert any(
        event["kind"] == "context_retry" for event in audit["events"]
    )
