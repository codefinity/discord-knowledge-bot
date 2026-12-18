"""The Discord cards and buttons, and the messages for every refusal (no connection to Discord)."""

import asyncio

import pytest

from bot.adapters.driving.api.errors import describe
from bot.adapters.driving.discord.ui.learn import (
    MAX_LEARN_BUTTONS,
    LearnButton,
    ReactionButton,
    nugget_embed,
    nugget_view,
    welcome_embed,
    welcome_view,
)
from bot.adapters.driving.discord.ui.messages import explain
from bot.core.domain import errors
from bot.core.domain.errors import DomainError, NuggetNotPending
from bot.core.domain.nugget import NuggetStatus, Reaction
from bot.core.ports.driving.queries.learning import KnowledgeChannel, NuggetCard

CARD = NuggetCard(
    nugget_id=7,
    channel_id=1234567890123456789,
    title="Tuples",
    body="Immutable.",
    submitted_by=987654321098765432,
    reaction=None,
)


def parse(button_class, custom_id):
    """What a click on a button with this custom ID acts on, as discord.py rebuilds it after a restart."""
    match = button_class.__discord_ui_compiled_template__.fullmatch(custom_id)
    assert match is not None, custom_id
    return asyncio.run(button_class.from_custom_id(None, None, match))


def test_a_learn_button_carries_its_channel():
    button = parse(LearnButton, LearnButton(1234567890123456789).custom_id)
    assert button.channel_id == 1234567890123456789


@pytest.mark.parametrize("reaction", list(Reaction))
def test_a_reaction_button_carries_its_nugget_and_reaction(reaction):
    button = parse(ReactionButton, ReactionButton(7, reaction).custom_id)
    assert (button.nugget_id, button.reaction) == (7, reaction)


def test_the_welcome_card_for_one_channel_has_one_learn_button():
    channels = [KnowledgeChannel(channel_id=10, guild_id=1, name="python")]

    [button] = welcome_view(channels).children

    assert (button.item.label, button.custom_id) == ("Learn", "knowledge:learn:10")
    assert "<#10>" in welcome_embed("Pythonistas", channels).description


def test_the_welcome_card_has_a_learn_button_per_channel_up_to_discords_limit():
    channels = [KnowledgeChannel(channel_id=i, guild_id=1, name=f"{'very-long-name-' * 6}{i}") for i in range(1, 31)]

    buttons = welcome_view(channels).children

    assert len(buttons) == MAX_LEARN_BUTTONS
    assert buttons[0].custom_id == "knowledge:learn:1"
    assert all(button.item.label.startswith("Learn: #") and len(button.item.label) <= 80 for button in buttons)


@pytest.mark.parametrize(
    ("reaction", "like_style", "dislike_style"),
    [(None, "secondary", "secondary"), (Reaction.LIKE, "success", "secondary"), (Reaction.DISLIKE, "secondary", "danger")],
)
def test_the_card_highlights_the_members_reaction_and_offers_the_next_nugget(reaction, like_style, dislike_style):
    card = NuggetCard(**{**CARD.__dict__, "reaction": reaction})

    like, dislike, next_nugget = nugget_view(card).children

    assert (like.custom_id, like.item.style.name) == ("knowledge:react:7:like", like_style)
    assert (dislike.custom_id, dislike.item.style.name) == ("knowledge:react:7:dislike", dislike_style)
    assert (next_nugget.custom_id, next_nugget.item.label) == (f"knowledge:learn:{CARD.channel_id}", "Next nugget")


def test_the_card_shows_the_nugget_its_channel_and_who_contributed_it():
    embed = nugget_embed(CARD)

    assert (embed.title, embed.description) == ("Tuples", "Immutable.")
    assert [(field.name, field.value) for field in embed.fields] == [
        ("Channel", f"<#{CARD.channel_id}>"),
        ("Contributed by", "<@987654321098765432>"),
    ]
    assert "Like or Dislike" in embed.footer.text


def domain_errors():
    for name in dir(errors):
        value = getattr(errors, name)
        if isinstance(value, type) and issubclass(value, DomainError) and value is not DomainError:
            yield value(NuggetStatus.APPROVED) if value is NuggetNotPending else value()


@pytest.mark.parametrize("error", list(domain_errors()), ids=lambda error: type(error).__name__)
def test_every_refusal_has_its_own_message_in_discord_and_in_the_api(error):
    assert explain(error) != explain(DomainError())
    status, detail = describe(error)
    assert (status, detail) != describe(DomainError())
    assert 400 <= status < 500
