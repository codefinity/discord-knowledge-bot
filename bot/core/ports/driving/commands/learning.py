"""Command ports for features 1 to 7: a member learns a channel's nuggets one by one, and reacts to them."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from bot.core.domain.nugget import Reaction


@dataclass(frozen=True)
class ShowNextNuggetRequest:
    user_id: int
    channel_id: int
    """The knowledge channel the member is learning about. Only its nuggets are shown."""


@dataclass(frozen=True)
class ReactToNuggetRequest:
    user_id: int
    nugget_id: int
    reaction: Reaction


class ShowNextNuggetUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ShowNextNuggetRequest) -> int | None:
        """Pick the next approved nugget of the channel the member has never been shown, record it, and return its ID.

        Return None once the member has been shown every approved nugget of the
        channel. Raises NotAKnowledgeChannel, and CannotViewChannel unless the
        member can see the channel.
        """


class ReactToNuggetUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ReactToNuggetRequest) -> None:
        """Record that the member liked or disliked a nugget. A new reaction replaces the old one.

        Raises NuggetNotShown unless the nugget exists and was shown to the member.
        """
