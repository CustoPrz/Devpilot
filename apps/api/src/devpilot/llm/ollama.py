"""Local model provider over Ollama's chat API (ADR-0009).

Free to run and keeps repository content on the machine. The translation is the whole job:
our content blocks become Ollama chat messages, and Ollama's tool calls come back as
`ToolUseBlock`s with ids we assign (Ollama does not require them; our loop pairs results by id).

Token counts are the ones Ollama reports (prompt_eval_count, eval_count), so they are not
flagged as estimated. They cost nothing; they are recorded to make budgets observable.
"""

import json
from typing import Any, Literal

import httpx

from devpilot.llm.types import (
    Block,
    LLMRequest,
    LLMResponse,
    Message,
    ProviderError,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    Usage,
)


class OllamaProvider:
    name = "ollama"

    def __init__(
        self,
        base_url: str,
        *,
        context_tokens: int = 16_384,
        timeout_seconds: float = 300.0,
        think: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._context_tokens = context_tokens
        self._timeout = timeout_seconds
        self._think = think
        self._transport = transport  # injected in tests; never a live call in the test suite

    async def probe(self, model: str) -> Literal["ready", "unreachable", "model_missing"]:
        """Cheap readiness check for the UI: is the server up and the model installed?"""
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url, timeout=2.0, transport=self._transport
            ) as client:
                response = await client.get("/api/tags")
            response.raise_for_status()
        except httpx.HTTPError:
            return "unreachable"
        names = {m.get("name") for m in response.json().get("models", [])}
        wanted = model if ":" in model else f"{model}:latest"
        return "ready" if wanted in names else "model_missing"

    async def complete(self, request: LLMRequest) -> LLMResponse:
        payload = to_ollama_payload(request, context_tokens=self._context_tokens, think=self._think)
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url, timeout=self._timeout, transport=self._transport
            ) as client:
                response = await client.post("/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(
                f"The local model did not answer within {self._timeout:.0f} s."
            ) from exc
        except httpx.TransportError as exc:
            raise ProviderError("The local model server (Ollama) is not reachable.") from exc
        if response.status_code == 404:
            raise ProviderError(f"Model {request.model!r} is not installed in Ollama.")
        if response.is_error:
            raise ProviderError(f"Ollama answered HTTP {response.status_code}.")
        return from_ollama_response(response.json(), turn=_assistant_turns(request.messages))


def to_ollama_payload(request: LLMRequest, *, context_tokens: int, think: bool) -> dict[str, Any]:
    tool_names: dict[str, str] = {}
    messages: list[dict[str, Any]] = [{"role": "system", "content": request.system}]
    for message in request.messages:
        messages.extend(_to_ollama_messages(message, tool_names))
    return {
        "model": request.model,
        "messages": messages,
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.input_schema,
                },
            }
            for t in request.tools
        ],
        "stream": False,
        "think": think,
        "options": {
            "temperature": 0,  # reviews should be as repeatable as the model allows
            "num_ctx": context_tokens,
            "num_predict": request.max_output_tokens,
        },
    }


def _to_ollama_messages(message: Message, tool_names: dict[str, str]) -> list[dict[str, Any]]:
    if message.role == "assistant":
        text = "".join(b.text for b in message.content if isinstance(b, TextBlock))
        calls = [b for b in message.content if isinstance(b, ToolUseBlock)]
        for call in calls:
            tool_names[call.id] = call.name
        out: dict[str, Any] = {"role": "assistant", "content": text}
        if calls:
            out["tool_calls"] = [
                {"function": {"name": c.name, "arguments": c.input}} for c in calls
            ]
        return [out]

    result: list[dict[str, Any]] = []
    text_parts: list[str] = []
    for block in message.content:
        if isinstance(block, TextBlock):
            text_parts.append(block.text)
        elif isinstance(block, ToolResultBlock):
            content = f"Error: {block.content}" if block.is_error else block.content
            result.append(
                {
                    "role": "tool",
                    "tool_name": tool_names.get(block.tool_use_id, ""),
                    "content": content,
                }
            )
    if text_parts:
        result.append({"role": "user", "content": "\n\n".join(text_parts)})
    return result


def from_ollama_response(body: dict[str, Any], *, turn: int) -> LLMResponse:
    msg = body.get("message") or {}
    content: list[Block] = []
    if text := (msg.get("content") or "").strip():
        content.append(TextBlock(text=text))
    for i, call in enumerate(msg.get("tool_calls") or []):
        fn = call.get("function") or {}
        args = fn.get("arguments") or {}
        if isinstance(args, str):  # some models return the arguments as a JSON string
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {"_unparsed": args}
        if not isinstance(args, dict):
            args = {"_unparsed": args}
        content.append(
            ToolUseBlock(id=f"toolu_ollama_{turn}_{i}", name=str(fn.get("name", "")), input=args)
        )

    has_calls = any(isinstance(b, ToolUseBlock) for b in content)
    if has_calls:
        stop = "tool_use"
    elif body.get("done_reason") == "length":
        stop = "max_tokens"
    else:
        stop = "end_turn"
    return LLMResponse(
        model=str(body.get("model", "")),
        content=content,
        stop_reason=stop,
        usage=Usage(
            input_tokens=int(body.get("prompt_eval_count") or 0),
            output_tokens=int(body.get("eval_count") or 0),
            estimated=False,
        ),
    )


def _assistant_turns(messages: list[Message]) -> int:
    return sum(1 for m in messages if m.role == "assistant")
