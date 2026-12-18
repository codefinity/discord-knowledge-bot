"""The REST API, over the real use cases (wired by main.build_use_cases) and fake driven ports."""

import pytest
from fastapi.testclient import TestClient

from bot.adapters.driving.api.app import create_app
from bot.adapters.driving.api.auth import AuthenticationUnavailable
from bot.core.domain.nugget import NuggetStatus
from main import build_use_cases
from tests.fakes import (
    ADMIN_ID,
    CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    KNOWLEDGE_CHANNEL_IDS,
    MODERATOR_CHANNEL_IDS,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    PLAIN_CHANNEL_ID,
    add_nugget,
)

MEMBER = {"Authorization": "Bearer member-token"}
ADMIN = {"Authorization": "Bearer admin-token"}


class FakeAuthenticator:
    def __init__(self) -> None:
        self.tokens = {"member-token": MEMBER_ID, "admin-token": ADMIN_ID}
        self.unavailable = False

    async def authenticate(self, token):
        if self.unavailable:
            raise AuthenticationUnavailable("Discord is down")
        return self.tokens.get(token)


class Bot:
    ready = True


@pytest.fixture
def authenticator():
    return FakeAuthenticator()


@pytest.fixture
def bot():
    return Bot()


@pytest.fixture
def api(platform, store, authenticator, bot):
    _, api_use_cases = build_use_cases(
        platform=platform,
        nuggets=store,
        views=store,
        reactions=store,
        reader=store,
        knowledge_channel_ids=KNOWLEDGE_CHANNEL_IDS,
        moderator_channel_ids=MODERATOR_CHANNEL_IDS,
    )
    app = create_app(api_use_cases, authenticator, is_bot_ready=lambda: bot.ready)
    with TestClient(app) as client:
        yield client


def submit(api, channel_id=CHANNEL_ID, title="Tuples", body="They are immutable.", headers=MEMBER):
    return api.post("/nuggets", json={"channel_id": channel_id, "title": title, "body": body}, headers=headers)


# --- Authentication -----------------------------------------------------------


def test_health_needs_no_token(api, bot):
    assert api.get("/health").json() == {"status": "ok", "discord": "connected"}
    bot.ready = False
    assert api.get("/health").json() == {"status": "ok", "discord": "connecting"}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/channels"),
        ("post", "/nuggets"),
        ("get", "/nuggets/mine"),
        ("get", f"/channels/{CHANNEL_ID}/nuggets"),
        ("post", "/nuggets/1/approve"),
        ("post", "/nuggets/1/reject"),
    ],
)
def test_every_route_needs_a_discord_token(api, method, path):
    for headers in ({}, {"Authorization": "Bearer not-a-real-token"}, {"Authorization": "Basic abc"}):
        response = api.request(method, path, headers=headers)
        assert response.status_code == 401, headers
        assert response.headers["WWW-Authenticate"] == "Bearer"


def test_the_api_waits_for_the_bot_to_connect(api, bot):
    bot.ready = False
    response = api.get("/channels", headers=MEMBER)
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "5"


def test_the_api_says_so_when_discord_cannot_check_a_token(api, authenticator):
    authenticator.unavailable = True
    assert api.get("/channels", headers=MEMBER).status_code == 503


# --- Submitters ---------------------------------------------------------------


def test_lists_the_knowledge_channels_the_caller_can_see_with_ids_as_strings(api):
    response = api.get("/channels", headers=MEMBER)

    assert response.status_code == 200
    assert response.json()[:2] == [
        {"id": str(OTHER_CHANNEL_ID), "guild_id": str(GUILD_ID), "name": "Algorithms"},
        {"id": str(CHANNEL_ID), "guild_id": str(GUILD_ID), "name": "python"},
    ]


def test_submitting_a_nugget_returns_its_id_and_pending_status(api, store):
    response = submit(api, channel_id=str(CHANNEL_ID))  # a snowflake may come as a string

    assert response.status_code == 201
    nugget_id = response.json()["id"]
    assert response.json() == {"id": nugget_id, "status": "pending"}
    assert store.nuggets[nugget_id].submitted_by == MEMBER_ID


def test_a_submitter_follows_their_nuggets(api):
    nugget_id = submit(api).json()["id"]

    [nugget] = api.get("/nuggets/mine", headers=MEMBER).json()

    assert nugget["id"] == nugget_id
    assert nugget["status"] == "pending"
    assert nugget["channel_id"] == str(CHANNEL_ID)
    assert nugget["submitted_by"] == str(MEMBER_ID)
    assert (nugget["reviewed_by"], nugget["reviewed_at"]) == (None, None)
    assert (nugget["views"], nugget["likes"], nugget["dislikes"]) == (0, 0, 0)


