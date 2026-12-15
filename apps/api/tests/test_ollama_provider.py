"""Ollama provider: translation both ways, error mapping and readiness. No live server."""

import json
from typing import Any

import httpx
import pytest

from devpilot.agents.code_review.agent import AgentConfig, run_review
from devpilot.agents.recorder import MemoryRecorder
from devpilot.config import get_settings
from devpilot.llm.ollama import OllamaProvider, from_ollama_response, to_ollama_payload
from devpilot.llm.types import (
    LLMRequest,
    Message,
    ProviderError,
    TextBlock,
    ToolResultBlock,
    ToolSpec,
    ToolUseBlock,
)
from devpilot.sources.fixture import FixtureSource

MODEL = "qwen3:8b"


def _request(messages: list[Message]) -> LLMRequest:
    return LLMRequest(
        model=MODEL,
        system="be careful",
        messages=messages,
        tools=[ToolSpec(name="list_changed_files", description="d", input_schema={})],
        max_output_tokens=512,
    )


def test_payload_maps_tool_turns_to_ollama_chat_messages() -> None:
    messages = [
        Message(role="user", content=[TextBlock(text="review it")]),
        Message(
            role="assistant",
            content=[ToolUseBlock(id="t1", name="list_changed_files", input={})],
        ),
        Message(
            role="user",
            content=[ToolResultBlock(tool_use_id="t1", content="nope", is_error=True)],
        ),
    ]
    payload = to_ollama_payload(_request(messages), context_tokens=8192, think=False)

    assert [m["role"] for m in payload["messages"]] == ["system", "user", "assistant", "tool"]
    assert payload["messages"][2]["tool_calls"] == [
        {"function": {"name": "list_changed_files", "arguments": {}}}
    ]
    # Tool results are paired by name, and errors are visible to the model.
    assert payload["messages"][3] == {
        "role": "tool",
        "tool_name": "list_changed_files",
        "content": "Error: nope",
    }
    assert payload["tools"][0]["function"]["name"] == "list_changed_files"
    assert payload["options"] == {"temperature": 0, "num_ctx": 8192, "num_predict": 512}
    assert payload["stream"] is False


def test_response_tool_calls_get_ids_and_string_arguments_are_parsed() -> None:
    body = {
        "model": MODEL,
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"function": {"name": "get_file_diff", "arguments": '{"path": "a.py"}'}},
                {"function": {"name": "read_file", "arguments": "not json"}},
            ],
        },
        "done_reason": "stop",
        "prompt_eval_count": 120,
        "eval_count": 30,
    }
    response = from_ollama_response(body, turn=2)

    assert response.stop_reason == "tool_use"
    assert [(c.id, c.name, c.input) for c in response.tool_calls] == [
        ("toolu_ollama_2_0", "get_file_diff", {"path": "a.py"}),
        ("toolu_ollama_2_1", "read_file", {"_unparsed": "not json"}),
    ]
    # Counts reported by the server are real, not estimates.
    assert (response.usage.input_tokens, response.usage.output_tokens) == (120, 30)
    assert response.usage.estimated is False


def test_truncated_text_answer_is_reported_as_max_tokens() -> None:
    body = {"model": MODEL, "message": {"content": "I think"}, "done_reason": "length"}
    response = from_ollama_response(body, turn=0)
    assert response.stop_reason == "max_tokens"
    assert response.tool_calls == []


def _provider(handler: Any) -> OllamaProvider:
    return OllamaProvider("http://ollama.test", transport=httpx.MockTransport(handler))


async def test_unreachable_server_raises_a_provider_error() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ProviderError, match="not reachable"):
        await _provider(refuse).complete(_request([]))


async def test_missing_model_raises_a_provider_error() -> None:
    def missing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model not found"})

    with pytest.raises(ProviderError, match="not installed"):
        await _provider(missing).complete(_request([]))


@pytest.mark.parametrize(
    ("models", "wanted", "state"),
    [
        (["qwen3:8b"], "qwen3:8b", "ready"),
        (["llama3:latest"], "llama3", "ready"),
        (["llama3:latest"], "qwen3:8b", "model_missing"),
    ],
)
async def test_probe_reports_readiness(models: list[str], wanted: str, state: str) -> None:
    def tags(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": [{"name": m} for m in models]})

    assert await _provider(tags).probe(wanted) == state


async def test_probe_reports_an_unreachable_server() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    assert await _provider(refuse).probe(MODEL) == "unreachable"


async def test_agent_loop_runs_end_to_end_over_the_ollama_protocol() -> None:
    """A recorded-style conversation: the agent sees diffs and submits; ids round-trip."""
    snapshot = FixtureSource(get_settings().fixtures_dir).snapshot("payments-api-87")
    submission = {
        "summary": "One problem.",
        "findings": [
            {
                "file": "app/webhooks/ratelimit.py",
                "line": 12,
                "severity": "high",
                "confidence": "medium",
                "title": "Shared state without a lock",
                "body": "Concurrent requests can corrupt the counter dictionary.",
            }
        ],
    }
    turns = [
        [{"function": {"name": "list_changed_files", "arguments": {}}}],
        [{"function": {"name": "submit_review", "arguments": json.dumps(submission)}}],
    ]
    seen: list[dict[str, Any]] = []

    def chat(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        calls = turns[len(seen) - 1]
        return httpx.Response(
            200,
            json={
                "model": MODEL,
                "message": {"role": "assistant", "content": "", "tool_calls": calls},
                "done_reason": "stop",
                "prompt_eval_count": 100,
                "eval_count": 10,
            },
        )

    outcome = await run_review(
        snapshot, _provider(chat), MemoryRecorder(), AgentConfig(model=MODEL)
    )

    assert outcome.submission.findings[0].line == 12
    assert outcome.usage.input_tokens == 200
    assert outcome.usage.estimated is False
    # The second request carries the tool result back, paired with the tool that produced it.
    tool_message = seen[1]["messages"][-1]
    assert tool_message["role"] == "tool"
    assert tool_message["tool_name"] == "list_changed_files"
    assert '"app/webhooks/ratelimit.py"' in tool_message["content"]
