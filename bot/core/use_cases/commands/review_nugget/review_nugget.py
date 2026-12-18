"""The review card and the API: a moderator approves a pending nugget, so members start to be shown it, or rejects it."""

from bot.core.domain.errors import NuggetNotFound, NuggetNotPending
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.nugget_repository import NuggetRepository
from bot.core.ports.driving.commands.curation import ReviewNuggetRequest, ReviewNuggetUseCase
from bot.core.use_cases.access import require_approver


class ReviewNugget(ReviewNuggetUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        nuggets: NuggetRepository,
        moderator_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._nuggets = nuggets
        self._moderator_channel_ids = moderator_channel_ids

    async def execute(self, request: ReviewNuggetRequest) -> None:
        nugget = await self._nuggets.get(request.nugget_id)
        if nugget is None:
            raise NuggetNotFound
        # The nugget's own server decides, even if its channel has since gone.
        await require_approver(
            self._platform,
            self._moderator_channel_ids,
            guild_id=nugget.guild_id,
            channel_id=nugget.channel_id,
            user_id=request.actor_id,
        )
        reviewed = nugget.review(request.verdict, request.actor_id)  # NuggetNotPending
        if not await self._nuggets.save_review(reviewed):
            # Another approver reviewed it in the meantime; their review stands.
            current = await self._nuggets.get(request.nugget_id)
            raise NuggetNotPending(current.status if current is not None else reviewed.status)
