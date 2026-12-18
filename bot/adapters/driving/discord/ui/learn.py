"""Discord UI for features 1 to 7: the welcome card, /learn, and the nugget cards with Like and Dislike.

Discord has no event for a member opening a text channel, and a bot can only
send a message one member alone sees in reply to that member's interaction. So
each knowledge channel has a card with a Learn button, kept as its newest
message, where members see it as soon as they open the channel
(channel_card.py). The bot also sends a welcome card as a direct message when a
member joins the server, with a Learn button for each knowledge channel they
can see. Learn, and /learn in a knowledge channel, show a nugget of that
channel, in an ephemeral reply that only the member sees.

Every button is a DynamicItem whose custom ID carries what it acts on: the
channel for Learn and Next, the nugget and the reaction for Like and Dislike.
setup_hook registers them, so the buttons keep working after a restart, in
direct messages too. Do not call stop() on these views after sending them:
discord.py's view store keeps no view made only of DynamicItems, and removing
one can unregister its DynamicItems for every message.
"""

import re
from typing import Any, Self, cast

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.messages import client_of, refuse, report_failure
from bot.core.domain.errors import DomainError
from bot.core.domain.nugget import Reaction
from bot.core.ports.driving.commands.learning import ReactToNuggetRequest, ShowNextNuggetRequest
from bot.core.ports.driving.queries.learning import GetNuggetCardRequest, KnowledgeChannel, NuggetCard

# Discord allows 25 buttons in a message (5 rows of 5), each label up to 80 characters.
MAX_LEARN_BUTTONS = 25
BUTTON_LABEL_MAX_LENGTH = 80

LEARN_EMOJI = "\N{ELECTRIC LIGHT BULB}"
LIKE_EMOJI = "\N{THUMBS UP SIGN}"
DISLIKE_EMOJI = "\N{THUMBS DOWN SIGN}"


# --- Feature 1: the welcome card ----------------------------------------------


async def send_welcome(member: discord.Member, channels: list[KnowledgeChannel]) -> None:
    """Send the member the welcome card, as a direct message. Raises discord.Forbidden if they don't accept DMs."""
    await member.send(embed=welcome_embed(member.guild.name, channels), view=welcome_view(channels))


def welcome_embed(guild_name: str, channels: list[KnowledgeChannel]) -> discord.Embed:
    if len(channels) == 1:
        how = f"Click **Learn** to get a nugget of knowledge from <#{channels[0].channel_id}>."
    else:
        how = "Click the **Learn** button of a channel to get a nugget of knowledge from it."
    return discord.Embed(
        title=f"Welcome to {guild_name}!",
        description=f"{how} You're never shown the same nugget twice, "
        "so every click teaches you something new.",
        colour=discord.Colour.blurple(),
    )


def welcome_view(channels: list[KnowledgeChannel]) -> discord.ui.View:
    """One Learn button for each channel, in the order given."""
    view = discord.ui.View(timeout=None)
    for channel in channels[:MAX_LEARN_BUTTONS]:
        label = "Learn" if len(channels) == 1 else f"Learn: #{channel.name}"
        view.add_item(LearnButton(channel.channel_id, label=label[:BUTTON_LABEL_MAX_LENGTH]))
    return view


# --- Features 2, 5, 6 and 7: Learn, Next and /learn ---------------------------


def learn_custom_id(channel_id: int) -> str:
    """The custom ID of a Learn button for the channel, which LearnButton's template matches."""
    return f"knowledge:learn:{channel_id}"


