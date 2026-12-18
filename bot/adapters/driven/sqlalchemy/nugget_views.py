"""Records which nuggets each member was shown, with the SQLAlchemy ORM (write side; NuggetViews port)."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.models import NuggetViewRow
from bot.core.ports.driven.nugget_views import NuggetViews


class SqlAlchemyNuggetViews(NuggetViews):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def record_shown(self, *, user_id: int, nugget_id: int) -> bool:
        try:
            async with self._sessions.begin() as session:
                key = {"user_id": user_id, "nugget_id": nugget_id}
                if await session.get(NuggetViewRow, key) is not None:
                    return False
                # shown_at is filled in by the database default.
                session.add(NuggetViewRow(user_id=user_id, nugget_id=nugget_id))
        except IntegrityError:
            # Another click recorded it between the check and the insert: the
            # primary key (user_id, nugget_id) allows only one row.
            return False
        return True

    async def was_shown(self, *, user_id: int, nugget_id: int) -> bool:
        async with self._sessions() as session:
            key = {"user_id": user_id, "nugget_id": nugget_id}
            return await session.get(NuggetViewRow, key) is not None
