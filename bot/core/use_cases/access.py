"""Checks shared by the use cases: which channels hold nuggets, and who may see or review them.

Every check asks Discord through ChatPlatform when it runs, because Discord
owns servers, channels and permissions. The checks live here, in the core,
and not in the driving adapters: a button or an API route alone proves nothing.
"""

from bot.core.domain.errors import CannotViewChannel, NotAKnowledgeChannel, NotAnApprover
from bot.core.ports.driven.chat_platform import ChannelInfo, ChatPlatform, MemberAccess


def is_approver(access: MemberAccess) -> bool:
    """An approver is a member with the Manage Server permission (the user's "admin")."""
    return access.can_manage_server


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
    platform: ChatPlatform, *, guild_id: int, channel_id: int, user_id: int
) -> None:
    """Raise NotAnApprover unless the user may approve nuggets in the server."""
    access = await platform.member_access(guild_id=guild_id, channel_id=channel_id, user_id=user_id)
    if not is_approver(access):
        raise NotAnApprover
