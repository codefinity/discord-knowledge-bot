"""Reads nuggets with plain SQL (read side; driven adapter for the NuggetReader port).

The queries read the tables the write side defines in
adapters/driven/sqlalchemy/models.py, and build read models straight from the
rows. The connection is opened with PRAGMA query_only, so SQLite itself refuses
any write that slips in here.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Self

import aiosqlite

from bot.core.domain.nugget import NuggetStatus, Reaction
from bot.core.ports.driven.nugget_reader import NuggetReader
from bot.core.ports.driving.queries.curation import NuggetSummary
from bot.core.ports.driving.queries.learning import NuggetCard

# A nugget the member has been shown (the JOIN on nugget_views), with their reaction if any.
_CARD_SQL = """
SELECT n.id, n.channel_id, n.title, n.body, n.submitted_by, r.reaction
FROM nuggets AS n
JOIN nugget_views AS v
    ON v.nugget_id = n.id AND v.user_id = :user_id
LEFT JOIN nugget_reactions AS r
    ON r.nugget_id = n.id AND r.user_id = :user_id
WHERE n.id = :nugget_id
"""

# Column order matches NuggetSummary's fields; _to_summary relies on it.
_SUMMARY_SQL = """
SELECT
    n.id, n.guild_id, n.channel_id, n.title, n.body, n.status,
    n.submitted_by, n.submitted_at, n.reviewed_by, n.reviewed_at,
    (SELECT COUNT(*) FROM nugget_views AS v WHERE v.nugget_id = n.id) AS views,
    (SELECT COUNT(*) FROM nugget_reactions AS r
        WHERE r.nugget_id = n.id AND r.reaction = 'like') AS likes,
    (SELECT COUNT(*) FROM nugget_reactions AS r
        WHERE r.nugget_id = n.id AND r.reaction = 'dislike') AS dislikes
FROM nuggets AS n
"""

_CHANNEL_SQL = (
    _SUMMARY_SQL
    + "WHERE n.channel_id = :channel_id AND (:status IS NULL OR n.status = :status)\nORDER BY n.id"
)
_SUBMITTER_SQL = _SUMMARY_SQL + "WHERE n.submitted_by = :user_id\nORDER BY n.id"
_ONE_SQL = _SUMMARY_SQL + "WHERE n.id = :nugget_id"


class SqliteNuggetReader(NuggetReader):
    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._db = connection

    @classmethod
    async def open(cls, path: Path | str) -> Self:
        """Open the database file for reading. The write side must have created its tables first."""
        connection = await aiosqlite.connect(path)
        try:
            await connection.execute("PRAGMA query_only = ON")
        except BaseException:
            await connection.close()
            raise
        return cls(connection)

    async def close(self) -> None:
        await self._db.close()

    async def get_card(self, *, nugget_id: int, user_id: int) -> NuggetCard | None:
        async with self._db.execute(_CARD_SQL, {"nugget_id": nugget_id, "user_id": user_id}) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return None
        nugget_id, channel_id, title, body, submitted_by, reaction = row
        return NuggetCard(
            nugget_id=nugget_id,
            channel_id=channel_id,
            title=title,
            body=body,
            submitted_by=submitted_by,
            reaction=Reaction(reaction) if reaction is not None else None,
        )

    async def get_summary(self, nugget_id: int) -> NuggetSummary | None:
        async with self._db.execute(_ONE_SQL, {"nugget_id": nugget_id}) as cursor:
            row = await cursor.fetchone()
        return _to_summary(row) if row is not None else None

    async def list_for_channel(
        self, channel_id: int, status: NuggetStatus | None = None
    ) -> list[NuggetSummary]:
        parameters = {"channel_id": channel_id, "status": status.value if status is not None else None}
        async with self._db.execute(_CHANNEL_SQL, parameters) as cursor:
            rows = await cursor.fetchall()
        return [_to_summary(row) for row in rows]

    async def list_submitted_by(self, user_id: int) -> list[NuggetSummary]:
        async with self._db.execute(_SUBMITTER_SQL, {"user_id": user_id}) as cursor:
            rows = await cursor.fetchall()
        return [_to_summary(row) for row in rows]


def _to_summary(row: aiosqlite.Row | tuple) -> NuggetSummary:
    (
        nugget_id,
        guild_id,
        channel_id,
        title,
        body,
        status,
        submitted_by,
        submitted_at,
        reviewed_by,
        reviewed_at,
        views,
        likes,
        dislikes,
    ) = row
    return NuggetSummary(
        nugget_id=nugget_id,
        guild_id=guild_id,
        channel_id=channel_id,
        title=title,
        body=body,
        status=NuggetStatus(status),
        submitted_by=submitted_by,
        submitted_at=_utc(submitted_at),
        reviewed_by=reviewed_by,
        reviewed_at=_utc(reviewed_at) if reviewed_at is not None else None,
        views=views,
        likes=likes,
        dislikes=dislikes,
    )


def _utc(text: str) -> datetime:
    """SQLite keeps CURRENT_TIMESTAMP as text in UTC, such as '2026-12-18 09:30:00'."""
    return datetime.fromisoformat(text).replace(tzinfo=UTC)
