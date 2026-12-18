"""The API's use cases: members submit nuggets, and approvers (Manage Server) approve or reject them."""

import asyncio
import copy
from dataclasses import replace

import pytest

from bot.core.domain.errors import (
    CannotViewChannel,
    InvalidBody,
    InvalidTitle,
    NotAKnowledgeChannel,
    NotAnApprover,
    NuggetNotFound,
    NuggetNotPending,
)
from bot.core.domain.nugget import Nugget, NuggetStatus, Verdict
from bot.core.ports.driving.commands.curation import ReviewNuggetRequest, SubmitNuggetRequest
from bot.core.ports.driving.commands.learning import ShowNextNuggetRequest
from bot.core.ports.driving.queries.curation import ListChannelNuggetsRequest, ListMyNuggetsRequest
from bot.core.use_cases.commands.review_nugget import ReviewNugget
from bot.core.use_cases.commands.show_next_nugget import ShowNextNugget
from bot.core.use_cases.commands.submit_nugget import SubmitNugget
from bot.core.use_cases.queries.list_channel_nuggets import ListChannelNuggets
from bot.core.use_cases.queries.list_my_nuggets import ListMyNuggets
from tests.fakes import (
    ADMIN_ID,
    CHANNEL_ID,
    ELSEWHERE_CHANNEL_ID,
    GONE_CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    KNOWLEDGE_CHANNEL_IDS,
    MEMBER_ID,
    OTHER_ADMIN_ID,
    OTHER_CHANNEL_ID,
    OTHER_GUILD_ID,
    OTHER_MEMBER_ID,
    PLAIN_CHANNEL_ID,
    STRANGER_ID,
    add_nugget,
)


def submit(platform, store, *, actor_id=MEMBER_ID, channel_id=CHANNEL_ID, title="Tuples", body="Immutable."):
    use_case = SubmitNugget(platform=platform, nuggets=store, knowledge_channel_ids=KNOWLEDGE_CHANNEL_IDS)
    request = SubmitNuggetRequest(actor_id=actor_id, channel_id=channel_id, title=title, body=body)
    return asyncio.run(use_case.execute(request))


def review(platform, store, nugget_id, verdict=Verdict.APPROVE, *, actor_id=ADMIN_ID):
    use_case = ReviewNugget(platform=platform, nuggets=store)
    asyncio.run(use_case.execute(ReviewNuggetRequest(actor_id=actor_id, nugget_id=nugget_id, verdict=verdict)))


def list_channel(platform, store, *, actor_id=ADMIN_ID, channel_id=CHANNEL_ID, status=None):
    use_case = ListChannelNuggets(platform=platform, reader=store, knowledge_channel_ids=KNOWLEDGE_CHANNEL_IDS)
    request = ListChannelNuggetsRequest(actor_id=actor_id, channel_id=channel_id, status=status)
    return asyncio.run(use_case.execute(request))


def list_mine(store, *, actor_id=MEMBER_ID):
    return asyncio.run(ListMyNuggets(reader=store).execute(ListMyNuggetsRequest(actor_id=actor_id)))


def ids(nuggets):
    return [nugget.nugget_id for nugget in nuggets]


# --- SubmitNugget -------------------------------------------------------------


def test_a_submitted_nugget_waits_for_review(platform, store):
    nugget_id = submit(platform, store, title="  Tuples\nare immutable ", body="\n You can't change them.\n")

    assert store.nuggets[nugget_id] == Nugget(
        nugget_id=nugget_id,
        guild_id=GUILD_ID,
        channel_id=CHANNEL_ID,
        title="Tuples are immutable",
        body="You can't change them.",
        submitted_by=MEMBER_ID,
        status=NuggetStatus.PENDING,
        reviewed_by=None,
    )


def test_a_nugget_is_saved_with_its_channels_server(platform, store):
    nugget_id = submit(platform, store, channel_id=ELSEWHERE_CHANNEL_ID)
    assert store.nuggets[nugget_id].guild_id == OTHER_GUILD_ID


@pytest.mark.parametrize("channel_id", [PLAIN_CHANNEL_ID, GONE_CHANNEL_ID, 12345])
def test_submitting_to_a_channel_that_is_not_a_knowledge_channel_is_refused(platform, store, channel_id):
    with pytest.raises(NotAKnowledgeChannel):
        submit(platform, store, channel_id=channel_id)
    assert store.nuggets == {}


@pytest.mark.parametrize(
    ("actor_id", "channel_id"),
    [(MEMBER_ID, HIDDEN_CHANNEL_ID), (STRANGER_ID, CHANNEL_ID), (OTHER_MEMBER_ID, ELSEWHERE_CHANNEL_ID)],
)
def test_only_a_member_who_can_see_the_channel_may_submit_to_it(platform, store, actor_id, channel_id):
    with pytest.raises(CannotViewChannel):
        submit(platform, store, actor_id=actor_id, channel_id=channel_id)
    assert store.nuggets == {}


@pytest.mark.parametrize(
    ("title", "body", "error"), [("  ", "Text", InvalidTitle), ("Title", "\n", InvalidBody)]
)
def test_a_nugget_needs_a_title_and_a_body(platform, store, title, body, error):
    with pytest.raises(error):
        submit(platform, store, title=title, body=body)
    assert store.nuggets == {}


# --- ReviewNugget -------------------------------------------------------------


