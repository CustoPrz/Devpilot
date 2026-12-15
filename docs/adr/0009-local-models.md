# ADR-0009 — Local models through Ollama, alongside the fake provider

- Status: Accepted (2026-12-15)
- Amends: ADR-0005

## Context
ADR-0005 forbids live model calls until a budget is defined, because those calls cost money and send repository content to a third party. Until now the only provider was the scripted `FakeProvider`. It proves the platform: queue, run states, validation and the UI. It cannot show whether the agent reviews code well, because its findings are written in advance.

The author wants to try a real model now, at no cost. The development machine has an RTX 5060 with 8 GB of VRAM and 16 GB of RAM. Its firmware virtualisation is off, so containers are not an option (ADR-0008).

## Decision
- Add `OllamaProvider`. It implements the existing `LLMProvider` interface over Ollama's local chat API (`/api/chat`, tool calling, `stream: false`, `temperature: 0`).
- Default model: `qwen3:8b`. It fits in 8 GB of VRAM with a 16k-token context and supports tool calling in Ollama. The model is a setting (`DEVPILOT_OLLAMA_MODEL`), not code. Leaving it unset disables the provider.
- Each run chooses its provider when it is created (`fake` or `ollama`). The choice is stored on the run, so every result says which model produced it. Paid providers are still absent (ADR-0005 still applies to them).
- `GET /api/providers` reports each provider's readiness (`ready`, `unreachable`, `model_missing`). The UI can then explain why a provider cannot be used instead of failing a run.
- Local token counts are the ones Ollama reports, so they are not marked as estimated. They cost nothing; they are recorded to keep budgets observable. The budget for local runs guards against runaway loops, not spend: 12 iterations and 200k tokens.
- Two agent-loop changes that small models need and that make any model more robust:
  1. When `submit_review` fails schema validation, the errors go back to the model as a tool error, so it can correct them within the same iteration budget. Nothing invalid is ever stored.
  2. A text-only answer gets one reminder to submit. A second one fails the run.
  These changes bump `PROMPT_VERSION` to 2, so they produce a new agent version hash.

## Alternatives considered
- **Free tiers of hosted APIs (Gemini, Groq, OpenRouter).** These are stronger models. They need an account and a key, have rate limits, and some free tiers may train on submitted data. They would also add a second hosted provider before Anthropic. Rejected for now.
- **llama.cpp server or LM Studio.** Equivalent results with more setup. Ollama has a stable HTTP API, a signed Windows installer and a model registry. Another OpenAI-compatible local server could be added behind the same interface later.
- **An agent framework adapter.** Rejected for the same reasons as in ADR-0005.

## Consequences
- The review quality of an 8B model is well below a frontier model. That is acceptable, and in fact useful: the deterministic line validation and the schema checks become visible, because they drop and correct what the model gets wrong. The Eval Lab (Slice 4) will measure the gap with the same cases across fake, local and, later, Anthropic.
- Runs are slower: tens of seconds to minutes, depending on model load and context size. Ollama runs as a separate local process that must be started.
- Tests never call Ollama. The provider is tested through an injected HTTP transport.
- Repository content still never leaves the machine.
