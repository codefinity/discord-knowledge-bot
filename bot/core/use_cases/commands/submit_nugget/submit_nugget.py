"""/contribute and the API: a member submits a nugget for a knowledge channel. It waits for a moderator."""

from bot.core.domain.nugget import NewNugget, clean_body, clean_title
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.nugget_repository import NuggetRepository
from bot.core.ports.driving.commands.curation import SubmitNuggetRequest, SubmitNuggetUseCase
from bot.core.use_cases.access import require_knowledge_channel, require_viewer


class SubmitNugget(SubmitNuggetUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        nuggets: NuggetRepository,
        knowledge_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._nuggets = nuggets
        self._knowledge_channel_ids = knowledge_channel_ids

    async def execute(self, request: SubmitNuggetRequest) -> int:
        channel = await require_knowledge_channel(
            self._platform, self._knowledge_channel_ids, request.channel_id
        )
        # Only a member who can see the channel may add to it.
        await require_viewer(self._platform, channel, request.actor_id)
        return await self._nuggets.add(
            NewNugget(
                guild_id=channel.guild_id,
                channel_id=channel.channel_id,
                title=clean_title(request.title),
                body=clean_body(request.body),
                submitted_by=request.actor_id,
            )
        )
