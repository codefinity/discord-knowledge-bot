"""Features 3 and 4: a member likes or dislikes a nugget they were shown."""

from bot.core.domain.errors import NuggetNotShown
from bot.core.ports.driven.nugget_reactions import NuggetReactions
from bot.core.ports.driven.nugget_views import NuggetViews
from bot.core.ports.driving.commands.learning import ReactToNuggetRequest, ReactToNuggetUseCase


class ReactToNugget(ReactToNuggetUseCase):
    def __init__(self, *, views: NuggetViews, reactions: NuggetReactions) -> None:
        self._views = views
        self._reactions = reactions

    async def execute(self, request: ReactToNuggetRequest) -> None:
        # Members react from the nugget's card, so a reaction to a nugget they
        # were never shown (or that does not exist) is refused.
        if not await self._views.was_shown(user_id=request.user_id, nugget_id=request.nugget_id):
            raise NuggetNotShown
        await self._reactions.record_reaction(
            user_id=request.user_id, nugget_id=request.nugget_id, reaction=request.reaction
        )
