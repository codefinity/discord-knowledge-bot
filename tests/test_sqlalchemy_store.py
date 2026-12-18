"""The write side (SQLAlchemy) against a real SQLite file."""

import asyncio
import sqlite3
from dataclasses import replace

import pytest
from sqlalchemy.exc import IntegrityError

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.nugget_reactions import SqlAlchemyNuggetReactions
from bot.adapters.driven.sqlalchemy.nugget_repository import SqlAlchemyNuggetRepository
from bot.adapters.driven.sqlalchemy.nugget_views import SqlAlchemyNuggetViews
from bot.core.domain.nugget import NewNugget, Nugget, NuggetStatus, Reaction

GUILD_ID = 1234567890123456789  # realistic 19-digit Discord IDs
CHANNEL_ID = 1234567890123456790
OTHER_CHANNEL_ID = 1234567890123456791
MEMBER_ID = 1234567890123456792
OTHER_MEMBER_ID = 1234567890123456793
ADMIN_ID = 1234567890123456794


def new_nugget(channel_id=CHANNEL_ID, title="Tuples are immutable"):
    return NewNugget(
        guild_id=GUILD_ID, channel_id=channel_id, title=title, body="Once made, never changed.", submitted_by=MEMBER_ID
    )


def rows(path, sql):
    with sqlite3.connect(path) as db:
        return db.execute(sql).fetchall()


class Store:
    """The write side's three repositories over one database, as main.py wires them."""

    def __init__(self, database: Database) -> None:
        self.database = database
        self.nuggets = SqlAlchemyNuggetRepository(database.sessions)
        self.views = SqlAlchemyNuggetViews(database.sessions)
        self.reactions = SqlAlchemyNuggetReactions(database.sessions)

    async def approve(self, nugget_id: int) -> None:
        nugget = await self.nuggets.get(nugget_id)
        assert nugget is not None
        assert await self.nuggets.save_review(replace(nugget, status=NuggetStatus.APPROVED, reviewed_by=ADMIN_ID))


def scenario(path, steps):
    """Run steps(store) against the database file, and return what it returns."""

    async def run():
        database = await Database.open(path)
        try:
            return await steps(Store(database))
        finally:
            await database.close()

    return asyncio.run(run())


