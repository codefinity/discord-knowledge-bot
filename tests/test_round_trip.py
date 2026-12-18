"""Every feature end to end, through main.build_use_cases, on the real database adapters.

Commands go through the write side (SQLAlchemy) and queries through the read
side (plain SQL), on one SQLite file, as when the bot runs. Only Discord is faked.
"""

import asyncio

import pytest

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.nugget_reactions import SqlAlchemyNuggetReactions
from bot.adapters.driven.sqlalchemy.nugget_repository import SqlAlchemyNuggetRepository
from bot.adapters.driven.sqlalchemy.nugget_views import SqlAlchemyNuggetViews
from bot.adapters.driven.sqlite.nugget_reader import SqliteNuggetReader
from bot.core.domain.errors import NuggetNotShown
from bot.core.domain.nugget import NuggetStatus, Reaction, Verdict
from bot.core.ports.driving.commands.curation import ReviewNuggetRequest, SubmitNuggetRequest
from bot.core.ports.driving.commands.learning import ReactToNuggetRequest, ShowNextNuggetRequest
from bot.core.ports.driving.queries.curation import ListChannelNuggetsRequest, ListMyNuggetsRequest
from bot.core.ports.driving.queries.learning import GetNuggetCardRequest
from main import build_use_cases
from tests.fakes import (
    ADMIN_ID,
    CHANNEL_ID,
    KNOWLEDGE_CHANNEL_IDS,
    MODERATOR_CHANNEL_IDS,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    OTHER_MEMBER_ID,
    FakeChatPlatform,
)


def test_submit_approve_learn_and_react(tmp_path):
    async def run():
        path = tmp_path / "bot.db"
        database = await Database.open(path)
        reader = await SqliteNuggetReader.open(path)
        try:
            bot, api = build_use_cases(
                platform=FakeChatPlatform(),
                nuggets=SqlAlchemyNuggetRepository(database.sessions),
                views=SqlAlchemyNuggetViews(database.sessions),
                reactions=SqlAlchemyNuggetReactions(database.sessions),
                reader=reader,
                knowledge_channel_ids=KNOWLEDGE_CHANNEL_IDS,
                moderator_channel_ids=MODERATOR_CHANNEL_IDS,
            )

            # The API: a member submits two nuggets for one channel and one for another.
            async def submit(channel_id, title):
                request = SubmitNuggetRequest(actor_id=OTHER_MEMBER_ID, channel_id=channel_id, title=title, body="…")
                return await api.submit_nugget.execute(request)

            first = await submit(CHANNEL_ID, "First")
            rejected = await submit(CHANNEL_ID, "Rejected")
            elsewhere = await submit(OTHER_CHANNEL_ID, "Elsewhere")
            pending = await api.list_channel_nuggets.execute(
                ListChannelNuggetsRequest(actor_id=ADMIN_ID, channel_id=CHANNEL_ID, status=NuggetStatus.PENDING)
            )
            assert [n.nugget_id for n in pending] == [first, rejected]

            # An approver approves two, and rejects one.
            for nugget_id, verdict in [(first, Verdict.APPROVE), (rejected, Verdict.REJECT), (elsewhere, Verdict.APPROVE)]:
                await api.review_nugget.execute(ReviewNuggetRequest(actor_id=ADMIN_ID, nugget_id=nugget_id, verdict=verdict))

            # Discord: a member clicks Learn in CHANNEL: only its approved nugget, once.
            learn = ShowNextNuggetRequest(user_id=MEMBER_ID, channel_id=CHANNEL_ID)
            assert await bot.show_next_nugget.execute(learn) == first
            assert await bot.show_next_nugget.execute(learn) is None

            # They react from the card, and change their mind.
            card = GetNuggetCardRequest(user_id=MEMBER_ID, nugget_id=first)
            assert (await bot.get_nugget_card.execute(card)).reaction is None
            for reaction in (Reaction.LIKE, Reaction.DISLIKE):
                await bot.react_to_nugget.execute(ReactToNuggetRequest(user_id=MEMBER_ID, nugget_id=first, reaction=reaction))
            assert (await bot.get_nugget_card.execute(card)).reaction is Reaction.DISLIKE
            with pytest.raises(NuggetNotShown):
                await bot.react_to_nugget.execute(
                    ReactToNuggetRequest(user_id=MEMBER_ID, nugget_id=elsewhere, reaction=Reaction.LIKE)
                )

            # The submitter follows their nuggets: reviews, views and reactions.
            mine = await api.list_my_nuggets.execute(ListMyNuggetsRequest(actor_id=OTHER_MEMBER_ID))
            return [(n.nugget_id, n.status, n.reviewed_by, n.views, n.likes, n.dislikes) for n in mine]
        finally:
            await reader.close()
            await database.close()

    first, rejected, elsewhere = 1, 2, 3
    assert asyncio.run(run()) == [
        (first, NuggetStatus.APPROVED, ADMIN_ID, 1, 0, 1),
        (rejected, NuggetStatus.REJECTED, ADMIN_ID, 0, 0, 0),
        (elsewhere, NuggetStatus.APPROVED, ADMIN_ID, 0, 0, 0),
    ]
