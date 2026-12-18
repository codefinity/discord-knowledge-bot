"""The review card in the moderator channel: posting it, Approve and Reject, and the setup check (no Discord)."""

import asyncio
import logging
from types import SimpleNamespace

import discord
import pytest

from bot.adapters.driving.discord.ui.messages import explain
from bot.adapters.driving.discord.ui.review import (
    ReviewButton,
    check_moderator_channels,
    review,
    review_embed,
    review_message,
    review_view,
)
from bot.core.domain.errors import NotAnApprover, NuggetNotPending
from bot.core.domain.nugget import NuggetStatus, Verdict
from bot.core.ports.driving.commands.curation import ReviewNuggetRequest, SubmitNuggetRequest
from bot.core.ports.driving.queries.curation import NuggetSummary, ReviewCard
from tests.discord_fakes import FakeClient, FakeInteraction, FakeTextChannel, connect, fake_guild
from tests.fakes import (
    ADMIN_ID,
    CHANNEL_ID,
    MEMBER_ID,
    MODERATOR_CHANNEL_ID,
    MODERATOR_ID,
    REVIEWED_AT,
    SUBMITTED_AT,
)


def summary(status=NuggetStatus.PENDING, reviewed_by=None) -> NuggetSummary:
    return NuggetSummary(
        nugget_id=7,
        guild_id=1,
        channel_id=CHANNEL_ID,
        title="Tuples",
        body="Immutable.",
        status=status,
        submitted_by=MEMBER_ID,
        submitted_at=SUBMITTED_AT,
        reviewed_by=reviewed_by,
        reviewed_at=REVIEWED_AT if reviewed_by is not None else None,
        views=0,
        likes=0,
        dislikes=0,
    )


def fields(embed):
    return {field.name: field.value for field in embed.fields}


def submit(client, title="Tuples", body="Immutable."):
    request = SubmitNuggetRequest(actor_id=MEMBER_ID, channel_id=CHANNEL_ID, title=title, body=body)
    return asyncio.run(client.use_cases.submit_nugget.execute(request))


def click(client, nugget_id, verdict, user_id):
    interaction = FakeInteraction(client, user_id)
    asyncio.run(review(interaction, nugget_id, verdict))
    return interaction


# --- The card ------------------------------------------------------------------


def test_a_review_button_carries_its_nugget_and_verdict():
    for verdict in Verdict:
        custom_id = ReviewButton(7, verdict).custom_id
        match = ReviewButton.__discord_ui_compiled_template__.fullmatch(custom_id)
        button = asyncio.run(ReviewButton.from_custom_id(None, None, match))
        assert (button.nugget_id, button.verdict) == (7, verdict)


def test_a_pending_card_shows_the_nugget_and_offers_approve_and_reject():
    card = ReviewCard(nugget=summary(), moderator_channel_id=MODERATOR_CHANNEL_ID)

    embed = review_embed(card)
    approve, reject = review_view(card).children

    assert (embed.title, embed.description, embed.timestamp) == ("Tuples", "Immutable.", SUBMITTED_AT)
    assert fields(embed) == {"Channel": f"<#{CHANNEL_ID}>", "Contributed by": f"<@{MEMBER_ID}>"}
    assert review_message(card) == f"A nugget for <#{CHANNEL_ID}> is waiting for review."
    assert (approve.item.label, approve.custom_id, approve.item.style) == (
        "Approve",
        "knowledge:review:7:approve",
        discord.ButtonStyle.success,
    )
    assert (reject.item.label, reject.custom_id, reject.item.style) == (
        "Reject",
        "knowledge:review:7:reject",
        discord.ButtonStyle.danger,
    )


@pytest.mark.parametrize(
    ("status", "field", "word", "colour"),
    [
        (NuggetStatus.APPROVED, "Approved by", "approved", discord.Colour.green()),
        (NuggetStatus.REJECTED, "Rejected by", "rejected", discord.Colour.red()),
    ],
)
def test_a_reviewed_card_shows_who_reviewed_it_and_has_no_buttons(status, field, word, colour):
    card = ReviewCard(nugget=summary(status, reviewed_by=ADMIN_ID), moderator_channel_id=MODERATOR_CHANNEL_ID)

    embed = review_embed(card)

    assert fields(embed)[field] == f"<@{ADMIN_ID}>"
    assert embed.colour == colour
    assert review_message(card) == f"A nugget for <#{CHANNEL_ID}> was {word}."
    assert review_view(card) is None


# --- Posting the card ----------------------------------------------------------


def test_a_submitted_nugget_gets_a_review_card_in_its_servers_moderator_channel(platform, store):
    moderators = FakeTextChannel(MODERATOR_CHANNEL_ID)
    client = connect(platform, store, moderators)

    nugget_id = submit(client)

    [message] = moderators.sent
    assert message.content == f"A nugget for <#{CHANNEL_ID}> is waiting for review."
    assert (message.embed.title, message.embed.description) == ("Tuples", "Immutable.")
    assert [button.custom_id for button in message.view.children] == [
        f"knowledge:review:{nugget_id}:approve",
        f"knowledge:review:{nugget_id}:reject",
    ]
    mentions = message.allowed_mentions
    assert (mentions.everyone, mentions.users, mentions.roles) == (False, False, False)


def test_without_a_moderator_channel_the_nugget_waits_without_a_card(platform, store, caplog):
    moderators = FakeTextChannel(MODERATOR_CHANNEL_ID)
    client = connect(platform, store, moderators, moderator_channel_ids=frozenset())

    nugget_id = submit(client)

    assert moderators.sent == []
    assert store.nuggets[nugget_id].status is NuggetStatus.PENDING
    assert "its server has no moderator channel" in caplog.text


