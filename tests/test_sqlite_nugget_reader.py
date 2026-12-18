"""The read side (plain SQL) against tables that the write side (SQLAlchemy) created and filled.

This also checks that the read side's SQL still matches the schema in
adapters/driven/sqlalchemy/models.py.
"""

import asyncio
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.nugget_reactions import SqlAlchemyNuggetReactions
from bot.adapters.driven.sqlalchemy.nugget_repository import SqlAlchemyNuggetRepository
from bot.adapters.driven.sqlalchemy.nugget_views import SqlAlchemyNuggetViews
from bot.adapters.driven.sqlite.nugget_reader import SqliteNuggetReader
from bot.core.domain.nugget import NewNugget, NuggetStatus, Reaction
from bot.core.ports.driving.queries.curation import NuggetSummary
from bot.core.ports.driving.queries.learning import NuggetCard

GUILD_ID = 1234567890123456789
CHANNEL_ID = 1234567890123456790
OTHER_CHANNEL_ID = 1234567890123456791
SUBMITTER_ID = 1234567890123456792
MEMBER_ID = 1234567890123456793
OTHER_MEMBER_ID = 1234567890123456794
ADMIN_ID = 1234567890123456795


def run_with_reader(path, steps):
    """Fill the database through the write side, then run steps(write, reader)."""

    async def run():
        database = await Database.open(path)
        reader = await SqliteNuggetReader.open(path)
        try:
            write = Write(database)
            return await steps(write, reader)
        finally:
            await reader.close()
            await database.close()

    return asyncio.run(run())


class Write:
    def __init__(self, database: Database) -> None:
        self.nuggets = SqlAlchemyNuggetRepository(database.sessions)
        self.views = SqlAlchemyNuggetViews(database.sessions)
        self.reactions = SqlAlchemyNuggetReactions(database.sessions)

    async def submit(self, *, channel_id=CHANNEL_ID, title="Tuples", submitted_by=SUBMITTER_ID) -> int:
        return await self.nuggets.add(
            NewNugget(
                guild_id=GUILD_ID,
                channel_id=channel_id,
                title=title,
                body="They are immutable.\nLists are not.",
                submitted_by=submitted_by,
            )
        )

    async def review(self, nugget_id: int, status: NuggetStatus) -> None:
        nugget = await self.nuggets.get(nugget_id)
        await self.nuggets.save_review(replace(nugget, status=status, reviewed_by=ADMIN_ID))

    async def show(self, user_id: int, nugget_id: int, reaction: Reaction | None = None) -> None:
        await self.views.record_shown(user_id=user_id, nugget_id=nugget_id)
        if reaction is not None:
            await self.reactions.record_reaction(user_id=user_id, nugget_id=nugget_id, reaction=reaction)


def test_get_card_shows_a_nugget_the_member_was_shown_with_their_reaction(tmp_path):
    async def steps(write, reader):
        nugget_id = await write.submit()
        await write.review(nugget_id, NuggetStatus.APPROVED)
        not_shown = await reader.get_card(nugget_id=nugget_id, user_id=MEMBER_ID)
        await write.show(MEMBER_ID, nugget_id)
        shown = await reader.get_card(nugget_id=nugget_id, user_id=MEMBER_ID)
        await write.show(OTHER_MEMBER_ID, nugget_id, Reaction.DISLIKE)
        await write.reactions.record_reaction(user_id=MEMBER_ID, nugget_id=nugget_id, reaction=Reaction.LIKE)
        liked = await reader.get_card(nugget_id=nugget_id, user_id=MEMBER_ID)
        unknown = await reader.get_card(nugget_id=404, user_id=MEMBER_ID)
        return nugget_id, not_shown, shown, liked, unknown

    nugget_id, not_shown, shown, liked, unknown = run_with_reader(tmp_path / "bot.db", steps)

    assert not_shown is None
    assert shown == NuggetCard(
        nugget_id=nugget_id,
        channel_id=CHANNEL_ID,
        title="Tuples",
        body="They are immutable.\nLists are not.",
        submitted_by=SUBMITTER_ID,
        reaction=None,
    )
    assert liked == replace(shown, reaction=Reaction.LIKE)  # their own reaction, not the other member's
    assert unknown is None


