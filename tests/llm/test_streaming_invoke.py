"""RateLimitedChatOpenAI 流式 invoke() 回归测试。"""

from __future__ import annotations

from langchain_core.messages import AIMessageChunk, HumanMessage
from langchain_core.outputs import ChatGenerationChunk
from langchain_openai import ChatOpenAI

from tradingagents.llm import langchain_client


class _FakeLimiter:
    def __init__(self):
        self.waits = 0

    def wait(self):
        self.waits += 1


def _client(monkeypatch, *, streaming: bool):
    limiter = _FakeLimiter()
    monkeypatch.setattr(
        langchain_client,
        "get_limiter",
        lambda key, rpm: limiter,
    )
    client = langchain_client.RateLimitedChatOpenAI(
        api_key="test-key",
        base_url="https://example.invalid/v1",
        model="test-model",
        max_retries=0,
        rate_limit_retries=0,
        streaming=streaming,
    )
    return client, limiter


def test_invoke_with_streaming_aggregates_chunks_and_tool_calls(monkeypatch):
    stream_calls = []

    def fake_stream(self, messages, stop=None, run_manager=None, **kwargs):
        stream_calls.append(messages)
        yield ChatGenerationChunk(
            message=AIMessageChunk(content="Hello "),
        )
        yield ChatGenerationChunk(
            message=AIMessageChunk(
                content="world",
                tool_call_chunks=[
                    {
                        "name": "get_evidence_fields",
                        "args": '{"evidence_id":',
                        "id": "call-1",
                        "index": 0,
                    }
                ],
            )
        )
        yield ChatGenerationChunk(
            message=AIMessageChunk(
                content="",
                tool_call_chunks=[
                    {
                        "args": ' "ev-0001"}',
                        "id": None,
                        "index": 0,
                    }
                ],
            )
        )

    monkeypatch.setattr(ChatOpenAI, "_stream", fake_stream)
    client, limiter = _client(monkeypatch, streaming=True)

    response = client.invoke([HumanMessage(content="test")])

    assert len(stream_calls) == 1
    assert limiter.waits == 1
    assert response.content == "Hello world"
    assert response.tool_calls == [
        {
            "name": "get_evidence_fields",
            "args": {"evidence_id": "ev-0001"},
            "id": "call-1",
            "type": "tool_call",
        }
    ]


def test_invoke_without_streaming_keeps_non_streaming_path(monkeypatch):
    stream_calls = []
    generate_calls = []

    def fake_stream(self, *args, **kwargs):
        stream_calls.append(True)
        yield ChatGenerationChunk(message=AIMessageChunk(content="unexpected"))

    def fake_generate(self, messages, stop=None, run_manager=None, **kwargs):
        generate_calls.append(messages)
        return "non-streaming-result"

    monkeypatch.setattr(ChatOpenAI, "_stream", fake_stream)
    monkeypatch.setattr(ChatOpenAI, "_generate", fake_generate)
    client, limiter = _client(monkeypatch, streaming=False)

    result = client._generate([HumanMessage(content="test")])

    assert result == "non-streaming-result"
    assert generate_calls
    assert stream_calls == []
    assert limiter.waits == 1
