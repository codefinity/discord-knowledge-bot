"""Features 1 and 7: the knowledge channels a member can learn about, for the welcome card and the API."""

from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driving.queries.learning import (
    KnowledgeChannel,
    ListKnowledgeChannelsRequest,
    ListKnowledgeChannelsUseCase,
)


class ListKnowledgeChannels(ListKnowledgeChannelsUseCase):
    def __init__(self, *, platform: ChatPlatform, knowledge_channel_ids: frozenset[int]) -> None:
        self._platform = platform
        self._knowledge_channel_ids = knowledge_channel_ids

    async def execute(self, request: ListKnowledgeChannelsRequest) -> list[KnowledgeChannel]:
        channels = []
        for channel_id in self._knowledge_channel_ids:
            channel = await self._platform.get_text_channel(channel_id)
            if channel is None:
                continue  # Deleted, or the bot cannot see it: main.py logs it at start-up.
            if request.guild_id is not None and channel.guild_id != request.guild_id:
                continue
            access = await self._platform.member_access(
                guild_id=channel.guild_id, channel_id=channel.channel_id, user_id=request.user_id
            )
            if access.can_view_channel:
                channels.append(
                    KnowledgeChannel(
                        channel_id=channel.channel_id, guild_id=channel.guild_id, name=channel.name
                    )
                )
        channels.sort(key=lambda channel: (channel.name.casefold(), channel.channel_id))
        return channels
