"""Features 1 to 7: members learn a channel's nuggets one at a time, never the same twice, and react to them."""

import asyncio
import copy

import pytest

from bot.core.domain.errors import (
    CannotViewChannel,
    NotAKnowledgeChannel,
    NuggetNotFound,
    NuggetNotShown,
)
from bot.core.domain.nugget import NuggetStatus, Reaction
from bot.core.ports.driving.commands.learning import ReactToNuggetRequest, ShowNextNuggetRequest
from bot.core.ports.driving.queries.learning import (
    GetNuggetCardRequest,
    KnowledgeChannel,
    ListKnowledgeChannelsRequest,
    NuggetCard,
)
from bot.core.use_cases.commands.react_to_nugget import ReactToNugget
from bot.core.use_cases.commands.show_next_nugget import ShowNextNugget
from bot.core.use_cases.queries.get_nugget_card import GetNuggetCard
from bot.core.use_cases.queries.list_knowledge_channels import ListKnowledgeChannels
from tests.fakes import (
    CHANNEL_ID,
    ELSEWHERE_CHANNEL_ID,
    GONE_CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    KNOWLEDGE_CHANNEL_IDS,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    OTHER_GUILD_ID,
    OTHER_MEMBER_ID,
    PLAIN_CHANNEL_ID,
    STRANGER_ID,
    add_nugget,
)


def show_next(platform, store, *, user_id=MEMBER_ID, channel_id=CHANNEL_ID):
    use_case = ShowNextNugget(
        platform=platform, nuggets=store, views=store, knowledge_channel_ids=KNOWLEDGE_CHANNEL_IDS
    )
    return asyncio.run(use_case.execute(ShowNextNuggetRequest(user_id=user_id, channel_id=channel_id)))


def react(store, nugget_id, reaction, *, user_id=MEMBER_ID):
    use_case = ReactToNugget(views=store, reactions=store)
    asyncio.run(use_case.execute(ReactToNuggetRequest(user_id=user_id, nugget_id=nugget_id, reaction=reaction)))


def get_card(store, nugget_id, *, user_id=MEMBER_ID):
    use_case = GetNuggetCard(reader=store)
    return asyncio.run(use_case.execute(GetNuggetCardRequest(user_id=user_id, nugget_id=nugget_id)))


def list_channels(platform, *, user_id=MEMBER_ID, guild_id=None):
    use_case = ListKnowledgeChannels(platform=platform, knowledge_channel_ids=KNOWLEDGE_CHANNEL_IDS)
    return asyncio.run(use_case.execute(ListKnowledgeChannelsRequest(user_id=user_id, guild_id=guild_id)))


# --- ShowNextNugget (features 2, 5, 6 and 7) ----------------------------------


def test_learn_shows_an_approved_nugget_and_records_it(platform, store):
    nugget_id = add_nugget(store)

    assert show_next(platform, store) == nugget_id
    assert store.views == {(MEMBER_ID, nugget_id)}


def test_a_member_is_never_shown_the_same_nugget_twice(platform, store):
    first, second = add_nugget(store), add_nugget(store)

    shown = [show_next(platform, store) for _ in range(3)]

    assert shown == [first, second, None]  # in the order they were submitted, then none left


def test_each_member_is_shown_every_nugget_once(platform, store):
    first, second = add_nugget(store), add_nugget(store)

    assert show_next(platform, store, user_id=MEMBER_ID) == first
    assert show_next(platform, store, user_id=OTHER_MEMBER_ID) == first
    assert show_next(platform, store, user_id=MEMBER_ID) == second


def test_learn_shows_only_the_nuggets_of_that_channel(platform, store):
    add_nugget(store, channel_id=OTHER_CHANNEL_ID)
    this_channel = add_nugget(store, channel_id=CHANNEL_ID)

    assert show_next(platform, store, channel_id=CHANNEL_ID) == this_channel
    assert show_next(platform, store, channel_id=CHANNEL_ID) is None


@pytest.mark.parametrize("status", [NuggetStatus.PENDING, NuggetStatus.REJECTED])
def test_learn_never_shows_a_nugget_that_is_not_approved(platform, store, status):
    add_nugget(store, status=status)

    assert show_next(platform, store) is None
    assert store.views == set()


def test_a_new_approved_nugget_is_shown_after_the_member_saw_all_the_others(platform, store):
    first = add_nugget(store)
    assert show_next(platform, store) == first
    assert show_next(platform, store) is None

    newer = add_nugget(store)

    assert show_next(platform, store) == newer


def test_when_two_clicks_pick_the_same_nugget_the_second_gets_the_next_one(platform, store):
    first, second = add_nugget(store), add_nugget(store)

    def other_click_records_it_first(user_id, nugget_id):
        if nugget_id == first:
            store.views.add((user_id, nugget_id))

    store.before_record_shown = other_click_records_it_first

    assert show_next(platform, store) == second
    assert store.views == {(MEMBER_ID, first), (MEMBER_ID, second)}


