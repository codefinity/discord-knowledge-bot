"""Turns the core's refusals into HTTP responses."""

from fastapi import Request, status
from fastapi.responses import JSONResponse

from bot.core.domain.errors import (
    CannotViewChannel,
    DomainError,
    InvalidBody,
    InvalidTitle,
    NotAKnowledgeChannel,
    NotAnApprover,
    NuggetNotFound,
    NuggetNotPending,
    NuggetNotShown,
)
from bot.core.domain.nugget import BODY_MAX_LENGTH, TITLE_MAX_LENGTH


def describe(error: DomainError) -> tuple[int, str]:
    """The HTTP status and the message for a refusal."""
    match error:
        case InvalidTitle():
            return status.HTTP_422_UNPROCESSABLE_CONTENT, (
                f"The title must be 1 to {TITLE_MAX_LENGTH} characters long."
            )
        case InvalidBody():
            return status.HTTP_422_UNPROCESSABLE_CONTENT, (
                f"The body must be 1 to {BODY_MAX_LENGTH} characters long."
            )
        case NotAKnowledgeChannel():
            return status.HTTP_404_NOT_FOUND, "That channel is not a knowledge channel the bot can see."
        case CannotViewChannel():
            return status.HTTP_403_FORBIDDEN, (
                "You can only submit nuggets to a channel you can see, in a server you are in."
            )
        case NotAnApprover():
            return status.HTTP_403_FORBIDDEN, (
                "Only moderators of the nugget's server can review and list its nuggets: members "
                "who can see its moderator channel, or who have the Manage Server permission."
            )
        case NuggetNotFound():
            return status.HTTP_404_NOT_FOUND, "There is no nugget with that ID."
        case NuggetNotPending(status=nugget_status):
            return status.HTTP_409_CONFLICT, f"That nugget has already been {nugget_status}."
        case NuggetNotShown():
            return status.HTTP_403_FORBIDDEN, "That nugget has not been shown to you."
        case _:
            return status.HTTP_400_BAD_REQUEST, "The request was refused."


async def domain_error_handler(_request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, DomainError)
    status_code, detail = describe(error)
    return JSONResponse(status_code=status_code, content={"detail": detail, "error": type(error).__name__})
