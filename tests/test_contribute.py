"""/contribute: the card with Contribute, Submit and Discard, and its pop-up form (no Discord)."""

import asyncio

import discord
import pytest
from discord import app_commands

from bot.adapters.driving.discord.ui.contribute import (
    DISCARDED,
    MODAL_TIMEOUT,
    Action,
    CardButton,
    ContributeModal,
    Draft,
    SentDrafts,
    card_embed,
    contribute_command,
    sent_message,
)
from bot.adapters.driving.discord.ui.messages import explain
from bot.core.domain.errors import CannotViewChannel, NotAKnowledgeChannel
from bot.core.domain.nugget import BODY_MAX_LENGTH, TITLE_MAX_LENGTH, NuggetStatus
from tests.discord_fakes import FakeInteraction, FakeMessage, FakeTextChannel, connect
from tests.fakes import (
    CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    MEMBER_ID,
    MODERATOR_CHANNEL_ID,
    PLAIN_CHANNEL_ID,
)

DRAFT = Draft(title="Tuples", body="They are immutable.\nLists are not.")


def use_contribute(client, channel_id=CHANNEL_ID):
    interaction = FakeInteraction(client, MEMBER_ID, channel_id=channel_id)
    asyncio.run(contribute_command.callback(interaction))
    return interaction


def card(draft=Draft(), message_id=5000):
    """The card as Discord hands it back with a click on one of its buttons."""
    return FakeMessage(message_id, embeds=[card_embed(draft)])


def buttons(view):
    return {button.action: button for button in view.children}


def click(client, action, message, *, channel_id=CHANNEL_ID):
    interaction = FakeInteraction(client, MEMBER_ID, channel_id=channel_id, message=message)
    asyncio.run(CardButton(channel_id, action).callback(interaction))
    return interaction


def send_form(client, message, title, body):
    async def run():
        modal = ContributeModal(CHANNEL_ID, Draft.of(message))
        # discord.py fills the inputs from the member's answers.
        modal.title_input._value = title
        modal.body_input._value = body
        await modal.on_submit(interaction)

    interaction = FakeInteraction(client, MEMBER_ID, channel_id=CHANNEL_ID, message=message)
    asyncio.run(run())
    return interaction


# --- /contribute: the card -----------------------------------------------------


def test_the_command_has_no_options():
    tree = app_commands.CommandTree(discord.Client(intents=discord.Intents.none()))

    assert contribute_command.to_dict(tree)["options"] == []


def test_contribute_outside_a_knowledge_channel_is_refused(platform, store):
    interaction = use_contribute(connect(platform, store), PLAIN_CHANNEL_ID)

    assert interaction.response.sent == [(explain(NotAKnowledgeChannel()), {"ephemeral": True})]


def test_contribute_shows_a_card_with_contribute_submit_and_discard_that_only_the_member_sees(platform, store):
    [(content, options)] = use_contribute(connect(platform, store)).response.sent

    assert options["ephemeral"] is True
    assert f"<#{CHANNEL_ID}>" in content
    embed = options["embed"]
    assert (embed.title, embed.description) == (None, None)
    assert [(field.name, field.value) for field in embed.fields] == [
        ("Still to write", "The title and the nugget: click **Contribute**.")
    ]
    found = buttons(options["view"])
    assert [(action, button.item.label) for action, button in found.items()] == [
        (Action.CONTRIBUTE, "Contribute"),
        (Action.SUBMIT, "Submit"),
        (Action.DISCARD, "Discard"),
    ]
    assert [button.custom_id for button in found.values()] == [
        f"knowledge:contribute:{CHANNEL_ID}:{action}" for action in Action
    ]
    assert found[Action.SUBMIT].item.disabled is True  # Nothing to submit yet.
    assert store.nuggets == {}


# --- Contribute: the pop-up form -----------------------------------------------


def test_contribute_opens_one_form_with_the_title_and_the_nugget(platform, store):
    client = connect(platform, store)

    modal = click(client, Action.CONTRIBUTE, card()).response.modal
    another = click(client, Action.CONTRIBUTE, card()).response.modal

    assert isinstance(modal, ContributeModal)
    assert (modal.channel_id, modal.title, modal.timeout) == (CHANNEL_ID, "Contribute a nugget", MODAL_TIMEOUT)
    assert [label.text for label in modal.children] == ["Title", "Nugget"]
    assert (modal.title_input.min_length, modal.title_input.max_length) == (1, TITLE_MAX_LENGTH)
    assert (modal.body_input.min_length, modal.body_input.max_length) == (1, BODY_MAX_LENGTH)
    assert modal.body_input.style is discord.TextStyle.paragraph  # line breaks allowed
    assert (modal.title_input.default, modal.body_input.default) == (None, None)
    # discord.py keeps open forms by custom ID, so two forms must not share one.
    assert modal.custom_id != another.custom_id


