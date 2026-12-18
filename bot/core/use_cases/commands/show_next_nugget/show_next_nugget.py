"""Features 2, 5, 6 and 7: a member clicks Learn and is shown a nugget of that channel they have never seen."""

from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.nugget_repository import NuggetRepository
from bot.core.ports.driven.nugget_views import NuggetViews
from bot.core.ports.driving.commands.learning import ShowNextNuggetRequest, ShowNextNuggetUseCase
from bot.core.use_cases.access import require_knowledge_channel, require_viewer


class ShowNextNugget(ShowNextNuggetUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        nuggets: NuggetRepository,
        views: NuggetViews,
        knowledge_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._nuggets = nuggets
        self._views = views
        self._knowledge_channel_ids = knowledge_channel_ids

    async def execute(self, request: ShowNextNuggetRequest) -> int | None:
        channel = await require_knowledge_channel(
            self._platform, self._knowledge_channel_ids, request.channel_id
        )
        # A Learn button in a direct message names its channel; the member may
        # have left the server, or lost access to the channel, since it was sent.
        await require_viewer(self._platform, channel, request.user_id)

        # Recording the nugget is what keeps it from being shown again. If two
        # clicks pick the same nugget at once, only one records it, and the
        # other picks again. Each pass ends with the nugget it picked recorded,
        # by this click or the other, so the loop always ends.
        while True:
            nugget = await self._nuggets.next_unseen(
                channel_id=channel.channel_id, user_id=request.user_id
            )
            if nugget is None:
                return None  # They have seen them all.
            if await self._views.record_shown(user_id=request.user_id, nugget_id=nugget.nugget_id):
                return nugget.nugget_id
