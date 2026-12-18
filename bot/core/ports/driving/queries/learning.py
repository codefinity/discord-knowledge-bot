"""Query ports for features 1 to 7: what the member's cards show."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from bot.core.domain.nugget import Reaction


@dataclass(frozen=True)
class GetNuggetCardRequest:
    user_id: int
    nugget_id: int


@dataclass(frozen=True)
class ListKnowledgeChannelsRequest:
    user_id: int
    guild_id: int | None = None
    """Only the channels of this server, or of every server if None."""


@dataclass(frozen=True)
class NuggetCard:
    """A nugget as a member sees it on its card."""

    nugget_id: int
    channel_id: int
    title: str
    body: str
    submitted_by: int
    """The Discord user ID of the member who contributed it."""
    reaction: Reaction | None
    """The member's own reaction, or None if they have not reacted yet."""


@dataclass(frozen=True)
class KnowledgeChannel:
    """A knowledge channel a member can learn about."""

    channel_id: int
    guild_id: int
    name: str


class GetNuggetCardUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetNuggetCardRequest) -> NuggetCard:
        """Return the nugget's card for the member.

        Raises NuggetNotFound unless the nugget exists and was shown to the member.
        """


class ListKnowledgeChannelsUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListKnowledgeChannelsRequest) -> list[KnowledgeChannel]:
        """Return the knowledge channels the member can see, sorted by name."""
