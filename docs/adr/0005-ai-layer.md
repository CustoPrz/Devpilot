# ADR-0005 — Own thin AI layer; no live model calls until a budget is defined

- Status: Accepted (2026-12-15). Amended by ADR-0009 (local models).

## Context
Anthropic will be the provider. The author does not want any live model integration yet: no spend and no API key. The system must nevertheless be fully developable and testable.

## Decision
- A `LLMProvider` interface (messages, tool use, structured output, token usage).
- Implementations:
  - `FakeProvider`: replays recorded or scripted responses deterministically. It is used for development, tests and the demo mode.
  - `AnthropicProvider`: added later, behind configured per-run, daily and global budget limits and a kill switch.
- An agent loop written in our own code, with hard limits on iterations, tokens and wall-clock time. Tools are read-only and typed. The final output is validated against a Pydantic schema.
- `AgentVersion` is immutable: a hash of prompt, model, parameters, tools and output schema. Every run and eval references one.
- Cost: `estimated_cost` comes from a versioned price table and is always stored apart from any actual billed cost.
- No agent framework (LangChain, LangGraph and similar): the orchestration is small and must be fully explainable.

## Consequences
Until `AnthropicProvider` is enabled, any UI that shows AI output must label it as produced by the fake provider. No real-looking results may be presented as genuine.