def test_the_form_opens_with_what_the_card_shows(platform, store):
    modal = click(connect(platform, store), Action.CONTRIBUTE, card(DRAFT)).response.modal

    assert (modal.title_input.default, modal.body_input.default) == (DRAFT.title, DRAFT.body)


def test_sending_the_form_puts_the_nugget_on_the_card_and_saves_nothing_yet(platform, store):
    interaction = send_form(connect(platform, store), card(), "  Tuples   are\timmutable ", " Once made, a tuple can't change.\n")

    edited = interaction.response.edited
    assert (edited["embed"].title, edited["embed"].description, edited["embed"].fields) == (
        "Tuples are immutable",
        "Once made, a tuple can't change.",
        [],
    )
    assert buttons(edited["view"])[Action.SUBMIT].item.disabled is False
    assert store.nuggets == {}


def test_a_part_of_only_spaces_stays_to_write(platform, store):
    interaction = send_form(connect(platform, store), card(), "   ", "Immutable.")

    edited = interaction.response.edited
    assert (edited["embed"].title, edited["embed"].description) == (None, "Immutable.")
    assert edited["embed"].fields[0].value == "The title: click **Contribute**."
    assert buttons(edited["view"])[Action.SUBMIT].item.disabled is True


# --- Submit and Discard --------------------------------------------------------


def test_submit_saves_the_nugget_and_posts_its_review_card(platform, store):
    moderators = FakeTextChannel(MODERATOR_CHANNEL_ID)
    client = connect(platform, store, moderators)

    interaction = click(client, Action.SUBMIT, card(DRAFT))

    [nugget] = store.nuggets.values()
    assert (nugget.guild_id, nugget.channel_id, nugget.submitted_by) == (GUILD_ID, CHANNEL_ID, MEMBER_ID)
    assert (nugget.title, nugget.body, nugget.status) == (DRAFT.title, DRAFT.body, NuggetStatus.PENDING)
    [review_card] = moderators.sent
    assert review_card.embed.title == DRAFT.title
    [edit] = interaction.edits
    assert (edit["content"], edit["view"]) == (sent_message(CHANNEL_ID), None)  # No more buttons.
    assert (edit["embed"].title, edit["embed"].colour) == (DRAFT.title, discord.Colour.green())
    assert interaction.followup.sent == []


def test_a_refused_nugget_stays_on_the_card_to_submit_again(platform, store):
    client = connect(platform, store, FakeTextChannel(MODERATOR_CHANNEL_ID))
    draft_card = card(DRAFT)

    refused = click(client, Action.SUBMIT, draft_card, channel_id=HIDDEN_CHANNEL_ID)  # MEMBER can't see it.

    assert store.nuggets == {}
    assert refused.edits == []  # The card keeps the draft.
    assert refused.followup.sent == [(explain(CannotViewChannel()), {"ephemeral": True})]

    platform.hidden_from.clear()  # Now they can.
    click(client, Action.SUBMIT, draft_card, channel_id=HIDDEN_CHANNEL_ID)
    assert len(store.nuggets) == 1


def test_a_second_click_on_submit_does_not_submit_the_nugget_twice(platform, store):
    client = connect(platform, store, FakeTextChannel(MODERATOR_CHANNEL_ID))
    draft_card = card(DRAFT)

    first = click(client, Action.SUBMIT, draft_card)
    second = click(client, Action.SUBMIT, draft_card)

    assert len(store.nuggets) == 1
    assert (len(first.edits), second.edits, second.followup.sent) == (1, [], [])


def test_discard_throws_the_draft_away(platform, store):
    interaction = click(connect(platform, store), Action.DISCARD, card(DRAFT))

    assert interaction.response.edited == {"content": DISCARDED, "embed": None, "view": None}
    assert store.nuggets == {}


def test_sent_drafts_forget_the_oldest():
    sent = SentDrafts(forget_after=2)

    assert [sent.claim(1), sent.claim(1), sent.claim(2), sent.claim(3)] == [True, False, True, True]
    assert sent.claim(1) is True  # Forgotten: by then its card has no buttons.
    sent.release(3)
    assert sent.claim(3) is True


# --- The card's buttons and draft ----------------------------------------------


@pytest.mark.parametrize("action", list(Action))
def test_a_card_button_carries_its_channel_and_action(action):
    custom_id = CardButton(CHANNEL_ID, action).custom_id
    match = CardButton.__discord_ui_compiled_template__.fullmatch(custom_id)

    button = asyncio.run(CardButton.from_custom_id(None, None, match))

    assert (button.channel_id, button.action) == (CHANNEL_ID, action)


def test_a_card_holds_its_draft():
    assert Draft.of(card(DRAFT)) == DRAFT
    assert Draft.of(card()) == Draft()
    assert Draft.of(None) == Draft()
