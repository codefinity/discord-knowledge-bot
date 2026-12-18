"""The review card: a submitted nugget as moderators see it, and the moderator channel it goes to."""

from bot.core.domain.errors import NuggetNotFound
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.nugget_reader import NuggetReader
from bot.core.ports.driving.queries.curation import (
    GetReviewCardRequest,
    GetReviewCardUseCase,
    ReviewCard,
)
from bot.core.use_cases.access import is_approver, moderator_channel


class GetReviewCard(GetReviewCardUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        reader: NuggetReader,
        moderator_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._reader = reader
        self._moderator_channel_ids = moderator_channel_ids

    async def execute(self, request: GetReviewCardRequest) -> ReviewCard:
        nugget = await self._reader.get_summary(request.nugget_id)
        if nugget is None:
            raise NuggetNotFound
        # The submitter, to post the card, or a moderator, to redraw it after a
        # review. Anyone else need not know the nugget exists.
        if request.actor_id != nugget.submitted_by and not await is_approver(
            self._platform,
            self._moderator_channel_ids,
            guild_id=nugget.guild_id,
            channel_id=nugget.channel_id,
            user_id=request.actor_id,
        ):
            raise NuggetNotFound
        moderators = await moderator_channel(self._platform, self._moderator_channel_ids, nugget.guild_id)
        return ReviewCard(
            nugget=nugget,
            moderator_channel_id=moderators.channel_id if moderators is not None else None,
        )
