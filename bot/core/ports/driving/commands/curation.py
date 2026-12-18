"""Command ports for the API: submitting nuggets, and approving or rejecting them."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from bot.core.domain.nugget import Verdict


@dataclass(frozen=True)
class SubmitNuggetRequest:
    actor_id: int
    """The member submitting the nugget, as the API's Discord token identified them."""
    channel_id: int
    title: str
    body: str


@dataclass(frozen=True)
class ReviewNuggetRequest:
    actor_id: int
    """The member reviewing the nugget, as the API's Discord token identified them."""
    nugget_id: int
    verdict: Verdict


class SubmitNuggetUseCase(ABC):
    @abstractmethod
    async def execute(self, request: SubmitNuggetRequest) -> int:
        """Save the nugget for the channel as pending, and return its ID.

        Raises NotAKnowledgeChannel, CannotViewChannel unless the member can
        see the channel, and InvalidTitle or InvalidBody.
        """


class ReviewNuggetUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ReviewNuggetRequest) -> None:
        """Approve the nugget, so members start to be shown it, or reject it.

        Raises NuggetNotFound, NotAnApprover unless the member has the Manage
        Server permission in the nugget's server, and NuggetNotPending if it
        has already been reviewed.
        """
