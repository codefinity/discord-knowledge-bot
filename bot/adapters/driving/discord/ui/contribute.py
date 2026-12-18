"""Discord UI for /contribute: a card in the chat where a member writes a nugget, and submits it for review.

/contribute, in a knowledge channel, answers with a card in the chat that only
the member sees (an ephemeral message), with three buttons:

- Contribute opens a pop-up form (a modal) with the nugget's title and text,
  filled with what the card shows. Sending the form puts the nugget on the
  card, as members will see it. (Discord can't show a text box inside a
  message, so the typing happens in the pop-up.)
- Submit, once both are written, saves the nugget as pending. Its review card
  appears in the moderator channel of the server (review.py), and the card says
  it was sent.
- Discard throws the draft away.

The draft is kept in the card itself, as its embed's title and description, so
nothing is stored before Submit, and the card's buttons, which are
DynamicItems, keep working after a restart. The form is not a DynamicItem:
discord.py keeps it in memory, under a random custom ID, for MODAL_TIMEOUT. A
form left open longer than that, or across a restart, can't be sent; the card
keeps the draft, and Contribute opens a new form.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Self

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.learn import channel_of
from bot.adapters.driving.discord.ui.messages import client_of, refuse, report_failure
from bot.core.domain.errors import DomainError, NotAKnowledgeChannel
from bot.core.domain.nugget import BODY_MAX_LENGTH, TITLE_MAX_LENGTH
from bot.core.ports.driving.commands.curation import SubmitNuggetRequest

MODAL_TIMEOUT = 60 * 60  # seconds: how long a member has to fill in the form
FORGET_AFTER = 10_000  # how many submitted cards SentDrafts remembers

CONTRIBUTE_EMOJI = "\N{MEMO}"
SUBMIT_EMOJI = "\N{INCOMING ENVELOPE}"
DISCARDED = "You discarded this draft. Use `/contribute` to write another."


class Action(StrEnum):
    """What a button on the card does."""

    CONTRIBUTE = "contribute"
    SUBMIT = "submit"
    DISCARD = "discard"


@dataclass(frozen=True)
class Draft:
    """What the member has written so far. Empty strings for the parts still to write."""

    title: str = ""
    body: str = ""

    @classmethod
    def written(cls, title: str, body: str) -> Self:
        """The draft as the member wrote it, cleaned as SubmitNugget will clean it."""
        return cls(title=" ".join(title.split()), body=body.strip())  # the title on one line

    @classmethod
    def of(cls, message: discord.Message | None) -> Self:
        """The draft a card shows: its embed's title and description."""
        if message is None or not message.embeds:
            return cls()
        embed = message.embeds[0]
        return cls(title=embed.title or "", body=embed.description or "")

    @property
    def complete(self) -> bool:
        return bool(self.title and self.body)


# --- /contribute -----------------------------------------------------------------


@app_commands.command(
    name="contribute",
    description="Contribute a nugget of knowledge to this channel. A moderator reviews it first.",
)
@app_commands.guild_only()
async def contribute_command(interaction: discord.Interaction) -> None:
    channel_id = channel_of(interaction)
    # Check the channel before the member writes their nugget, not after.
    # SubmitNugget checks again, with the member's access.
    if channel_id not in client_of(interaction).knowledge_channel_ids:
        await refuse(interaction, NotAKnowledgeChannel())
        return
    draft = Draft()
    await interaction.response.send_message(
        card_message(channel_id), embed=card_embed(draft), view=card_view(channel_id, draft), ephemeral=True
    )


# --- The card --------------------------------------------------------------------


def card_message(channel_id: int) -> str:
    return (
        f"Contribute a nugget to <#{channel_id}>. Click **Contribute** to write it, then **Submit** "
        "to send it to a moderator for review. Only you can see this card."
    )


def card_embed(draft: Draft) -> discord.Embed:
    """The nugget as members will see it, or what is still to write."""
    embed = discord.Embed(
        title=draft.title or None, description=draft.body or None, colour=discord.Colour.blurple()
    )
    missing = [part for part, text in [("title", draft.title), ("nugget", draft.body)] if not text]
    if missing:
        embed.add_field(
            name="Still to write",
            value=f"The {' and the '.join(missing)}: click **Contribute**.",
            inline=False,
        )
    embed.set_footer(text="A moderator reviews it before members of the channel see it.")
    return embed


def card_view(channel_id: int, draft: Draft) -> discord.ui.View:
    """Contribute, Submit (once the nugget is written) and Discard."""
    view = discord.ui.View(timeout=None)
    view.add_item(CardButton(channel_id, Action.CONTRIBUTE))
    view.add_item(CardButton(channel_id, Action.SUBMIT, disabled=not draft.complete))
    view.add_item(CardButton(channel_id, Action.DISCARD))
    return view


def sent_message(channel_id: int) -> str:
    return (
        "Thanks! Your nugget was sent for review. Once a moderator approves it, members of "
        f"<#{channel_id}> will start to be shown it."
    )


