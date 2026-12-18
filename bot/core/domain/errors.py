"""Errors for requests the bot refuses because they break a business rule.

The driving adapters turn each of these into a reply: the Discord adapter into
a message for the member, the API into an HTTP status and a message.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bot.core.domain.nugget import NuggetStatus


class DomainError(Exception):
    """Base class for requests the bot refuses."""


class InvalidTitle(DomainError):
    """The nugget's title is blank or too long."""


class InvalidBody(DomainError):
    """The nugget's text is blank or too long."""


class NotAKnowledgeChannel(DomainError):
    """The channel is not one of the knowledge channels, or the bot cannot see it."""


class CannotViewChannel(DomainError):
    """The member is not in the channel's server, or cannot see the channel."""


class NotAnApprover(DomainError):
    """Only a moderator may review a nugget: a member who can see its server's moderator channel, or has Manage Server."""


class NuggetNotFound(DomainError):
    """There is no nugget with this ID (or, for a member, none they have been shown)."""


class NuggetNotPending(DomainError):
    """The nugget has already been approved or rejected, and a review is final."""

    def __init__(self, status: "NuggetStatus") -> None:
        super().__init__(status)
        self.status = status


class NuggetNotShown(DomainError):
    """The member reacted to a nugget the bot has not shown them."""
