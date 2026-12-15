"""Pull requests available to review. Slice 1: fixtures only, labelled as such in the UI."""

from typing import Annotated

from fastapi import APIRouter, Depends

from devpilot.api.deps import get_source
from devpilot.api.schemas import FixturePullRequest
from devpilot.sources.fixture import FixtureSource

router = APIRouter(prefix="/api/sources", tags=["sources"])


@router.get("/fixtures")
async def list_fixture_pull_requests(
    source: Annotated[FixtureSource, Depends(get_source)],
) -> list[FixturePullRequest]:
    return [FixturePullRequest.model_validate(m.model_dump()) for m in source.list()]