def test_add_saves_a_pending_nugget_with_a_submission_time(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        first = await store.nuggets.add(new_nugget())
        second = await store.nuggets.add(new_nugget())
        return first, second, await store.nuggets.get(first)

    first, second, saved = scenario(path, steps)

    assert second > first
    assert saved == Nugget(
        nugget_id=first,
        guild_id=GUILD_ID,
        channel_id=CHANNEL_ID,
        title="Tuples are immutable",
        body="Once made, never changed.",
        submitted_by=MEMBER_ID,
        status=NuggetStatus.PENDING,
        reviewed_by=None,
    )
    [(status, submitted_at, reviewed_at)] = rows(
        path, f"SELECT status, submitted_at, reviewed_at FROM nuggets WHERE id = {first}"
    )
    assert (status, reviewed_at) == ("pending", None)
    assert submitted_at is not None


def test_get_returns_none_for_an_unknown_nugget(tmp_path):
    async def steps(store):
        return await store.nuggets.get(404)

    assert scenario(tmp_path / "bot.db", steps) is None


def test_save_review_records_the_reviewer_and_time_once(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        nugget_id = await store.nuggets.add(new_nugget())
        pending = await store.nuggets.get(nugget_id)
        first = await store.nuggets.save_review(replace(pending, status=NuggetStatus.APPROVED, reviewed_by=ADMIN_ID))
        second = await store.nuggets.save_review(
            replace(pending, status=NuggetStatus.REJECTED, reviewed_by=OTHER_MEMBER_ID)
        )
        return nugget_id, first, second, await store.nuggets.get(nugget_id)

    nugget_id, first, second, saved = scenario(path, steps)

    assert (first, second) == (True, False)
    assert (saved.status, saved.reviewed_by) == (NuggetStatus.APPROVED, ADMIN_ID)
    [(reviewed_at,)] = rows(path, f"SELECT reviewed_at FROM nuggets WHERE id = {nugget_id}")
    assert reviewed_at is not None


def test_next_unseen_gives_the_channels_approved_nuggets_in_order_skipping_those_shown(tmp_path):
    async def steps(store):
        pending = await store.nuggets.add(new_nugget())
        first = await store.nuggets.add(new_nugget())
        elsewhere = await store.nuggets.add(new_nugget(channel_id=OTHER_CHANNEL_ID))
        second = await store.nuggets.add(new_nugget())
        for nugget_id in (first, elsewhere, second):
            await store.approve(nugget_id)

        async def next_id(user_id=MEMBER_ID):
            nugget = await store.nuggets.next_unseen(channel_id=CHANNEL_ID, user_id=user_id)
            return nugget.nugget_id if nugget is not None else None

        before = await next_id()
        await store.views.record_shown(user_id=MEMBER_ID, nugget_id=first)
        after_first = await next_id()
        other_member = await next_id(OTHER_MEMBER_ID)
        await store.views.record_shown(user_id=MEMBER_ID, nugget_id=second)
        return pending, first, second, before, after_first, other_member, await next_id()

    pending, first, second, before, after_first, other_member, at_the_end = scenario(tmp_path / "bot.db", steps)

    assert (before, after_first, other_member, at_the_end) == (first, second, first, None)


def test_record_shown_records_a_nugget_once_per_member(tmp_path):
    async def steps(store):
        nugget_id = await store.nuggets.add(new_nugget())
        shown_before = await store.views.was_shown(user_id=MEMBER_ID, nugget_id=nugget_id)
        first = await store.views.record_shown(user_id=MEMBER_ID, nugget_id=nugget_id)
        again = await store.views.record_shown(user_id=MEMBER_ID, nugget_id=nugget_id)
        other = await store.views.record_shown(user_id=OTHER_MEMBER_ID, nugget_id=nugget_id)
        shown_after = await store.views.was_shown(user_id=MEMBER_ID, nugget_id=nugget_id)
        return shown_before, first, again, other, shown_after

    assert scenario(tmp_path / "bot.db", steps) == (False, True, False, True, True)


def test_two_clicks_at_once_record_a_nugget_only_once(tmp_path):
    async def steps(store):
        nugget_id = await store.nuggets.add(new_nugget())
        return await asyncio.gather(
            *(store.views.record_shown(user_id=MEMBER_ID, nugget_id=nugget_id) for _ in range(5))
        )

    assert sorted(scenario(tmp_path / "bot.db", steps)) == [False, False, False, False, True]


def test_record_reaction_keeps_one_reaction_per_member_and_nugget(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        nugget_id = await store.nuggets.add(new_nugget())
        await store.views.record_shown(user_id=MEMBER_ID, nugget_id=nugget_id)
        await store.reactions.record_reaction(user_id=MEMBER_ID, nugget_id=nugget_id, reaction=Reaction.LIKE)
        await store.reactions.record_reaction(user_id=MEMBER_ID, nugget_id=nugget_id, reaction=Reaction.DISLIKE)

    scenario(path, steps)

    [(user_id, reaction, reacted_at)] = rows(path, "SELECT user_id, reaction, reacted_at FROM nugget_reactions")
    assert (user_id, reaction) == (MEMBER_ID, "dislike")
    assert reacted_at is not None


def test_the_database_refuses_a_reaction_to_a_nugget_the_member_was_not_shown(tmp_path):
    async def steps(store):
        nugget_id = await store.nuggets.add(new_nugget())
        with pytest.raises(IntegrityError):
            await store.reactions.record_reaction(user_id=MEMBER_ID, nugget_id=nugget_id, reaction=Reaction.LIKE)

    scenario(tmp_path / "bot.db", steps)


def test_the_database_refuses_a_nugget_with_a_review_but_no_reviewer(tmp_path):
    path = tmp_path / "bot.db"
    scenario(path, lambda store: store.nuggets.add(new_nugget()))

    with pytest.raises(sqlite3.IntegrityError), sqlite3.connect(path) as db:
        db.execute("UPDATE nuggets SET status = 'approved'")


def test_opening_an_existing_database_keeps_its_rows(tmp_path):
    path = tmp_path / "bot.db"
    scenario(path, lambda store: store.nuggets.add(new_nugget()))
    scenario(path, lambda store: store.nuggets.add(new_nugget()))

    assert rows(path, "SELECT COUNT(*) FROM nuggets") == [(2,)]
