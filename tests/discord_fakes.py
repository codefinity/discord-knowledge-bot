"""Fake discord.py objects, for testing the Discord UI's flows without a connection to Discord."""

from types import SimpleNamespace

import discord

from bot.adapters.driving.discord.ui.contribute import SentDrafts
from main import build_use_cases
from tests.fakes import KNOWLEDGE_CHANNEL_IDS, MODERATOR_CHANNEL_IDS

CAN_POST = ("view_channel", "send_messages", "embed_links")


def fake_guild(guild_id: int = 1, name: str = "Dialectica") -> SimpleNamespace:
    return SimpleNamespace(id=guild_id, name=name, default_role=object(), me=object())


class FakeTextChannel(discord.TextChannel):
    """Passes isinstance(channel, discord.TextChannel), and records what the bot sends there."""

    def __init__(  # without super().__init__, which needs Discord's data
        self,
        channel_id: int,
        *,
        name: str = "moderators",
        guild: SimpleNamespace | None = None,
        everyone_can_view: bool = False,
        granted: tuple[str, ...] = CAN_POST,
    ) -> None:
        self.id = channel_id
        self.name = name
        self.guild = guild if guild is not None else fake_guild()
        self.everyone_can_view = everyone_can_view
        self.granted = granted
        self.sent: list[SimpleNamespace] = []
        self.fail_with: Exception | None = None

    def permissions_for(self, obj):
        if obj is self.guild.default_role:
            return discord.Permissions(view_channel=self.everyone_can_view)
        return discord.Permissions(**dict.fromkeys(self.granted, True))

    async def send(self, content=None, **kwargs):
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append(SimpleNamespace(content=content, **kwargs))


class FakeClient:
    """The parts of KnowledgeClient that the UI uses."""

    def __init__(self, channels=(), *, knowledge_channel_ids=KNOWLEDGE_CHANNEL_IDS, moderator_channel_ids=MODERATOR_CHANNEL_IDS):
        self.channels = {channel.id: channel for channel in channels}
        self.knowledge_channel_ids = knowledge_channel_ids
        self.moderator_channel_ids = moderator_channel_ids
        self.sent_drafts = SentDrafts()
        self.use_cases = None

    def get_channel(self, channel_id):
        return self.channels.get(channel_id)


def connect(platform, store, *channels, moderator_channel_ids=MODERATOR_CHANNEL_IDS) -> FakeClient:
    """A client with the real use cases, as main.py wires them, over the fake driven ports."""
    client = FakeClient(channels, moderator_channel_ids=moderator_channel_ids)
    client.use_cases, _ = build_use_cases(
        platform=platform,
        nuggets=store,
        views=store,
        reactions=store,
        reader=store,
        knowledge_channel_ids=KNOWLEDGE_CHANNEL_IDS,
        moderator_channel_ids=moderator_channel_ids,
        client=client,
    )
    return client


class FakeResponse:
    def __init__(self) -> None:
        self.deferred: dict | None = None
        self.sent: list[tuple[str | None, dict]] = []
        self.modal: discord.ui.Modal | None = None
        self.edited: dict | None = None

    def is_done(self) -> bool:
        return any([self.deferred is not None, self.sent, self.modal is not None, self.edited is not None])

    async def edit_message(self, **kwargs):
        self.edited = kwargs

    async def defer(self, **kwargs):
        self.deferred = kwargs

    async def send_message(self, content=None, **kwargs):
        self.sent.append((content, kwargs))

    async def send_modal(self, modal):
        self.modal = modal


class FakeFollowup:
    def __init__(self) -> None:
        self.sent: list[tuple[str | None, dict]] = []

    async def send(self, content=None, **kwargs):
        self.sent.append((content, kwargs))


class FakeMessage:
    """A message of the bot's, as an interaction with one of its buttons carries it."""

    def __init__(self, message_id: int = 5000, *, embeds=()) -> None:
        self.id = message_id
        self.embeds = list(embeds)


class FakeInteraction:
    """A member's command, click or form, in a channel (not a thread) of a server."""

    def __init__(
        self, client: FakeClient, user_id: int, *, channel_id: int | None = None, message: FakeMessage | None = None
    ) -> None:
        self.client = client
        self.user = SimpleNamespace(id=user_id)
        self.message = message
        self.channel_id = channel_id
        self.channel = None
        self.guild = SimpleNamespace(id=1)
        self.response = FakeResponse()
        self.followup = FakeFollowup()
        self.edits: list[dict] = []

    async def edit_original_response(self, **kwargs):
        self.edits.append(kwargs)
