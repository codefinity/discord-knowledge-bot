"""The knowledge nugget, and the rules for its text and its review."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from bot.core.domain.errors import InvalidBody, InvalidTitle, NuggetNotPending

# The nugget is shown as a Discord embed: the title as the embed's title, which
# allows 256 characters, and the text as its description, which allows 4096.
# 4000 leaves room for the rest of the card within Discord's 6000-character
# limit for a whole embed.
TITLE_MAX_LENGTH = 256
BODY_MAX_LENGTH = 4000


class NuggetStatus(StrEnum):
    """Where a nugget is in its review. Only approved nuggets are shown to members."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class Reaction(StrEnum):
    """What a member thought of a nugget they were shown."""

    LIKE = "like"
    DISLIKE = "dislike"


class Verdict(StrEnum):
    """An approver's decision about a pending nugget."""

    APPROVE = "approve"
    REJECT = "reject"


@dataclass(frozen=True)
class NewNugget:
    """A nugget as submitted, before the repository gives it an ID. It starts pending."""

    guild_id: int
    channel_id: int
    """The knowledge channel the nugget belongs to. Members are shown it only there."""
    title: str
    body: str
    submitted_by: int


@dataclass(frozen=True)
class Nugget:
    """A nugget of knowledge, grouped by the channel it belongs to."""

    nugget_id: int
    guild_id: int
    channel_id: int
    title: str
    body: str
    submitted_by: int
    status: NuggetStatus
    reviewed_by: int | None

    def review(self, verdict: Verdict, reviewer_id: int) -> Nugget:
        """Return the nugget approved or rejected by the reviewer, or raise NuggetNotPending.

        A review is final: an approved nugget may already have been shown, and
        a rejected one is not offered again.
        """
        if self.status is not NuggetStatus.PENDING:
            raise NuggetNotPending(self.status)
        status = NuggetStatus.APPROVED if verdict is Verdict.APPROVE else NuggetStatus.REJECTED
        return replace(self, status=status, reviewed_by=reviewer_id)


def clean_title(raw: str) -> str:
    """Return the title on one line, without extra spaces, or raise InvalidTitle."""
    title = " ".join(raw.split())
    if not 1 <= len(title) <= TITLE_MAX_LENGTH:
        raise InvalidTitle
    return title


def clean_body(raw: str) -> str:
    """Return the text without surrounding blank space, or raise InvalidBody.

    Line breaks inside the text are kept: Discord shows them, and Markdown too.
    """
    body = raw.strip()
    if not 1 <= len(body) <= BODY_MAX_LENGTH:
        raise InvalidBody
    return body
