"""Query ports for the review card and the API: what submitters and moderators can see of the nuggets."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from bot.core.domain.nugget import NuggetStatus


@dataclass(frozen=True)
class ListChannelNuggetsRequest:
    actor_id: int
    channel_id: int
    status: NuggetStatus | None = None
    """Only the nuggets with this status, or all of them if None."""


@dataclass(frozen=True)
class ListMyNuggetsRequest:
    actor_id: int


@dataclass(frozen=True)
class GetReviewCardRequest:
    actor_id: int
    nugget_id: int


@dataclass(frozen=True)
class NuggetSummary:
    """A nugget with its review and how members took it."""

    nugget_id: int
    guild_id: int
    channel_id: int
    title: str
    body: str
    status: NuggetStatus
    submitted_by: int
    submitted_at: datetime  # UTC
    reviewed_by: int | None
    reviewed_at: datetime | None  # UTC
    views: int
    """How many members have been shown it."""
    likes: int
    dislikes: int


@dataclass(frozen=True)
class ReviewCard:
    """A nugget as moderators see it on its review card, in their server's moderator channel."""

    nugget: NuggetSummary
    moderator_channel_id: int | None
    """Where the card goes: the moderator channel of the nugget's server, or None if it has none."""


class ListChannelNuggetsUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListChannelNuggetsRequest) -> list[NuggetSummary]:
        """Return the channel's nuggets, oldest first, for a moderator.

        Raises NotAKnowledgeChannel, and NotAnApprover unless the member is a
        moderator of the channel's server (can see its moderator channel, or
        has Manage Server).
        """


class ListMyNuggetsUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListMyNuggetsRequest) -> list[NuggetSummary]:
        """Return the nuggets the member submitted, oldest first, so they can follow their review."""


class GetReviewCardUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetReviewCardRequest) -> ReviewCard:
        """Return the nugget's review card, for the member who submitted it or a moderator of its server.

        Raises NuggetNotFound if there is no such nugget, or the member is neither.
        """