class LearnButton(discord.ui.DynamicItem[discord.ui.Button], template=r"knowledge:learn:(?P<channel_id>[0-9]+)"):
    """Shows the member the next nugget of one channel. The channel and welcome cards' Learn, and each card's Next."""

    def __init__(
        self,
        channel_id: int,
        *,
        label: str = "Learn",
        style: discord.ButtonStyle = discord.ButtonStyle.primary,
    ) -> None:
        super().__init__(
            discord.ui.Button(
                label=label, emoji=LEARN_EMOJI, style=style, custom_id=learn_custom_id(channel_id)
            )
        )
        self.channel_id = channel_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["channel_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the member here.
        try:
            await learn(interaction, self.channel_id)
        except Exception as error:
            await report_failure(interaction, error)


@app_commands.command(
    name="learn", description="Get a nugget of knowledge from this channel. Only you will see it."
)
@app_commands.guild_only()
async def learn_command(interaction: discord.Interaction) -> None:
    await learn(interaction, channel_of(interaction))


def channel_of(interaction: discord.Interaction) -> int:
    """The channel /learn was used in. In a thread, the channel the thread belongs to."""
    channel = interaction.channel
    if isinstance(channel, discord.Thread) and channel.parent_id is not None:
        return channel.parent_id
    return cast(int, interaction.channel_id)


async def learn(interaction: discord.Interaction, channel_id: int) -> None:
    """Show the member the next nugget of the channel that they have never been shown."""
    # In a server the reply is ephemeral, so only the member sees it. A
    # direct message is private already, and stays in their history.
    private = interaction.guild is not None
    # Recording the nugget and reading it are two database steps, and the
    # bot may ask Discord about the member: that can take more than the 3
    # seconds Discord allows for a reply.
    await interaction.response.defer(ephemeral=private, thinking=True)
    use_cases = client_of(interaction).use_cases
    try:
        nugget_id = await use_cases.show_next_nugget.execute(
            ShowNextNuggetRequest(user_id=interaction.user.id, channel_id=channel_id)
        )
        card = (
            None
            if nugget_id is None
            else await use_cases.get_nugget_card.execute(
                GetNuggetCardRequest(user_id=interaction.user.id, nugget_id=nugget_id)
            )
        )
    except DomainError as error:
        await refuse(interaction, error)
        return

    if card is None:
        await interaction.followup.send(all_seen_message(channel_id), ephemeral=private)
        return
    await interaction.followup.send(embed=nugget_embed(card), view=nugget_view(card), ephemeral=private)


def all_seen_message(channel_id: int) -> str:
    """For a member who has been shown every approved nugget of the channel, or a channel with none yet."""
    return (
        f"There's no new nugget of knowledge for you in <#{channel_id}> right now. "
        "Come back once new ones have been approved."
    )


# --- Features 2 to 4: the nugget card, with Like and Dislike ------------------


def nugget_embed(card: NuggetCard) -> discord.Embed:
    """The nugget, who contributed it, and the member's reaction to it if they have given one.

    The contributor is a mention of their user ID, which Discord shows as their name. A mention in an
    embed never notifies anyone.
    """
    match card.reaction:
        case Reaction.LIKE:
            colour, footer = discord.Colour.green(), "You liked this. You can change your mind."
        case Reaction.DISLIKE:
            colour, footer = discord.Colour.red(), "You disliked this. You can change your mind."
        case _:
            colour, footer = discord.Colour.blurple(), "Was this useful? Tell us with Like or Dislike."
    embed = discord.Embed(title=card.title, description=card.body, colour=colour)
    embed.add_field(name="Channel", value=f"<#{card.channel_id}>")
    embed.add_field(name="Contributed by", value=f"<@{card.submitted_by}>")
    embed.set_footer(text=footer)
    return embed


def nugget_view(card: NuggetCard) -> discord.ui.View:
    """Like and Dislike, the member's choice highlighted, and Next for another nugget of the channel."""
    view = discord.ui.View(timeout=None)
    view.add_item(ReactionButton(card.nugget_id, Reaction.LIKE, chosen=card.reaction is Reaction.LIKE))
    view.add_item(
        ReactionButton(card.nugget_id, Reaction.DISLIKE, chosen=card.reaction is Reaction.DISLIKE)
    )
    view.add_item(LearnButton(card.channel_id, label="Next nugget"))
    return view


class ReactionButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"knowledge:react:(?P<nugget_id>[0-9]+):(?P<reaction>like|dislike)",
):
    """Records the member's Like or Dislike of a nugget, and redraws its card."""

    def __init__(self, nugget_id: int, reaction: Reaction, *, chosen: bool = False) -> None:
        is_like = reaction is Reaction.LIKE
        if not chosen:
            style = discord.ButtonStyle.secondary
        elif is_like:
            style = discord.ButtonStyle.success
        else:
            style = discord.ButtonStyle.danger
        super().__init__(
            discord.ui.Button(
                label="Like" if is_like else "Dislike",
                emoji=LIKE_EMOJI if is_like else DISLIKE_EMOJI,
                style=style,
                custom_id=f"knowledge:react:{nugget_id}:{reaction.value}",
            )
        )
        self.nugget_id = nugget_id
        self.reaction = reaction

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["nugget_id"]), Reaction(match["reaction"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            await react(interaction, self.nugget_id, self.reaction)
        except Exception as error:
            await report_failure(interaction, error)


async def react(interaction: discord.Interaction, nugget_id: int, reaction: Reaction) -> None:
    """Record the member's reaction, then redraw the card they clicked to show it."""
    await interaction.response.defer()  # Acknowledges the click; the card is edited below.
    use_cases = client_of(interaction).use_cases
    try:
        await use_cases.react_to_nugget.execute(
            ReactToNuggetRequest(user_id=interaction.user.id, nugget_id=nugget_id, reaction=reaction)
        )
        card = await use_cases.get_nugget_card.execute(
            GetNuggetCardRequest(user_id=interaction.user.id, nugget_id=nugget_id)
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    await interaction.edit_original_response(embed=nugget_embed(card), view=nugget_view(card))
