"""Provider-neutral message and tool types (ADR-0005).

The shape follows the content-block model used by Anthropic's Messages API, because it expresses
tool use precisely. Providers translate to and from these types; nothing else in the codebase
imports a provider SDK.
"""

from typing import Annotated, Any, Literal, Protocol

from pydantic import BaseModel, Field


class TextBlock(BaseModel):
    type: Literal["text"] = "text"
    text: str


class ToolUseBlock(BaseModel):
    type: Literal["tool_use"] = "tool_use"
    id: str
    name: str
    input: dict[str, Any]


class ToolResultBlock(BaseModel):
    type: Literal["tool_result"] = "tool_result"
    tool_use_id: str
    content: str
    is_error: bool = False


Block = Annotated[TextBlock | ToolUseBlock | ToolResultBlock, Field(discriminator="type")]


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: list[Block]


class ToolSpec(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]


class Usage(BaseModel):
    input_tokens: int
    output_tokens: int
    # True when counts are approximations (e.g. the fake provider), not provider-reported.
    estimated: bool = False


class LLMRequest(BaseModel):
    model: str
    system: str
    messages: list[Message]
    tools: list[ToolSpec]
    max_output_tokens: int = 4096
    # Opaque hints for a provider; the fake provider uses "script_key".
    metadata: dict[str, str] = {}


class LLMResponse(BaseModel):
    model: str
    content: list[Block]
    stop_reason: Literal["end_turn", "tool_use", "max_tokens"]
    usage: Usage

    @property
    def tool_calls(self) -> list[ToolUseBlock]:
        return [b for b in self.content if isinstance(b, ToolUseBlock)]


class ProviderError(Exception):
    """The provider could not answer (unreachable, timeout, model missing). Retryable."""


class LLMProvider(Protocol):
    name: str

    async def complete(self, request: LLMRequest) -> LLMResponse: ...