def test_list_for_channel_counts_views_likes_and_dislikes(tmp_path):
    async def steps(write, reader):
        popular = await write.submit(title="Popular")
        pending = await write.submit(title="Pending")
        await write.submit(channel_id=OTHER_CHANNEL_ID, title="Elsewhere")
        await write.review(popular, NuggetStatus.APPROVED)
        await write.show(MEMBER_ID, popular, Reaction.LIKE)
        await write.show(OTHER_MEMBER_ID, popular, Reaction.DISLIKE)
        await write.show(ADMIN_ID, popular)
        return popular, pending, await reader.list_for_channel(CHANNEL_ID)

    popular, pending, nuggets = run_with_reader(tmp_path / "bot.db", steps)

    assert [n.nugget_id for n in nuggets] == [popular, pending]
    first, second = nuggets
    assert (first.status, first.views, first.likes, first.dislikes) == (NuggetStatus.APPROVED, 3, 1, 1)
    assert (second.status, second.views, second.likes, second.dislikes) == (NuggetStatus.PENDING, 0, 0, 0)
    assert (first.reviewed_by, second.reviewed_by, second.reviewed_at) == (ADMIN_ID, None, None)


def test_list_for_channel_filters_by_status(tmp_path):
    async def steps(write, reader):
        approved, rejected, pending = await write.submit(), await write.submit(), await write.submit()
        await write.review(approved, NuggetStatus.APPROVED)
        await write.review(rejected, NuggetStatus.REJECTED)
        by_status = {
            status: [n.nugget_id for n in await reader.list_for_channel(CHANNEL_ID, status)]
            for status in NuggetStatus
        }
        return (approved, rejected, pending), by_status

    (approved, rejected, pending), by_status = run_with_reader(tmp_path / "bot.db", steps)

    assert by_status == {
        NuggetStatus.APPROVED: [approved],
        NuggetStatus.REJECTED: [rejected],
        NuggetStatus.PENDING: [pending],
    }


def test_list_submitted_by_returns_the_submitters_nuggets_in_every_channel(tmp_path):
    async def steps(write, reader):
        mine = await write.submit()
        await write.submit(submitted_by=MEMBER_ID)
        mine_elsewhere = await write.submit(channel_id=OTHER_CHANNEL_ID)
        return [mine, mine_elsewhere], await reader.list_submitted_by(SUBMITTER_ID)

    expected, nuggets = run_with_reader(tmp_path / "bot.db", steps)

    assert [n.nugget_id for n in nuggets] == expected
    assert {n.submitted_by for n in nuggets} == {SUBMITTER_ID}


def test_get_summary_returns_one_nugget_with_its_review_and_reactions(tmp_path):
    async def steps(write, reader):
        await write.submit(title="Before")
        nugget_id = await write.submit(title="This one")
        await write.review(nugget_id, NuggetStatus.REJECTED)
        await write.show(MEMBER_ID, nugget_id, Reaction.DISLIKE)
        [listed] = [n for n in await reader.list_for_channel(CHANNEL_ID) if n.nugget_id == nugget_id]
        return listed, await reader.get_summary(nugget_id), await reader.get_summary(404)

    listed, nugget, missing = run_with_reader(tmp_path / "bot.db", steps)

    assert nugget == listed
    assert (nugget.title, nugget.status, nugget.reviewed_by, nugget.dislikes) == (
        "This one",
        NuggetStatus.REJECTED,
        ADMIN_ID,
        1,
    )
    assert missing is None


def test_times_are_read_as_utc(tmp_path):
    async def steps(write, reader):
        nugget_id = await write.submit()
        await write.review(nugget_id, NuggetStatus.APPROVED)
        [nugget] = await reader.list_for_channel(CHANNEL_ID)
        return nugget

    before = datetime.now(UTC).replace(microsecond=0)
    nugget: NuggetSummary = run_with_reader(tmp_path / "bot.db", steps)
    after = datetime.now(UTC) + timedelta(seconds=1)

    assert nugget.submitted_at.tzinfo is UTC
    assert before <= nugget.submitted_at <= nugget.reviewed_at <= after


def test_the_read_side_cannot_write(tmp_path):
    async def steps(write, reader):
        await write.submit()
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            await reader._db.execute("DELETE FROM nuggets")
        return await reader.list_for_channel(CHANNEL_ID)

    assert len(run_with_reader(tmp_path / "bot.db", steps)) == 1