@pytest.mark.parametrize(
    ("channel_id", "status", "error"),
    [
        (PLAIN_CHANNEL_ID, 404, "NotAKnowledgeChannel"),
        (HIDDEN_CHANNEL_ID, 403, "CannotViewChannel"),
    ],
)
def test_submitting_to_a_channel_the_caller_may_not_use_is_refused(api, store, channel_id, status, error):
    response = submit(api, channel_id=channel_id)

    assert response.status_code == status
    assert response.json()["error"] == error
    assert store.nuggets == {}


@pytest.mark.parametrize(("title", "body", "error"), [(" ", "Text", "InvalidTitle"), ("Title", "", "InvalidBody")])
def test_submitting_a_blank_nugget_is_refused(api, title, body, error):
    response = submit(api, title=title, body=body)

    assert response.status_code == 422
    assert response.json()["error"] == error


def test_submitting_without_a_channel_is_refused(api):
    response = api.post("/nuggets", json={"title": "Tuples", "body": "Immutable."}, headers=MEMBER)
    assert response.status_code == 422


# --- Approvers ----------------------------------------------------------------


def test_an_approver_lists_the_pending_nuggets_of_a_channel(api, store):
    pending = add_nugget(store, status=NuggetStatus.PENDING)
    add_nugget(store, status=NuggetStatus.APPROVED)

    response = api.get(f"/channels/{CHANNEL_ID}/nuggets", params={"status": "pending"}, headers=ADMIN)

    assert response.status_code == 200
    assert [nugget["id"] for nugget in response.json()] == [pending]


def test_listing_with_an_unknown_status_is_refused(api):
    response = api.get(f"/channels/{CHANNEL_ID}/nuggets", params={"status": "maybe"}, headers=ADMIN)
    assert response.status_code == 422


def test_a_member_who_is_not_an_approver_cannot_list_a_channels_nuggets(api):
    response = api.get(f"/channels/{CHANNEL_ID}/nuggets", headers=MEMBER)

    assert response.status_code == 403
    assert response.json()["error"] == "NotAnApprover"


@pytest.mark.parametrize(("action", "status"), [("approve", "approved"), ("reject", "rejected")])
def test_an_approver_reviews_a_nugget(api, store, action, status):
    nugget_id = submit(api).json()["id"]

    response = api.post(f"/nuggets/{nugget_id}/{action}", headers=ADMIN)

    assert response.status_code == 200
    assert response.json() == {"id": nugget_id, "status": status}
    assert store.nuggets[nugget_id].reviewed_by == ADMIN_ID
    [mine] = api.get("/nuggets/mine", headers=MEMBER).json()
    assert (mine["status"], mine["reviewed_by"]) == (status, str(ADMIN_ID))


def test_reviewing_twice_is_refused(api):
    nugget_id = submit(api).json()["id"]
    api.post(f"/nuggets/{nugget_id}/approve", headers=ADMIN)

    response = api.post(f"/nuggets/{nugget_id}/reject", headers=ADMIN)

    assert response.status_code == 409
    assert response.json() == {"detail": "That nugget has already been approved.", "error": "NuggetNotPending"}


def test_a_member_who_is_not_an_approver_cannot_review(api, store):
    nugget_id = submit(api).json()["id"]

    response = api.post(f"/nuggets/{nugget_id}/approve", headers=MEMBER)

    assert response.status_code == 403
    assert store.nuggets[nugget_id].status is NuggetStatus.PENDING


def test_reviewing_an_unknown_nugget_is_refused(api):
    response = api.post("/nuggets/404/approve", headers=ADMIN)
    assert (response.status_code, response.json()["error"]) == (404, "NuggetNotFound")


def test_the_openapi_document_describes_the_bearer_token(api):
    schema = api.get("/openapi.json").json()
    assert schema["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"


@pytest.mark.parametrize("path", ["/nuggets/0/approve", f"/nuggets/{2**63}/approve", f"/nuggets/{10**30}/reject"])
def test_a_nugget_id_out_of_range_is_refused_before_the_database(api, path):
    assert api.post(path, headers=ADMIN).status_code == 422


def test_a_channel_id_out_of_range_is_refused_before_the_database(api):
    assert api.get(f"/channels/{2**64}/nuggets", headers=ADMIN).status_code == 422
    assert submit(api, channel_id=2**64).status_code == 422
