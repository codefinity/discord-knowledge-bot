"""Write side: port for recording which nuggets each member has been shown."""

from abc import ABC, abstractmethod


class NuggetViews(ABC):
    @abstractmethod
    async def record_shown(self, *, user_id: int, nugget_id: int) -> bool:
        """Record that the nugget was shown to the user now.

        Return False, and change nothing, if it had already been shown to them:
        for example, when two clicks on Learn picked the same nugget at once.
        """

    @abstractmethod
    async def was_shown(self, *, user_id: int, nugget_id: int) -> bool:
        """Return whether the nugget has been shown to the user."""
