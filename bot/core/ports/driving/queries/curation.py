"""Query ports for the API: what submitters and approvers can see of the nuggets."""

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


class ListChannelNuggetsUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListChannelNuggetsRequest) -> list[NuggetSummary]:
        """Return the channel's nuggets, oldest first, for an approver.

        Raises NotAKnowledgeChannel, and NotAnApprover unless the member has the
        Manage Server permission in the channel's server.
        """


class ListMyNuggetsUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListMyNuggetsRequest) -> list[NuggetSummary]:
        """Return the nuggets the member submitted, oldest first, so they can follow their review."""
