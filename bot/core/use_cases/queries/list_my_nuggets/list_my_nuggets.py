"""API: a member lists the nuggets they submitted, to follow their review."""

from bot.core.ports.driven.nugget_reader import NuggetReader
from bot.core.ports.driving.queries.curation import (
    ListMyNuggetsRequest,
    ListMyNuggetsUseCase,
    NuggetSummary,
)


class ListMyNuggets(ListMyNuggetsUseCase):
    def __init__(self, *, reader: NuggetReader) -> None:
        self._reader = reader

    async def execute(self, request: ListMyNuggetsRequest) -> list[NuggetSummary]:
        return await self._reader.list_submitted_by(request.actor_id)
