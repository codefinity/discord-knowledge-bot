"""Replies and error handling shared by the Discord UI."""

import logging
from typing import TYPE_CHECKING, cast

import discord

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

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import KnowledgeClient

log = logging.getLogger(__name__)


def client_of(interaction: discord.Interaction) -> "KnowledgeClient":
    return cast("KnowledgeClient", interaction.client)


def explain(error: DomainError) -> str:
    """Tell the member, in plain words, why the bot refused."""
    match error:
        case NotAKnowledgeChannel():
            return (
                "This channel has no nuggets of knowledge. "
                "Use `/learn` and `/contribute` in one of the knowledge channels instead."
            )
        case CannotViewChannel():
            return "You can't see that channel any more, so I can't show you or add to its nuggets."
        case NuggetNotFound():
            return "I couldn't find that nugget."
        case NuggetNotShown():
            return "You can only react to nuggets I've shown you."
        case InvalidTitle():
            return f"The title must be 1 to {TITLE_MAX_LENGTH} characters long, and not only spaces."
        case InvalidBody():
            return f"The nugget must be 1 to {BODY_MAX_LENGTH} characters long, and not only spaces."
        case NotAnApprover():
            return (
                "Only moderators can review nuggets: members who can see this server's moderator "
                "channel, or who have the Manage Server permission."
            )
        case NuggetNotPending(status=status):
            return f"That nugget has already been {status}."
        case _:
            return "I couldn't do that."


async def reply(interaction: discord.Interaction, message: str) -> None:
    """Send a reply only the member can see, whether or not the interaction was answered yet."""
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


async def refuse(interaction: discord.Interaction, error: DomainError) -> None:
    await reply(interaction, explain(error))


async def report_failure(interaction: discord.Interaction, error: Exception) -> None:
    """Log an unexpected error and tell the member something went wrong."""
    log.error("Handling an interaction failed", exc_info=error)
    try:
        await reply(interaction, "Something went wrong. Please try again.")
    except discord.HTTPException:
        log.warning("Could not tell the member that something went wrong", exc_info=True)
