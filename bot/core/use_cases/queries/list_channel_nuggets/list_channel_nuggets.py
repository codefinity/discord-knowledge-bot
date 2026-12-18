"""API: a moderator lists a channel's nuggets, for example the ones waiting for review."""

from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.nugget_reader import NuggetReader
from bot.core.ports.driving.queries.curation import (
    ListChannelNuggetsRequest,
    ListChannelNuggetsUseCase,
    NuggetSummary,
)
from bot.core.use_cases.access import require_approver, require_knowledge_channel


class ListChannelNuggets(ListChannelNuggetsUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        reader: NuggetReader,
        knowledge_channel_ids: frozenset[int],
        moderator_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._reader = reader
        self._knowledge_channel_ids = knowledge_channel_ids
        self._moderator_channel_ids = moderator_channel_ids

    async def execute(self, request: ListChannelNuggetsRequest) -> list[NuggetSummary]:
        channel = await require_knowledge_channel(
            self._platform, self._knowledge_channel_ids, request.channel_id
        )
        # The same rule as ReviewNugget: whoever may review a channel's nuggets may list them.
        await require_approver(
            self._platform,
            self._moderator_channel_ids,
            guild_id=channel.guild_id,
            channel_id=channel.channel_id,
            user_id=request.actor_id,
        )
        return await self._reader.list_for_channel(channel.channel_id, request.status)
