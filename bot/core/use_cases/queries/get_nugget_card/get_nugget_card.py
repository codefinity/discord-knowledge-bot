"""Features 2 to 4: a nugget's card as a member sees it, with their reaction."""

from bot.core.domain.errors import NuggetNotFound
from bot.core.ports.driven.nugget_reader import NuggetReader
from bot.core.ports.driving.queries.learning import (
    GetNuggetCardRequest,
    GetNuggetCardUseCase,
    NuggetCard,
)


class GetNuggetCard(GetNuggetCardUseCase):
    def __init__(self, *, reader: NuggetReader) -> None:
        self._reader = reader

    async def execute(self, request: GetNuggetCardRequest) -> NuggetCard:
        card = await self._reader.get_card(nugget_id=request.nugget_id, user_id=request.user_id)
        if card is None:
            raise NuggetNotFound  # Or never shown to them, which they need not know apart.
        return card
