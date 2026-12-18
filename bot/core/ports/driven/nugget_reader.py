"""Read side: port for the read models the queries return.

The implementation reads the tables the write side keeps, with plain SQL, and
returns read models straight from the rows: no domain entities, and nothing is
ever changed (see docs/Architecture.md, Commands and Queries).
"""

from abc import ABC, abstractmethod

from bot.core.domain.nugget import NuggetStatus
from bot.core.ports.driving.queries.curation import NuggetSummary
from bot.core.ports.driving.queries.learning import NuggetCard


class NuggetReader(ABC):
    @abstractmethod
    async def get_card(self, *, nugget_id: int, user_id: int) -> NuggetCard | None:
        """Return the nugget as the user sees it, with their reaction.

        Return None if there is no such nugget, or it has not been shown to the user.
        """

    @abstractmethod
    async def get_summary(self, nugget_id: int) -> NuggetSummary | None:
        """Return the nugget with its review and reactions, or None if there is no such nugget."""

    @abstractmethod
    async def list_for_channel(
        self, channel_id: int, status: NuggetStatus | None = None
    ) -> list[NuggetSummary]:
        """Return the channel's nuggets, with that status if one is given, oldest first."""

    @abstractmethod
    async def list_submitted_by(self, user_id: int) -> list[NuggetSummary]:
        """Return the nuggets the user submitted, in every channel, oldest first."""
