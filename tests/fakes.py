"""Fake driven ports, for testing use cases without Discord or a database."""

from collections.abc import Callable
from datetime import UTC, datetime

from bot.core.domain.nugget import NewNugget, Nugget, NuggetStatus, Reaction
from bot.core.ports.driven.chat_platform import NO_ACCESS, ChannelInfo, ChatPlatform, MemberAccess
from bot.core.ports.driven.nugget_reactions import NuggetReactions
from bot.core.ports.driven.nugget_reader import NuggetReader
from bot.core.ports.driven.nugget_repository import NuggetRepository
from bot.core.ports.driven.nugget_views import NuggetViews
from bot.core.ports.driving.queries.curation import NuggetSummary
from bot.core.ports.driving.queries.learning import NuggetCard

GUILD_ID = 1
OTHER_GUILD_ID = 2
CHANNEL_ID = 10  # a knowledge channel everyone can see
OTHER_CHANNEL_ID = 11  # another knowledge channel in the same server
HIDDEN_CHANNEL_ID = 12  # a knowledge channel MEMBER and OTHER_MEMBER cannot see
GONE_CHANNEL_ID = 13  # a knowledge channel in .env that the bot cannot see (deleted)
PLAIN_CHANNEL_ID = 20  # a text channel that is not a knowledge channel
ELSEWHERE_CHANNEL_ID = 30  # a knowledge channel in OTHER_GUILD
KNOWLEDGE_CHANNEL_IDS = frozenset(
    {CHANNEL_ID, OTHER_CHANNEL_ID, HIDDEN_CHANNEL_ID, GONE_CHANNEL_ID, ELSEWHERE_CHANNEL_ID}
)
MODERATOR_CHANNEL_ID = 40  # GUILD's moderator channel: only MODERATOR (and the bot) can see it
ELSEWHERE_MODERATOR_CHANNEL_ID = 41  # OTHER_GUILD's moderator channel: only OTHER_MODERATOR can see it
MODERATOR_CHANNEL_IDS = frozenset({MODERATOR_CHANNEL_ID, ELSEWHERE_MODERATOR_CHANNEL_ID})

MEMBER_ID = 100
OTHER_MEMBER_ID = 101
ADMIN_ID = 900  # has Manage Server in GUILD
MODERATOR_ID = 500  # can see GUILD's moderator channel, without Manage Server
OTHER_MODERATOR_ID = 501  # can see OTHER_GUILD's moderator channel only
OTHER_ADMIN_ID = 901  # has Manage Server in OTHER_GUILD only
STRANGER_ID = 999  # in no server the bot is in

SUBMITTED_AT = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
REVIEWED_AT = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)


class FakeChatPlatform(ChatPlatform):
    """Discord as a few collections: the text channels the bot sees, who is in each server, and who sees what."""

    def __init__(self) -> None:
        self.channels: dict[int, ChannelInfo] = {
            CHANNEL_ID: ChannelInfo(CHANNEL_ID, GUILD_ID, "python", everyone_can_view=True),
            OTHER_CHANNEL_ID: ChannelInfo(OTHER_CHANNEL_ID, GUILD_ID, "Algorithms", everyone_can_view=True),
            HIDDEN_CHANNEL_ID: ChannelInfo(HIDDEN_CHANNEL_ID, GUILD_ID, "staff-tips", everyone_can_view=False),
            PLAIN_CHANNEL_ID: ChannelInfo(PLAIN_CHANNEL_ID, GUILD_ID, "general", everyone_can_view=True),
            ELSEWHERE_CHANNEL_ID: ChannelInfo(ELSEWHERE_CHANNEL_ID, OTHER_GUILD_ID, "rust", everyone_can_view=True),
            MODERATOR_CHANNEL_ID: ChannelInfo(MODERATOR_CHANNEL_ID, GUILD_ID, "moderators", everyone_can_view=False),
            ELSEWHERE_MODERATOR_CHANNEL_ID: ChannelInfo(
                ELSEWHERE_MODERATOR_CHANNEL_ID, OTHER_GUILD_ID, "mods", everyone_can_view=False
            ),
        }
        self.members: dict[int, set[int]] = {  # server ID -> its members
            GUILD_ID: {MEMBER_ID, OTHER_MEMBER_ID, ADMIN_ID, MODERATOR_ID},
            OTHER_GUILD_ID: {MEMBER_ID, OTHER_ADMIN_ID, OTHER_MODERATOR_ID},
        }
        self.hidden_from: dict[int, set[int]] = {  # channel ID -> members who cannot see it
            HIDDEN_CHANNEL_ID: {MEMBER_ID, OTHER_MEMBER_ID},
        }
        self.only_for: dict[int, set[int]] = {  # channel ID -> the only members who can see it
            MODERATOR_CHANNEL_ID: {MODERATOR_ID},
            ELSEWHERE_MODERATOR_CHANNEL_ID: {OTHER_MODERATOR_ID},
        }
        self.server_managers: set[tuple[int, int]] = {(GUILD_ID, ADMIN_ID), (OTHER_GUILD_ID, OTHER_ADMIN_ID)}

    async def get_text_channel(self, channel_id):
        return self.channels.get(channel_id)

    async def member_access(self, *, guild_id, channel_id, user_id):
        if user_id not in self.members.get(guild_id, set()):
            return NO_ACCESS
        channel = self.channels.get(channel_id)
        return MemberAccess(
            can_view_channel=(
                channel is not None
                and channel.guild_id == guild_id
                and user_id not in self.hidden_from.get(channel_id, set())
                and user_id in self.only_for.get(channel_id, {user_id})
            ),
            can_manage_server=(guild_id, user_id) in self.server_managers,
        )


