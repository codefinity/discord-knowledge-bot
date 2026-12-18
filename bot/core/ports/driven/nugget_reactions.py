"""Write side: port for recording what members thought of the nuggets they were shown."""

from abc import ABC, abstractmethod

from bot.core.domain.nugget import Reaction


class NuggetReactions(ABC):
    @abstractmethod
    async def record_reaction(self, *, user_id: int, nugget_id: int, reaction: Reaction) -> None:
        """Record the user's reaction to the nugget, and when they gave it.

        A user has at most one reaction to each nugget: a new one replaces it.
        """
