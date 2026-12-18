"""The database schema, as SQLAlchemy ORM models (write side).

The write side owns the schema: Database.open creates any missing table from
these models each time the bot starts. The read side (adapters/driven/sqlite/)
reads the same tables with plain SQL, so a change here must be made there too;
tests/test_sqlite_nugget_reader.py runs that SQL against these tables.

Discord IDs (snowflakes) are BIGINT: they fit in a signed 64-bit integer,
which is what both SQLite and Postgres use for BIGINT. Times are UTC, set by
the database with CURRENT_TIMESTAMP so they all have the same format.
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from bot.core.domain.nugget import BODY_MAX_LENGTH, TITLE_MAX_LENGTH, NuggetStatus, Reaction


def _one_of(column: str, values: type[NuggetStatus] | type[Reaction]) -> str:
    return f"{column} IN ({', '.join(repr(value.value) for value in values)})"


class Base(DeclarativeBase):
    pass


class NuggetRow(Base):
    """One row for each nugget submitted through the API, whatever its review."""

    __tablename__ = "nuggets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)  # the knowledge channel's server
    channel_id: Mapped[int] = mapped_column(BigInteger)  # the knowledge channel it belongs to
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))  # a NuggetStatus value
    submitted_by: Mapped[int] = mapped_column(BigInteger)  # Discord user ID
    submitted_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())
    reviewed_by: Mapped[int | None] = mapped_column(BigInteger)  # Discord user ID of the approver
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        CheckConstraint(_one_of("status", NuggetStatus), name="ck_nuggets_status"),
        CheckConstraint(f"length(title) BETWEEN 1 AND {TITLE_MAX_LENGTH}", name="ck_nuggets_title"),
        CheckConstraint(f"length(body) BETWEEN 1 AND {BODY_MAX_LENGTH}", name="ck_nuggets_body"),
        # A nugget has a reviewer and a review time exactly when it is no longer pending.
        CheckConstraint(
            "(status = 'pending' AND reviewed_by IS NULL AND reviewed_at IS NULL)"
            " OR (status <> 'pending' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_nuggets_review",
        ),
        # Serving a channel's approved nuggets, and listing a channel's nuggets by status.
        Index("ix_nuggets_channel_id_status", "channel_id", "status"),
        # Listing a submitter's nuggets.
        Index("ix_nuggets_submitted_by", "submitted_by"),
    )


class NuggetViewRow(Base):
    """One row for each nugget shown to each member: a member is never shown the same nugget twice."""

    __tablename__ = "nugget_views"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    nugget_id: Mapped[int] = mapped_column(ForeignKey("nuggets.id"), primary_key=True)
    shown_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())

    # Counting how many members were shown a nugget. The primary key covers
    # looking up one member's views.
    __table_args__ = (Index("ix_nugget_views_nugget_id", "nugget_id"),)


class NuggetReactionRow(Base):
    """A member's like or dislike of a nugget they were shown. A new reaction replaces the old one."""

    __tablename__ = "nugget_reactions"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    nugget_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reaction: Mapped[str] = mapped_column(String(16))  # a Reaction value
    reacted_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())

    __table_args__ = (
        CheckConstraint(_one_of("reaction", Reaction), name="ck_nugget_reactions_reaction"),
        # A member can only react to a nugget they were shown.
        ForeignKeyConstraint(
            ["user_id", "nugget_id"],
            ["nugget_views.user_id", "nugget_views.nugget_id"],
            name="fk_nugget_reactions_view",
        ),
        # Counting a nugget's likes and dislikes.
        Index("ix_nugget_reactions_nugget_id", "nugget_id"),
    )
