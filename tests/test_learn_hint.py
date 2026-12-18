"""The /learn hint: who gets it, how often, and what it says (no Discord)."""

import asyncio
import logging
from types import SimpleNamespace

import discord
import pytest

from bot.adapters.driving.discord.ui.channel_card import NEEDED_PERMISSIONS
from bot.adapters.driving.discord.ui.learn_hint import (
    HINT_COOLDOWN,
    HINT_LIFETIME,
    HINT_TITLE,
    LEARN_COMMAND,
    LearnHints,
    hint_embed,
)

CHANNEL_ID = 1583410980711305226
OTHER_CHANNEL_ID = 1583411250690523136
MEMBER_ID = 2222
OTHER_MEMBER_ID = 3333
LEARN_MENTION = "</learn:1234567890>"


class FakeChannel(discord.TextChannel):
    """Passes isinstance(channel, discord.TextChannel) without a connection to Discord."""

    def __init__(self, channel_id=CHANNEL_ID, *, granted=tuple(NEEDED_PERMISSIONS)):  # without super().__init__, which needs Discord data
        self.id = channel_id
        self.guild = SimpleNamespace(me=SimpleNamespace(id=1111))
        self.granted = set(granted)

    def permissions_for(self, member):
        return SimpleNamespace(**{flag: flag in self.granted for flag in NEEDED_PERMISSIONS})


class FakeMessage:
    def __init__(self, channel, author_id=MEMBER_ID, *, bot=False, webhook_id=None, type=discord.MessageType.default):
        self.channel = channel
        self.author = SimpleNamespace(id=author_id, bot=bot, mention=f"<@{author_id}>")
        self.webhook_id = webhook_id
        self.type = type
        self.replies = []

    async def reply(self, content=None, **kwargs):
        self.replies.append(kwargs)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def offer(hints, message):
    asyncio.run(hints.offer(message))
    return message.replies


def test_a_member_who_writes_gets_the_hint_without_a_ping_and_it_disappears():
    hints = LearnHints()
    hints.learn_command = LEARN_MENTION

    [reply] = offer(hints, FakeMessage(FakeChannel()))

    assert reply["mention_author"] is False
    assert reply["delete_after"] == HINT_LIFETIME
    embed = reply["embed"]
    assert embed.title == HINT_TITLE
    assert f"<@{MEMBER_ID}>" in embed.description
    assert LEARN_MENTION in embed.description  # members can click it


def test_the_hint_names_learn_plainly_until_discord_gives_its_id():
    assert LEARN_COMMAND in hint_embed("<@1>").description
    assert LEARN_COMMAND == "`/learn`"


def test_a_member_gets_the_hint_once_a_day_per_channel():
    clock = Clock()
    hints = LearnHints(clock=clock)
    channel, other_channel = FakeChannel(), FakeChannel(OTHER_CHANNEL_ID)

    assert len(offer(hints, FakeMessage(channel))) == 1
    clock.now += HINT_COOLDOWN - 1
    assert offer(hints, FakeMessage(channel)) == []  # still within the day
    assert len(offer(hints, FakeMessage(other_channel))) == 1  # another channel
    assert len(offer(hints, FakeMessage(channel, OTHER_MEMBER_ID))) == 1  # another member
    clock.now += 1
    assert len(offer(hints, FakeMessage(channel))) == 1  # a day later


@pytest.mark.parametrize(
    "message",
    [
        {"bot": True},
        {"webhook_id": 42},
        {"type": discord.MessageType.pins_add},
        {"type": discord.MessageType.new_member},
    ],
    ids=["a bot", "a webhook", "a pin notice", "a join notice"],
)
def test_bots_webhooks_and_system_messages_get_no_hint(message):
    assert offer(LearnHints(), FakeMessage(FakeChannel(), **message)) == []


def test_a_reply_to_someone_gets_the_hint():
    assert len(offer(LearnHints(), FakeMessage(FakeChannel(), type=discord.MessageType.reply))) == 1


@pytest.mark.parametrize("missing", list(NEEDED_PERMISSIONS))
def test_no_hint_without_the_permissions_to_post(missing):
    channel = FakeChannel(granted=set(NEEDED_PERMISSIONS) - {missing})
    assert offer(LearnHints(), FakeMessage(channel)) == []


def test_a_discord_failure_is_logged_not_raised(caplog):
    message = FakeMessage(FakeChannel())

    async def refuse(content=None, **kwargs):
        raise discord.HTTPException(SimpleNamespace(status=500, reason="Server Error"), "boom")

    message.reply = refuse
    with caplog.at_level(logging.WARNING):
        asyncio.run(LearnHints().offer(message))

    assert "Could not reply with the /learn hint" in caplog.text


def test_expired_entries_are_forgotten_when_many_are_remembered(monkeypatch):
    monkeypatch.setattr("bot.adapters.driving.discord.ui.learn_hint.FORGET_AFTER", 3)
    clock = Clock()
    hints = LearnHints(clock=clock)
    channel = FakeChannel()
    for member_id in (1, 2, 3):
        offer(hints, FakeMessage(channel, member_id))
    clock.now += HINT_COOLDOWN

    offer(hints, FakeMessage(channel, 4))

    assert set(hints._hinted_at) == {(CHANNEL_ID, 4)}
