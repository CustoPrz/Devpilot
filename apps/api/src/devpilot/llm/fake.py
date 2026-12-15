"""Deterministic, scripted LLM provider for development, tests and demo mode (ADR-0005).

It does not imitate intelligence. It replays a script of tool calls chosen by `script_key`, and it
is stateless: the turn to play is derived from how many assistant turns the request already
contains, so a retried run replays identically.

Token counts are estimates (characters / 4) and are flagged as such.
"""

import asyncio
import json
import math
from collections.abc import Mapping, Sequence
from typing import Any

from devpilot.llm.types import LLMRequest, LLMResponse, TextBlock, ToolUseBlock, Usage

# A script is a list of turns; a turn is a list of (tool name, tool input).
Turn = Sequence[tuple[str, dict[str, Any]]]
Script = Sequence[Turn]

FAKE_MODEL = "fake/scripted"


class FakeProvider:
    name = "fake"

    def __init__(
        self,
        scripts: Mapping[str, Script],
        default_script: Script,
        latency_seconds: float = 0.0,
    ) -> None:
        self._scripts = scripts
        self._default = default_script
        self._latency = latency_seconds

    async def complete(self, request: LLMRequest) -> LLMResponse:
        if self._latency:
            await asyncio.sleep(self._latency)
        script = self._scripts.get(request.metadata.get("script_key", ""), self._default)
        turn_index = sum(1 for m in request.messages if m.role == "assistant")
        usage_in = _estimate_tokens(request.model_dump_json())

        if turn_index >= len(script):
            text = "The scripted reviewer has no further turns."
            return LLMResponse(
                model=FAKE_MODEL,
                content=[TextBlock(text=text)],
                stop_reason="end_turn",
                usage=Usage(
                    input_tokens=usage_in, output_tokens=_estimate_tokens(text), estimated=True
                ),
            )
        calls = [
            ToolUseBlock(id=f"toolu_fake_{turn_index}_{i}", name=name, input=dict(args))
            for i, (name, args) in enumerate(script[turn_index])
        ]
        out = json.dumps([c.model_dump() for c in calls])
        return LLMResponse(
            model=FAKE_MODEL,
            content=list(calls),
            stop_reason="tool_use",
            usage=Usage(input_tokens=usage_in, output_tokens=_estimate_tokens(out), estimated=True),
        )


def _estimate_tokens(text: str) -> int:
    return max(1, math.ceil(len(text) / 4))
