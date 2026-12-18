"""The card in each knowledge channel: kept as the newest message, found again after a restart (no Discord)."""

import asyncio
import logging
from types import SimpleNamespace

import pytest

from bot.adapters.driving.discord.ui.channel_card import (
    CARD_DESCRIPTION,
    CARD_TITLE,
    NEEDED_PERMISSIONS,
    ChannelCards,
    card_view,
)
from bot.adapters.driving.discord.ui.learn import learn_custom_id

CHANNEL_ID = 1583410980711305226
BOT_ID = 1111
MEMBER_ID = 2222


class FakeMessage:
    def __init__(self, channel, message_id, author_id, *, custom_ids=(), title=None, description=None):
        self.channel = channel
        self.id = message_id
        self.author = SimpleNamespace(id=author_id)
        self.components = [SimpleNamespace(children=[SimpleNamespace(custom_id=c) for c in custom_ids])]
        self.embeds = [SimpleNamespace(title=title, description=description)] if title else []

    async def delete(self):
        self.channel.messages.remove(self)
        self.channel.deleted.append(self.id)

    async def edit(self, *, embed, view):
        self.embeds = [embed]
        self.channel.edited.append(self.id)


class FakeChannel:
    """A text channel's messages, oldest first, and what the bot did to them."""

    def __init__(self, *, granted=tuple(NEEDED_PERMISSIONS)):
        self.id = CHANNEL_ID
        self.name = "knowledge-nuggets"
        self.guild = SimpleNamespace(me=SimpleNamespace(id=BOT_ID))
        self.granted = set(granted)
        self.messages = []
        self.sent, self.deleted, self.edited = [], [], []
        self.history_reads = 0

    def permissions_for(self, member):
        assert member is self.guild.me
        return SimpleNamespace(**{flag: flag in self.granted for flag in NEEDED_PERMISSIONS})

    async def history(self, *, limit):
        self.history_reads += 1
        for message in list(reversed(self.messages))[:limit]:
            yield message

    def post(self, author_id, **kwargs):
        message = FakeMessage(self, len(self.messages) + len(self.deleted) + 1, author_id, **kwargs)
        self.messages.append(message)
        return message

    def post_card(self, *, title=CARD_TITLE, description=CARD_DESCRIPTION):
        return self.post(BOT_ID, custom_ids=[learn_custom_id(CHANNEL_ID)], title=title, description=description)

    async def send(self, *, embed, view):
        message = self.post(
            BOT_ID, custom_ids=[child.custom_id for child in view.children], title=embed.title, description=embed.description
        )
        self.sent.append(message.id)
        return message

    def newest_is_the_card(self):
        newest = self.messages[-1]
        return newest.author.id == BOT_ID and newest.components[0].children[0].custom_id == learn_custom_id(CHANNEL_ID)


def refresh(channel, cards=None):
    asyncio.run((cards or ChannelCards()).refresh(channel))


def test_the_card_has_a_learn_button_for_its_channel():
    [button] = card_view(CHANNEL_ID).children
    assert button.custom_id == learn_custom_id(CHANNEL_ID)


def test_a_card_is_posted_in_a_channel_without_one():
    channel = FakeChannel()
    channel.post(MEMBER_ID)

    refresh(channel)

    assert len(channel.sent) == 1
    assert channel.newest_is_the_card()
    assert channel.messages[-1].embeds[0].title == CARD_TITLE


def test_a_card_that_is_already_the_newest_message_is_kept():
    channel = FakeChannel()
    channel.post(MEMBER_ID)
    channel.post_card()

    refresh(channel)

    assert (channel.sent, channel.deleted, channel.edited) == ([], [], [])


def test_a_card_under_newer_messages_moves_below_them():
    channel = FakeChannel()
    old_card = channel.post_card()
    channel.post(MEMBER_ID)

    refresh(channel)

    assert channel.deleted == [old_card.id]
    assert channel.newest_is_the_card()
    assert sum(message.author.id == BOT_ID for message in channel.messages) == 1


def test_extra_cards_are_deleted_and_the_newest_kept():
    channel = FakeChannel()
    older = channel.post_card()
    channel.post(MEMBER_ID)
    newest = channel.post_card()

    refresh(channel)

    assert (channel.sent, channel.deleted) == ([], [older.id])
    assert channel.messages[-1] is newest


def test_a_card_with_old_text_is_updated():
    channel = FakeChannel()
    card = channel.post_card(description="Old text.")

    refresh(channel)

    assert channel.edited == [card.id]
    assert card.embeds[0].description == CARD_DESCRIPTION


def test_another_bots_message_with_the_same_button_is_not_the_card():
    channel = FakeChannel()
    channel.post(MEMBER_ID, custom_ids=[learn_custom_id(CHANNEL_ID)], title=CARD_TITLE, description=CARD_DESCRIPTION)

    refresh(channel)

    assert len(channel.sent) == 1


@pytest.mark.parametrize("missing", list(NEEDED_PERMISSIONS))
def test_without_a_permission_nothing_is_done_and_it_is_logged_once(caplog, missing):
    channel = FakeChannel(granted=set(NEEDED_PERMISSIONS) - {missing})
    cards = ChannelCards()

    with caplog.at_level(logging.WARNING):
        refresh(channel, cards)
        refresh(channel, cards)

    assert (channel.history_reads, channel.sent) == (0, [])
    [record] = caplog.records
    assert NEEDED_PERMISSIONS[missing] in record.getMessage()


def test_the_card_moves_once_the_channel_is_quiet():
    channel = FakeChannel()
    channel.post_card()
    cards = ChannelCards(delay=0.2)

    async def conversation():
        for _ in range(3):
            channel.post(MEMBER_ID)
            cards.message_arrived(channel)
            await asyncio.sleep(0.02)
        assert channel.sent == []  # Not while people are still posting.
        await asyncio.sleep(0.5)

    asyncio.run(conversation())

    assert len(channel.sent) == 1
    assert channel.newest_is_the_card()


def test_a_message_posted_while_the_card_moves_moves_it_again():
    channel = FakeChannel()
    cards = ChannelCards(delay=0.01)
    send = channel.send

    async def send_then_someone_posts(**kwargs):
        message = await send(**kwargs)
        if len(channel.sent) == 1:
            channel.post(MEMBER_ID)
            cards.message_arrived(channel)
        return message

    channel.send = send_then_someone_posts

    async def run():
        channel.post(MEMBER_ID)
        cards.message_arrived(channel)
        await asyncio.sleep(0.2)

    asyncio.run(run())

    assert len(channel.sent) == 2
    assert channel.newest_is_the_card()


def test_closing_stops_a_waiting_move():
    channel = FakeChannel()
    cards = ChannelCards(delay=0.05)

    async def run():
        channel.post(MEMBER_ID)
        cards.message_arrived(channel)
        cards.close()
        await asyncio.sleep(0.1)

    asyncio.run(run())

    assert channel.sent == []
