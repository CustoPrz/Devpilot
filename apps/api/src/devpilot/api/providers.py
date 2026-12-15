"""Model providers this deployment can run, with their live readiness."""

import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Depends

from devpilot.api.deps import get_providers
from devpilot.api.schemas import ProviderInfo
from devpilot.llm.ollama import OllamaProvider
from devpilot.runtime import ProviderEntry

router = APIRouter(prefix="/api/providers", tags=["providers"])


async def _state(entry: ProviderEntry) -> Literal["ready", "unreachable", "model_missing"]:
    if isinstance(entry.provider, OllamaProvider):
        return await entry.provider.probe(entry.agent_config.model)
    return "ready"


@router.get("")
async def list_providers(
    providers: Annotated[dict[str, ProviderEntry], Depends(get_providers)],
) -> list[ProviderInfo]:
    entries = list(providers.values())
    states = await asyncio.gather(*(_state(e) for e in entries))
    return [
        ProviderInfo(id=e.id, kind=e.kind, model=e.agent_config.model, state=st)
        for e, st in zip(entries, states, strict=True)
    ]