@pytest.mark.parametrize("channel_id", [PLAIN_CHANNEL_ID, GONE_CHANNEL_ID, 12345])
def test_learn_refuses_a_channel_that_is_not_a_knowledge_channel(platform, store, channel_id):
    add_nugget(store, channel_id=channel_id)
    with pytest.raises(NotAKnowledgeChannel):
        show_next(platform, store, channel_id=channel_id)


def test_learn_refuses_a_member_who_cannot_see_the_channel(platform, store):
    # For example, a Learn button in a direct message after the member lost access.
    add_nugget(store, channel_id=HIDDEN_CHANNEL_ID)
    with pytest.raises(CannotViewChannel):
        show_next(platform, store, channel_id=HIDDEN_CHANNEL_ID)
    assert store.views == set()


def test_learn_refuses_someone_who_left_the_server(platform, store):
    add_nugget(store)
    with pytest.raises(CannotViewChannel):
        show_next(platform, store, user_id=STRANGER_ID)


# --- ReactToNugget (features 3 and 4) -----------------------------------------


def test_a_member_can_like_a_nugget_they_were_shown(platform, store):
    nugget_id = add_nugget(store)
    show_next(platform, store)

    react(store, nugget_id, Reaction.LIKE)

    assert store.reactions == {(MEMBER_ID, nugget_id): Reaction.LIKE}


def test_a_new_reaction_replaces_the_old_one(platform, store):
    nugget_id = add_nugget(store)
    show_next(platform, store)

    react(store, nugget_id, Reaction.LIKE)
    react(store, nugget_id, Reaction.DISLIKE)

    assert store.reactions == {(MEMBER_ID, nugget_id): Reaction.DISLIKE}


def test_reactions_are_recorded_per_member(platform, store):
    nugget_id = add_nugget(store)
    show_next(platform, store, user_id=MEMBER_ID)
    show_next(platform, store, user_id=OTHER_MEMBER_ID)

    react(store, nugget_id, Reaction.LIKE, user_id=MEMBER_ID)
    react(store, nugget_id, Reaction.DISLIKE, user_id=OTHER_MEMBER_ID)

    assert store.reactions == {
        (MEMBER_ID, nugget_id): Reaction.LIKE,
        (OTHER_MEMBER_ID, nugget_id): Reaction.DISLIKE,
    }


def test_a_member_cannot_react_to_a_nugget_they_were_not_shown(platform, store):
    nugget_id = add_nugget(store)
    show_next(platform, store, user_id=OTHER_MEMBER_ID)

    with pytest.raises(NuggetNotShown):
        react(store, nugget_id, Reaction.LIKE, user_id=MEMBER_ID)
    with pytest.raises(NuggetNotShown):
        react(store, 404, Reaction.LIKE)
    assert store.reactions == {}


# --- GetNuggetCard ------------------------------------------------------------


def test_the_card_shows_the_nugget_and_the_members_reaction(platform, store):
    nugget_id = add_nugget(store, title="Tuples", body="They are immutable.")
    show_next(platform, store)

    assert get_card(store, nugget_id) == NuggetCard(
        nugget_id=nugget_id,
        channel_id=CHANNEL_ID,
        title="Tuples",
        body="They are immutable.",
        submitted_by=OTHER_MEMBER_ID,
        reaction=None,
    )
    react(store, nugget_id, Reaction.LIKE)
    assert get_card(store, nugget_id).reaction is Reaction.LIKE


def test_the_card_of_a_nugget_not_shown_to_the_member_is_refused(platform, store):
    nugget_id = add_nugget(store)
    with pytest.raises(NuggetNotFound):
        get_card(store, nugget_id)
    with pytest.raises(NuggetNotFound):
        get_card(store, 404)


# --- ListKnowledgeChannels (feature 1's welcome card, and the API) ------------


def test_lists_the_knowledge_channels_the_member_can_see_sorted_by_name(platform):
    # Not the hidden channel, the one the bot cannot see, or the plain text channel.
    assert list_channels(platform, guild_id=GUILD_ID) == [
        KnowledgeChannel(channel_id=OTHER_CHANNEL_ID, guild_id=GUILD_ID, name="Algorithms"),
        KnowledgeChannel(channel_id=CHANNEL_ID, guild_id=GUILD_ID, name="python"),
    ]


def test_lists_the_channels_of_every_server_unless_one_is_given(platform):
    channel_ids = [channel.channel_id for channel in list_channels(platform)]
    assert channel_ids == [OTHER_CHANNEL_ID, CHANNEL_ID, ELSEWHERE_CHANNEL_ID]
    assert [c.channel_id for c in list_channels(platform, guild_id=OTHER_GUILD_ID)] == [ELSEWHERE_CHANNEL_ID]


def test_lists_no_channel_for_someone_in_no_server(platform):
    assert list_channels(platform, user_id=STRANGER_ID) == []


# --- Queries change nothing ---------------------------------------------------


def test_queries_change_nothing(platform, store):
    nugget_id = add_nugget(store)
    show_next(platform, store)
    react(store, nugget_id, Reaction.LIKE)
    state = [platform.__dict__, {k: v for k, v in store.__dict__.items() if not k.startswith("before_")}]
    before = copy.deepcopy(state)

    get_card(store, nugget_id)
    list_channels(platform)
    list_channels(platform, guild_id=GUILD_ID)

    assert state == before