def sent_embed(draft: Draft) -> discord.Embed:
    embed = discord.Embed(title=draft.title, description=draft.body, colour=discord.Colour.green())
    embed.set_footer(text="Sent for review.")
    return embed


BUTTONS: dict[Action, tuple[str, str | None, discord.ButtonStyle]] = {  # label, emoji, style
    Action.CONTRIBUTE: ("Contribute", CONTRIBUTE_EMOJI, discord.ButtonStyle.primary),
    Action.SUBMIT: ("Submit", SUBMIT_EMOJI, discord.ButtonStyle.success),
    Action.DISCARD: ("Discard", None, discord.ButtonStyle.secondary),
}


class CardButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"knowledge:contribute:(?P<channel_id>[0-9]+):(?P<action>contribute|submit|discard)",
):
    """A button on the /contribute card. Its custom ID carries the channel the nugget is for."""

    def __init__(self, channel_id: int, action: Action, *, disabled: bool = False) -> None:
        label, emoji, style = BUTTONS[action]
        super().__init__(
            discord.ui.Button(
                label=label,
                emoji=emoji,
                style=style,
                disabled=disabled,
                custom_id=f"knowledge:contribute:{channel_id}:{action.value}",
            )
        )
        self.channel_id = channel_id
        self.action = action

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["channel_id"]), Action(match["action"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the member here.
        try:
            match self.action:
                case Action.CONTRIBUTE:
                    draft = Draft.of(interaction.message)
                    await interaction.response.send_modal(ContributeModal(self.channel_id, draft))
                case Action.SUBMIT:
                    await submit(interaction, self.channel_id)
                case Action.DISCARD:
                    await interaction.response.edit_message(content=DISCARDED, embed=None, view=None)
        except Exception as error:
            await report_failure(interaction, error)


# --- The form --------------------------------------------------------------------


class ContributeModal(discord.ui.Modal, title="Contribute a nugget"):
    """The pop-up form: the nugget's title and its text, filled with the card's draft."""

    def __init__(self, channel_id: int, draft: Draft) -> None:
        super().__init__(timeout=MODAL_TIMEOUT)
        self.channel_id = channel_id
        # Not named title: that is the modal's own title.
        self.title_input = discord.ui.TextInput(
            default=draft.title or None,
            placeholder="Such as: Why the sky is blue",
            min_length=1,
            max_length=TITLE_MAX_LENGTH,
        )
        self.body_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            default=draft.body or None,
            placeholder="What members will learn. Line breaks and **bold** are kept.",
            min_length=1,
            max_length=BODY_MAX_LENGTH,
        )
        self.add_item(
            discord.ui.Label(
                text="Title",
                description="One line that says what the nugget is about.",
                component=self.title_input,
            )
        )
        self.add_item(
            discord.ui.Label(
                text="Nugget",
                description="The knowledge itself, as members will read it.",
                component=self.body_input,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        # The form was opened from the card, so this edits the card.
        try:
            draft = Draft.written(self.title_input.value, self.body_input.value)
            await interaction.response.edit_message(
                content=card_message(self.channel_id),
                embed=card_embed(draft),
                view=card_view(self.channel_id, draft),
            )
        except Exception as error:
            await report_failure(interaction, error)


# --- Submit ----------------------------------------------------------------------


class SentDrafts:
    """The cards whose Submit was clicked, so that a second click doesn't submit the nugget twice.

    Discord lets a member click again while the first click is handled. A card
    is claimed before its nugget is saved, and released only if saving fails.
    It remembers the last FORGET_AFTER cards; by then they have no buttons.
    """

    def __init__(self, forget_after: int = FORGET_AFTER) -> None:
        self._forget_after = forget_after
        self._message_ids: dict[int, None] = {}  # oldest first

    def claim(self, message_id: int) -> bool:
        """Claim the card for submitting. False if it was claimed already."""
        if message_id in self._message_ids:
            return False
        self._message_ids[message_id] = None
        if len(self._message_ids) > self._forget_after:
            del self._message_ids[next(iter(self._message_ids))]
        return True

    def release(self, message_id: int) -> None:
        self._message_ids.pop(message_id, None)


async def submit(interaction: discord.Interaction, channel_id: int) -> None:
    """Submit the card's nugget for review, then show on the card that it was sent."""
    await interaction.response.defer()  # Acknowledges the click; the card is edited below.
    message = interaction.message
    sent_drafts = client_of(interaction).sent_drafts
    if message is None or not sent_drafts.claim(message.id):
        return  # Another click is submitting it, or has submitted it.
    draft = Draft.of(message)
    try:
        # main.py's PostReviewCards posts the review card too.
        await client_of(interaction).use_cases.submit_nugget.execute(
            SubmitNuggetRequest(
                actor_id=interaction.user.id, channel_id=channel_id, title=draft.title, body=draft.body
            )
        )
    except DomainError as error:
        sent_drafts.release(message.id)
        await refuse(interaction, error)  # The card keeps the draft, to fix and submit again.
        return
    except BaseException:
        sent_drafts.release(message.id)
        raise
    await interaction.edit_original_response(
        content=sent_message(channel_id), embed=sent_embed(draft), view=None
    )