@pytest.mark.parametrize(
    ("verdict", "status"), [(Verdict.APPROVE, NuggetStatus.APPROVED), (Verdict.REJECT, NuggetStatus.REJECTED)]
)
def test_an_approver_reviews_a_pending_nugget(platform, store, verdict, status):
    nugget_id = submit(platform, store)

    review(platform, store, nugget_id, verdict)

    assert (store.nuggets[nugget_id].status, store.nuggets[nugget_id].reviewed_by) == (status, ADMIN_ID)


def test_an_approved_nugget_is_shown_to_members_and_a_rejected_one_is_not(platform, store):
    rejected, approved = submit(platform, store), submit(platform, store)
    review(platform, store, rejected, Verdict.REJECT)
    review(platform, store, approved, Verdict.APPROVE)
    show_next = ShowNextNugget(
        platform=platform, nuggets=store, views=store, knowledge_channel_ids=KNOWLEDGE_CHANNEL_IDS
    )
    request = ShowNextNuggetRequest(user_id=OTHER_MEMBER_ID, channel_id=CHANNEL_ID)

    assert asyncio.run(show_next.execute(request)) == approved
    assert asyncio.run(show_next.execute(request)) is None


@pytest.mark.parametrize("actor_id", [MEMBER_ID, OTHER_ADMIN_ID, STRANGER_ID])
def test_only_a_member_with_manage_server_in_the_nuggets_server_may_review_it(platform, store, actor_id):
    # OTHER_ADMIN manages another server only.
    nugget_id = submit(platform, store)
    for verdict in Verdict:
        with pytest.raises(NotAnApprover):
            review(platform, store, nugget_id, verdict, actor_id=actor_id)
    assert store.nuggets[nugget_id].status is NuggetStatus.PENDING


def test_an_approver_can_still_review_a_nugget_whose_channel_is_gone(platform, store):
    nugget_id = submit(platform, store)
    del platform.channels[CHANNEL_ID]

    review(platform, store, nugget_id)

    assert store.nuggets[nugget_id].status is NuggetStatus.APPROVED


def test_reviewing_an_unknown_nugget_is_refused(platform, store):
    with pytest.raises(NuggetNotFound):
        review(platform, store, 404)


@pytest.mark.parametrize("status", [NuggetStatus.APPROVED, NuggetStatus.REJECTED])
def test_a_review_is_final(platform, store, status):
    nugget_id = add_nugget(store, status=status)
    with pytest.raises(NuggetNotPending) as refusal:
        review(platform, store, nugget_id, Verdict.APPROVE)
    assert refusal.value.status is status


def test_when_two_approvers_review_at_once_the_first_review_stands(platform, store):
    nugget_id = submit(platform, store)
    platform.server_managers.add((GUILD_ID, OTHER_MEMBER_ID))

    def other_approver_rejects_it_first(nugget):
        store.nuggets[nugget_id] = replace(
            store.nuggets[nugget_id], status=NuggetStatus.REJECTED, reviewed_by=OTHER_MEMBER_ID
        )

    store.before_save_review = other_approver_rejects_it_first

    with pytest.raises(NuggetNotPending) as refusal:
        review(platform, store, nugget_id, Verdict.APPROVE)
    assert refusal.value.status is NuggetStatus.REJECTED
    assert store.nuggets[nugget_id].reviewed_by == OTHER_MEMBER_ID


# --- ListChannelNuggets -------------------------------------------------------


def test_an_approver_lists_a_channels_nuggets_by_status(platform, store):
    pending = add_nugget(store, status=NuggetStatus.PENDING)
    approved = add_nugget(store, status=NuggetStatus.APPROVED)
    add_nugget(store, channel_id=OTHER_CHANNEL_ID, status=NuggetStatus.PENDING)

    assert ids(list_channel(platform, store)) == [pending, approved]
    assert ids(list_channel(platform, store, status=NuggetStatus.PENDING)) == [pending]


@pytest.mark.parametrize("actor_id", [MEMBER_ID, OTHER_ADMIN_ID])
def test_only_an_approver_may_list_a_channels_nuggets(platform, store, actor_id):
    with pytest.raises(NotAnApprover):
        list_channel(platform, store, actor_id=actor_id)


def test_listing_a_channel_that_is_not_a_knowledge_channel_is_refused(platform, store):
    with pytest.raises(NotAKnowledgeChannel):
        list_channel(platform, store, channel_id=PLAIN_CHANNEL_ID)


# --- ListMyNuggets ------------------------------------------------------------


def test_a_member_lists_what_they_submitted_in_every_channel(platform, store):
    mine = submit(platform, store, channel_id=CHANNEL_ID)
    submit(platform, store, actor_id=OTHER_MEMBER_ID)
    mine_elsewhere = submit(platform, store, channel_id=ELSEWHERE_CHANNEL_ID)
    review(platform, store, mine)

    nuggets = list_mine(store)

    assert ids(nuggets) == [mine, mine_elsewhere]
    assert [n.status for n in nuggets] == [NuggetStatus.APPROVED, NuggetStatus.PENDING]


def test_curation_queries_change_nothing(platform, store):
    add_nugget(store, status=NuggetStatus.PENDING)
    state = [platform.__dict__, {k: v for k, v in store.__dict__.items() if not k.startswith("before_")}]
    before = copy.deepcopy(state)

    list_channel(platform, store)
    list_mine(store)

    assert state == before
