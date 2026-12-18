"""Write side: port for storing nuggets and their review.

The commands use it. Queries read through NuggetReader instead (see
docs/Architecture.md, Commands and Queries).
"""

from abc import ABC, abstractmethod

from bot.core.domain.nugget import NewNugget, Nugget


class NuggetRepository(ABC):
    @abstractmethod
    async def add(self, nugget: NewNugget) -> int:
        """Save a newly submitted nugget as pending, record when it was submitted, and return its ID."""

    @abstractmethod
    async def get(self, nugget_id: int) -> Nugget | None:
        """Return the nugget, or None if there is none with this ID."""

    @abstractmethod
    async def save_review(self, nugget: Nugget) -> bool:
        """Save the nugget's status and reviewer, and record that it was reviewed now.

        Return False, and change nothing, if the stored nugget is no longer
        pending: another approver reviewed it first.
        """

    @abstractmethod
    async def next_unseen(self, *, channel_id: int, user_id: int) -> Nugget | None:
        """Return the approved nugget of the channel that comes first among those never shown to the user.

        Nuggets come in the order they were submitted. Return None once the
        user has been shown every approved nugget of the channel.
        """