class FakeStore(NuggetRepository, NuggetViews, NuggetReactions, NuggetReader):
    """The database as dictionaries, behind both the write side's ports and the read side's."""

    def __init__(self) -> None:
        self.nuggets: dict[int, Nugget] = {}
        self.views: set[tuple[int, int]] = set()  # (user ID, nugget ID)
        self.reactions: dict[tuple[int, int], Reaction] = {}  # (user ID, nugget ID) -> reaction
        # Let a test act just before a step, as another request would.
        self.before_record_shown: Callable[[int, int], None] = lambda user_id, nugget_id: None
        self.before_save_review: Callable[[Nugget], None] = lambda nugget: None
        self._last_id = 0

    # --- Write side ---

    async def add(self, nugget: NewNugget) -> int:
        self._last_id += 1
        self.nuggets[self._last_id] = Nugget(
            nugget_id=self._last_id,
            guild_id=nugget.guild_id,
            channel_id=nugget.channel_id,
            title=nugget.title,
            body=nugget.body,
            submitted_by=nugget.submitted_by,
            status=NuggetStatus.PENDING,
            reviewed_by=None,
        )
        return self._last_id

    async def get(self, nugget_id):
        return self.nuggets.get(nugget_id)

    async def save_review(self, nugget):
        self.before_save_review(nugget)
        if self.nuggets[nugget.nugget_id].status is not NuggetStatus.PENDING:
            return False
        self.nuggets[nugget.nugget_id] = nugget
        return True

    async def next_unseen(self, *, channel_id, user_id):
        for nugget_id in sorted(self.nuggets):
            nugget = self.nuggets[nugget_id]
            if (
                nugget.channel_id == channel_id
                and nugget.status is NuggetStatus.APPROVED
                and (user_id, nugget_id) not in self.views
            ):
                return nugget
        return None

    async def record_shown(self, *, user_id, nugget_id):
        self.before_record_shown(user_id, nugget_id)
        if (user_id, nugget_id) in self.views:
            return False
        self.views.add((user_id, nugget_id))
        return True

    async def was_shown(self, *, user_id, nugget_id):
        return (user_id, nugget_id) in self.views

    async def record_reaction(self, *, user_id, nugget_id, reaction):
        assert (user_id, nugget_id) in self.views, "the database refuses reactions to nuggets not shown"
        self.reactions[(user_id, nugget_id)] = reaction

    # --- Read side ---

    async def get_card(self, *, nugget_id, user_id):
        nugget = self.nuggets.get(nugget_id)
        if nugget is None or (user_id, nugget_id) not in self.views:
            return None
        return NuggetCard(
            nugget_id=nugget_id,
            channel_id=nugget.channel_id,
            title=nugget.title,
            body=nugget.body,
            submitted_by=nugget.submitted_by,
            reaction=self.reactions.get((user_id, nugget_id)),
        )

    async def get_summary(self, nugget_id):
        nugget = self.nuggets.get(nugget_id)
        return self._summary(nugget) if nugget is not None else None

    async def list_for_channel(self, channel_id, status=None):
        return [
            self._summary(nugget)
            for nugget_id, nugget in sorted(self.nuggets.items())
            if nugget.channel_id == channel_id and (status is None or nugget.status is status)
        ]

    async def list_submitted_by(self, user_id):
        return [
            self._summary(nugget)
            for nugget_id, nugget in sorted(self.nuggets.items())
            if nugget.submitted_by == user_id
        ]

    def _summary(self, nugget: Nugget) -> NuggetSummary:
        reactions = [r for (_, n), r in self.reactions.items() if n == nugget.nugget_id]
        return NuggetSummary(
            nugget_id=nugget.nugget_id,
            guild_id=nugget.guild_id,
            channel_id=nugget.channel_id,
            title=nugget.title,
            body=nugget.body,
            status=nugget.status,
            submitted_by=nugget.submitted_by,
            submitted_at=SUBMITTED_AT,
            reviewed_by=nugget.reviewed_by,
            reviewed_at=REVIEWED_AT if nugget.reviewed_by is not None else None,
            views=sum(1 for (_, n) in self.views if n == nugget.nugget_id),
            likes=reactions.count(Reaction.LIKE),
            dislikes=reactions.count(Reaction.DISLIKE),
        )


def add_nugget(
    store: FakeStore,
    *,
    channel_id: int = CHANNEL_ID,
    status: NuggetStatus = NuggetStatus.APPROVED,
    title: str = "A nugget",
    body: str = "Something worth knowing.",
    submitted_by: int = OTHER_MEMBER_ID,
    guild_id: int = GUILD_ID,
) -> int:
    """Put a nugget in the store, approved by ADMIN unless a status says otherwise, and return its ID."""
    store._last_id += 1
    nugget_id = store._last_id
    store.nuggets[nugget_id] = Nugget(
        nugget_id=nugget_id,
        guild_id=guild_id,
        channel_id=channel_id,
        title=title,
        body=body,
        submitted_by=submitted_by,
        status=status,
        reviewed_by=None if status is NuggetStatus.PENDING else ADMIN_ID,
    )
    return nugget_id
