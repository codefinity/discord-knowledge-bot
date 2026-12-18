"""Discord UI for reviewing contributions: the review card in each server's moderator channel.

Every submitted nugget, from /contribute or from the API, gets a review card in
the moderator channel of its server (MODERATOR_CHANNEL_IDS), a channel that
only the server's moderators can see. Its Approve and Reject buttons review the
nugget; the card then shows who reviewed it, and loses its buttons. The core
decides which channel that is and who may review (use_cases/access.py): the
members who can see the moderator channel, and those with Manage Server.

main.py wraps SubmitNugget in PostReviewCards, for /contribute and the API
alike. The card is Discord's business, so the core's SubmitNugget doesn't post
it. A nugget reviewed through the API keeps its buttons until someone clicks
one: the click then redraws the card with the review that was made.
"""

import logging
import re
from typing import TYPE_CHECKING, Any, Self

import discord

from bot.adapters.driving.discord.ui.channel_card import missing_permissions
from bot.adapters.driving.discord.ui.messages import client_of, refuse, report_failure
from bot.core.domain.errors import DomainError, NuggetNotPending
from bot.core.domain.nugget import NuggetStatus, Verdict
from bot.core.ports.driving.commands.curation import (
    ReviewNuggetRequest,
    SubmitNuggetRequest,
    SubmitNuggetUseCase,
)
from bot.core.ports.driving.queries.curation import GetReviewCardRequest, ReviewCard

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import KnowledgeClient

log = logging.getLogger(__name__)

APPROVE_EMOJI = "\N{WHITE HEAVY CHECK MARK}"
REJECT_EMOJI = "\N{CROSS MARK}"

# To post the review cards. A click on their buttons edits them, which needs none.
MODERATOR_CHANNEL_PERMISSIONS = {
    "view_channel": "View Channels",
    "send_messages": "Send Messages",
    "embed_links": "Embed Links",
}


# --- The card ------------------------------------------------------------------


def review_message(card: ReviewCard) -> str:
    """The line above the card, which also shows in notifications."""
    channel = f"<#{card.nugget.channel_id}>"
    match card.nugget.status:
        case NuggetStatus.APPROVED:
            return f"A nugget for {channel} was approved."
        case NuggetStatus.REJECTED:
            return f"A nugget for {channel} was rejected."
        case _:
            return f"A nugget for {channel} is waiting for review."


def review_embed(card: ReviewCard) -> discord.Embed:
    """The nugget, who contributed it and, once reviewed, who approved or rejected it."""
    nugget = card.nugget
    match nugget.status:
        case NuggetStatus.APPROVED:
            colour, reviewed, footer = (
                discord.Colour.green(),
                "Approved by",
                "Approved: members of the channel are now shown it.",
            )
        case NuggetStatus.REJECTED:
            colour, reviewed, footer = (
                discord.Colour.red(),
                "Rejected by",
                "Rejected: members will never be shown it.",
            )
        case _:
            colour, reviewed, footer = (
                discord.Colour.gold(),
                None,
                "Approve to add it to the channel's nuggets, or reject it. A review is final.",
            )
    embed = discord.Embed(
        title=nugget.title, description=nugget.body, colour=colour, timestamp=nugget.submitted_at
    )
    embed.add_field(name="Channel", value=f"<#{nugget.channel_id}>")
    embed.add_field(name="Contributed by", value=f"<@{nugget.submitted_by}>")
    if reviewed is not None and nugget.reviewed_by is not None:
        embed.add_field(name=reviewed, value=f"<@{nugget.reviewed_by}>")
    embed.set_footer(text=f"Nugget {nugget.nugget_id} · {footer}")
    return embed


def review_view(card: ReviewCard) -> discord.ui.View | None:
    """Approve and Reject while the nugget waits for review; no buttons once it has been reviewed."""
    if card.nugget.status is not NuggetStatus.PENDING:
        return None
    view = discord.ui.View(timeout=None)
    view.add_item(ReviewButton(card.nugget.nugget_id, Verdict.APPROVE))
    view.add_item(ReviewButton(card.nugget.nugget_id, Verdict.REJECT))
    return view


class ReviewButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"knowledge:review:(?P<nugget_id>[0-9]+):(?P<verdict>approve|reject)",
):
    """Approves or rejects a nugget, then redraws its review card."""

    def __init__(self, nugget_id: int, verdict: Verdict) -> None:
        approve = verdict is Verdict.APPROVE
        super().__init__(
            discord.ui.Button(
                label="Approve" if approve else "Reject",
                emoji=APPROVE_EMOJI if approve else REJECT_EMOJI,
                style=discord.ButtonStyle.success if approve else discord.ButtonStyle.danger,
                custom_id=f"knowledge:review:{nugget_id}:{verdict.value}",
            )
        )
        self.nugget_id = nugget_id
        self.verdict = verdict

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["nugget_id"]), Verdict(match["verdict"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the moderator here.
        try:
            await review(interaction, self.nugget_id, self.verdict)
        except Exception as error:
            await report_failure(interaction, error)


async def review(interaction: discord.Interaction, nugget_id: int, verdict: Verdict) -> None:
    """Record the moderator's review, then redraw the card they clicked to show it."""
    await interaction.response.defer()  # Acknowledges the click; the card is edited below.
    use_cases = client_of(interaction).use_cases
    already_reviewed: NuggetNotPending | None = None
    try:
        await use_cases.review_nugget.execute(
            ReviewNuggetRequest(actor_id=interaction.user.id, nugget_id=nugget_id, verdict=verdict)
        )
    except NuggetNotPending as error:
        # Another moderator, or the API, reviewed it first: the card shows their review.
        already_reviewed = error
    except DomainError as error:
        await refuse(interaction, error)
        return
    try:
        card = await use_cases.get_review_card.execute(
            GetReviewCardRequest(actor_id=interaction.user.id, nugget_id=nugget_id)
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    await interaction.edit_original_response(
        content=review_message(card), embed=review_embed(card), view=review_view(card)
    )
    if already_reviewed is not None:
        await refuse(interaction, already_reviewed)


# --- Posting the card ----------------------------------------------------------


async def post_review_card(client: "KnowledgeClient", *, nugget_id: int, submitter_id: int) -> None:
    """Post the nugget's review card in the moderator channel of its server.

    A failure is logged, not raised: the nugget is saved either way, and still
    waits for review (through the API, without a card).
    """
    try:
        card = await client.use_cases.get_review_card.execute(
            GetReviewCardRequest(actor_id=submitter_id, nugget_id=nugget_id)
        )
    except Exception:
        log.exception("Could not read nugget %s to post its review card", nugget_id)
        return
    if card.moderator_channel_id is None:
        log.warning(
            "Nugget %s has no review card: its server has no moderator channel (see "
            "MODERATOR_CHANNEL_IDS). It waits for review through the API.",
            nugget_id,
        )
        return
    channel = client.get_channel(card.moderator_channel_id)
    if not isinstance(channel, discord.TextChannel):
        log.error("Moderator channel %s is not a text channel the bot can see", card.moderator_channel_id)
        return
    # Discord tells the bot about a private channel it isn't allowed into,
    # but refuses to let it post there (403 Missing Access).
    missing = missing_permissions(channel, MODERATOR_CHANNEL_PERMISSIONS)
    if missing:
        log.warning(
            "Nugget %s has no review card: %s. It waits for review through the API.",
            nugget_id,
            lacks_access(channel, missing),
        )
        return
    try:
        await channel.send(
            review_message(card),
            embed=review_embed(card),
            view=review_view(card),
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.Forbidden:
        log.warning(
            "Nugget %s has no review card: Discord refused to let the bot post in moderator channel %s. "
            "Check the bot's permissions there. It waits for review through the API.",
            nugget_id,
            channel.id,
        )
    except discord.HTTPException:
        log.warning(
            "Could not post the review card of nugget %s in moderator channel %s; it waits for review "
            "through the API",
            nugget_id,
            channel.id,
            exc_info=True,
        )


def lacks_access(channel: discord.TextChannel, missing: list[str]) -> str:
    """What to do when the bot lacks permissions in a moderator channel.

    A private channel the bot isn't allowed into reaches it with the name
    ___hidden___, so the message gives the channel's ID too.
    """
    return (
        f"the bot lacks {', '.join(missing)} in moderator channel {channel.id} ({channel.name!r}) in "
        f"{channel.guild.name!r}. Add the bot's role to that channel, with these permissions "
        "(Edit Channel > Permissions)"
    )


class PostReviewCards(SubmitNuggetUseCase):
    """Submits the nugget, then posts its review card in the moderator channel of its server."""

    def __init__(self, submit: SubmitNuggetUseCase, client: "KnowledgeClient") -> None:
        self._submit = submit
        self._client = client

    async def execute(self, request: SubmitNuggetRequest) -> int:
        nugget_id = await self._submit.execute(request)
        await post_review_card(self._client, nugget_id=nugget_id, submitter_id=request.actor_id)
        return nugget_id


# --- Checking the setup --------------------------------------------------------


def check_moderator_channels(client: "KnowledgeClient") -> None:
    """Log what keeps the moderator channels from working. on_ready runs it.

    It follows the core's rule (use_cases/access.moderator_channel): each server
    uses the first of its channels, by ID, that the bot can see and @everyone can't.
    """
    used: dict[int, discord.TextChannel] = {}  # server ID -> its moderator channel
    for channel_id in sorted(client.moderator_channel_ids):
        channel = client.get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            log.error(
                "Moderator channel %s in MODERATOR_CHANNEL_IDS is not a text channel the bot can see. "
                "Let the bot's role see the channel.",
                channel_id,
            )
            continue
        guild = channel.guild
        if channel.permissions_for(guild.default_role).view_channel:
            log.error(
                "Moderator channel %r in %r is visible to @everyone, so the bot ignores it: every "
                "member who can see it could approve nuggets. Hide it from @everyone.",
                channel.name,
                guild.name,
            )
            continue
        if guild.id in used:
            log.warning(
                "%r has more than one moderator channel: the bot uses %r, and ignores %r",
                guild.name,
                used[guild.id].name,
                channel.name,
            )
            continue
        used[guild.id] = channel
        missing = missing_permissions(channel, MODERATOR_CHANNEL_PERMISSIONS)
        if missing:
            log.warning("The bot can't post review cards: %s.", lacks_access(channel, missing))
        else:
            log.info("Moderators review contributions in %r in %r", channel.name, guild.name)

    knowledge_guilds = {  # server ID -> server
        channel.guild.id: channel.guild
        for channel in map(client.get_channel, client.knowledge_channel_ids)
        if isinstance(channel, discord.TextChannel)
    }
    for guild_id, guild in sorted(knowledge_guilds.items()):
        if guild_id not in used:
            log.warning(
                "%r has no moderator channel, so contributions to its knowledge channels get no "
                "review card and wait for review through the API (see MODERATOR_CHANNEL_IDS)",
                guild.name,
            )
