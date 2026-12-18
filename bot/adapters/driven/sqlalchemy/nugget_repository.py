"""Stores nuggets with the SQLAlchemy ORM (write side; driven adapter for the NuggetRepository port)."""

from sqlalchemy import exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.models import NuggetRow, NuggetViewRow
from bot.core.domain.nugget import NewNugget, Nugget, NuggetStatus
from bot.core.ports.driven.nugget_repository import NuggetRepository


class SqlAlchemyNuggetRepository(NuggetRepository):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, nugget: NewNugget) -> int:
        row = NuggetRow(
            guild_id=nugget.guild_id,
            channel_id=nugget.channel_id,
            title=nugget.title,
            body=nugget.body,
            status=NuggetStatus.PENDING.value,
            submitted_by=nugget.submitted_by,
        )  # submitted_at is filled in by the database default.
        async with self._sessions.begin() as session:
            session.add(row)
            await session.flush()  # assigns the ID
            return row.id

    async def get(self, nugget_id: int) -> Nugget | None:
        async with self._sessions() as session:
            row = await session.get(NuggetRow, nugget_id)
            return _to_nugget(row) if row is not None else None

    async def save_review(self, nugget: Nugget) -> bool:
        # The WHERE on status makes the check and the change one step, so two
        # approvers reviewing at once cannot both succeed.
        statement = (
            update(NuggetRow)
            .where(NuggetRow.id == nugget.nugget_id, NuggetRow.status == NuggetStatus.PENDING.value)
            .values(
                status=nugget.status.value,
                reviewed_by=nugget.reviewed_by,
                reviewed_at=func.current_timestamp(),
            )
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as session:
            result = await session.execute(statement)
            return result.rowcount == 1

    async def next_unseen(self, *, channel_id: int, user_id: int) -> Nugget | None:
        already_shown = exists().where(
            NuggetViewRow.nugget_id == NuggetRow.id, NuggetViewRow.user_id == user_id
        )
        statement = (
            select(NuggetRow)
            .where(
                NuggetRow.channel_id == channel_id,
                NuggetRow.status == NuggetStatus.APPROVED.value,
                ~already_shown,
            )
            .order_by(NuggetRow.id)  # the order they were submitted
            .limit(1)
        )
        async with self._sessions() as session:
            row = (await session.scalars(statement)).first()
            return _to_nugget(row) if row is not None else None


def _to_nugget(row: NuggetRow) -> Nugget:
    return Nugget(
        nugget_id=row.id,
        guild_id=row.guild_id,
        channel_id=row.channel_id,
        title=row.title,
        body=row.body,
        submitted_by=row.submitted_by,
        status=NuggetStatus(row.status),
        reviewed_by=row.reviewed_by,
    )
