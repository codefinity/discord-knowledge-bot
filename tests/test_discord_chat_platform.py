"""The Discord adapter for ChatPlatform: what it tells the core about a channel (no Discord)."""

import asyncio
from types import SimpleNamespace

from bot.adapters.driven.discord.chat_platform import DiscordChatPlatform
from bot.core.ports.driven.chat_platform import ChannelInfo
from tests.discord_fakes import FakeTextChannel, fake_guild


def get_text_channel(channels, channel_id):
    client = SimpleNamespace(get_channel=lambda channel_id: channels.get(channel_id))
    return asyncio.run(DiscordChatPlatform(client).get_text_channel(channel_id))


def test_it_says_whether_everyone_in_the_server_can_see_a_channel():
    # The core ignores a moderator channel that @everyone can see.
    guild = fake_guild(7, "Dialectica")
    channels = {
        1: FakeTextChannel(1, name="knowledge", guild=guild, everyone_can_view=True),
        2: FakeTextChannel(2, name="moderators", guild=guild, everyone_can_view=False),
    }

    assert get_text_channel(channels, 1) == ChannelInfo(1, 7, "knowledge", everyone_can_view=True)
    assert get_text_channel(channels, 2) == ChannelInfo(2, 7, "moderators", everyone_can_view=False)


def test_only_text_channels_count():
    assert get_text_channel({3: SimpleNamespace(id=3)}, 3) is None  # such as a voice channel or thread
    assert get_text_channel({}, 4) is None
