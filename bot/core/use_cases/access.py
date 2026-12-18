"""Checks shared by the use cases: which channels hold nuggets, and who may see or review them.

Every check asks Discord through ChatPlatform when it runs, because Discord
owns servers, channels and permissions. The checks live here, in the core,
and not in the driving adapters: a button or an API route alone proves nothing.
"""

from bot.core.domain.errors import CannotViewChannel, NotAKnowledgeChannel, NotAnApprover
from bot.core.ports.driven.chat_platform import ChannelInfo, ChatPlatform


async def moderator_channel(
    platform: ChatPlatform, moderator_channel_ids: frozenset[int], guild_id: int
) -> ChannelInfo | None:
    """Return the server's moderator channel, or None if it has none.

    That is the first, by ID, of the channels in MODERATOR_CHANNEL_IDS that is
    in the server, that the bot can see, and that @everyone cannot see. A
    moderator channel every member can see is ignored: otherwise a mistake in
    its permissions would let every member approve nuggets.
    """
    for channel_id in sorted(moderator_channel_ids):
        channel = await platform.get_text_channel(channel_id)
        if channel is not None and channel.guild_id == guild_id and not channel.everyone_can_view:
            return channel
    return None


async def is_approver(
    platform: ChatPlatform,
    moderator_channel_ids: frozenset[int],
    *,
    guild_id: int,
    channel_id: int,
    user_id: int,
) -> bool:
    """Whether the user may review the nuggets of a channel in the server (the user's "moderator").

    Approvers are the members who can see the server's moderator channel, where
    the review cards are, and the members with the Manage Server permission.
    """
    access = await platform.member_access(guild_id=guild_id, channel_id=channel_id, user_id=user_id)
    if access.can_manage_server:
        return True
    moderators = await moderator_channel(platform, moderator_channel_ids, guild_id)
    if moderators is None:
        return False
    access = await platform.member_access(
        guild_id=guild_id, channel_id=moderators.channel_id, user_id=user_id
    )
    return access.can_view_channel


async def require_knowledge_channel(
    platform: ChatPlatform, knowledge_channel_ids: frozenset[int], channel_id: int
) -> ChannelInfo:
    """Return the channel if it is a knowledge channel the bot can see, or raise NotAKnowledgeChannel."""
    if channel_id not in knowledge_channel_ids:
        raise NotAKnowledgeChannel
    channel = await platform.get_text_channel(channel_id)
    if channel is None:
        raise NotAKnowledgeChannel
    return channel


async def require_viewer(platform: ChatPlatform, channel: ChannelInfo, user_id: int) -> None:
    """Raise CannotViewChannel unless the user is in the channel's server and can see it."""
    access = await platform.member_access(
        guild_id=channel.guild_id, channel_id=channel.channel_id, user_id=user_id
    )
    if not access.can_view_channel:
        raise CannotViewChannel


async def require_approver(
    platform: ChatPlatform,
    moderator_channel_ids: frozenset[int],
    *,
    guild_id: int,
    channel_id: int,
    user_id: int,
) -> None:
    """Raise NotAnApprover unless the user may review the nuggets of the channel (see is_approver)."""
    if not await is_approver(
        platform, moderator_channel_ids, guild_id=guild_id, channel_id=channel_id, user_id=user_id
    ):
        raise NotAnApprover