def test_a_card_that_cannot_be_posted_does_not_fail_the_submission(platform, store, caplog):
    moderators = FakeTextChannel(MODERATOR_CHANNEL_ID)
    moderators.fail_with = discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Missing Access")
    client = connect(platform, store, moderators)

    nugget_id = submit(client)

    assert store.nuggets[nugget_id].status is NuggetStatus.PENDING
    assert f"Nugget {nugget_id} has no review card: Discord refused" in caplog.text
    assert "Traceback" not in caplog.text


def test_a_private_channel_the_bot_was_not_added_to_gets_no_card_and_a_clear_warning(platform, store, caplog):
    # Discord tells the bot about the channel, as ___hidden___, but would refuse the message.
    moderators = FakeTextChannel(MODERATOR_CHANNEL_ID, name="___hidden___", granted=())
    moderators.fail_with = AssertionError("the bot must not try to post")
    client = connect(platform, store, moderators)

    nugget_id = submit(client)

    assert store.nuggets[nugget_id].status is NuggetStatus.PENDING
    assert (
        f"Nugget {nugget_id} has no review card: the bot lacks View Channels, Send Messages, Embed Links in "
        f"moderator channel {MODERATOR_CHANNEL_ID} ('___hidden___') in 'Dialectica'. Add the bot's role"
    ) in caplog.text


# --- Approve and Reject --------------------------------------------------------


@pytest.mark.parametrize(
    ("verdict", "status", "field"),
    [(Verdict.APPROVE, NuggetStatus.APPROVED, "Approved by"), (Verdict.REJECT, NuggetStatus.REJECTED, "Rejected by")],
)
def test_a_moderator_reviews_a_nugget_from_its_card(platform, store, verdict, status, field):
    client = connect(platform, store, FakeTextChannel(MODERATOR_CHANNEL_ID))
    nugget_id = submit(client)

    interaction = click(client, nugget_id, verdict, MODERATOR_ID)

    assert (store.nuggets[nugget_id].status, store.nuggets[nugget_id].reviewed_by) == (status, MODERATOR_ID)
    [edit] = interaction.edits
    assert edit["view"] is None  # The buttons go.
    assert fields(edit["embed"])[field] == f"<@{MODERATOR_ID}>"
    assert edit["content"] == f"A nugget for <#{CHANNEL_ID}> was {status}."
    assert interaction.followup.sent == []


def test_a_member_who_is_not_a_moderator_cannot_review_and_the_card_stays(platform, store):
    client = connect(platform, store, FakeTextChannel(MODERATOR_CHANNEL_ID))
    nugget_id = submit(client)

    interaction = click(client, nugget_id, Verdict.APPROVE, MEMBER_ID)  # its submitter

    assert store.nuggets[nugget_id].status is NuggetStatus.PENDING
    assert interaction.edits == []
    assert interaction.followup.sent == [(explain(NotAnApprover()), {"ephemeral": True})]


def test_a_card_reviewed_elsewhere_shows_that_review_once_clicked(platform, store):
    client = connect(platform, store, FakeTextChannel(MODERATOR_CHANNEL_ID))
    nugget_id = submit(client)
    # Another moderator, or the API, rejects it first.
    request = ReviewNuggetRequest(actor_id=ADMIN_ID, nugget_id=nugget_id, verdict=Verdict.REJECT)
    asyncio.run(client.use_cases.review_nugget.execute(request))

    interaction = click(client, nugget_id, Verdict.APPROVE, MODERATOR_ID)

    assert store.nuggets[nugget_id].status is NuggetStatus.REJECTED
    [edit] = interaction.edits
    assert (edit["view"], fields(edit["embed"])["Rejected by"]) == (None, f"<@{ADMIN_ID}>")
    assert interaction.followup.sent == [(explain(NuggetNotPending(NuggetStatus.REJECTED)), {"ephemeral": True})]


# --- Checking the setup --------------------------------------------------------


def test_the_setup_check_reports_each_problem_with_the_moderator_channels(caplog):
    dialectica, other, third = fake_guild(1, "Dialectica"), fake_guild(2, "Other"), fake_guild(3, "Third")
    channels = [
        FakeTextChannel(10, name="knowledge", guild=dialectica, everyone_can_view=True),
        FakeTextChannel(30, name="knowledge", guild=other, everyone_can_view=True),
        FakeTextChannel(40, name="mods", guild=dialectica),
        FakeTextChannel(45, name="mods-2", guild=dialectica),
        FakeTextChannel(41, name="open", guild=other, everyone_can_view=True),
        FakeTextChannel(42, name="quiet", guild=third, granted=("view_channel",)),
    ]
    client = FakeClient(channels, knowledge_channel_ids=frozenset({10, 30}), moderator_channel_ids=frozenset({40, 41, 42, 45, 99}))

    with caplog.at_level(logging.INFO):
        check_moderator_channels(client)

    assert "Moderators review contributions in 'mods' in 'Dialectica'" in caplog.text
    assert "'Dialectica' has more than one moderator channel: the bot uses 'mods', and ignores 'mods-2'" in caplog.text
    assert "Moderator channel 'open' in 'Other' is visible to @everyone, so the bot ignores it" in caplog.text
    assert "the bot lacks Send Messages, Embed Links in moderator channel 42 ('quiet') in 'Third'" in caplog.text
    assert "Moderator channel 99 in MODERATOR_CHANNEL_IDS is not a text channel the bot can see" in caplog.text
    assert "'Other' has no moderator channel" in caplog.text
    assert "'Dialectica' has no moderator channel" not in caplog.text
