"""The REST API: submit nuggets, and approve or reject them (driving adapter).

Every route except /health needs a Discord OAuth2 access token (see auth.py).
The routes call the core only through driving ports, like the Discord adapter.
docs/API.md describes the routes; FastAPI also serves them at /docs.
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from bot.adapters.driving.api.auth import AuthenticationUnavailable, Authenticator
from bot.adapters.driving.api.errors import domain_error_handler
from bot.adapters.driving.api.schemas import (
    MAX_ID,
    Channel,
    Nugget,
    Problem,
    ReviewedNugget,
    SubmitNuggetBody,
    SubmittedNugget,
)
from bot.adapters.driving.api.use_cases import ApiUseCases
from bot.core.domain.errors import DomainError
from bot.core.domain.nugget import NuggetStatus, Verdict
from bot.core.ports.driving.commands.curation import ReviewNuggetRequest, SubmitNuggetRequest
from bot.core.ports.driving.queries.curation import ListChannelNuggetsRequest, ListMyNuggetsRequest
from bot.core.ports.driving.queries.learning import ListKnowledgeChannelsRequest

DESCRIPTION = """\
Submit nuggets of knowledge for the bot's channels, and approve or reject them.

Send a Discord OAuth2 access token with the `identify` scope, issued for the
bot's application, as `Authorization: Bearer <token>`. Anyone who can see a
knowledge channel can submit to it. Members with the Manage Server permission
in its server approve or reject its nuggets.
"""

# Path parameters outside this range would overflow SQLite's integers.
NuggetId = Annotated[int, Path(gt=0, le=MAX_ID)]
ChannelId = Annotated[int, Path(gt=0, le=MAX_ID)]

_REFUSALS: dict[int | str, dict] = {
    status.HTTP_401_UNAUTHORIZED: {"model": Problem, "description": "No valid Discord token"},
    status.HTTP_403_FORBIDDEN: {"model": Problem, "description": "Not allowed"},
    status.HTTP_404_NOT_FOUND: {"model": Problem, "description": "No such channel or nugget"},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": Problem, "description": "Discord not reachable yet"},
}


def create_app(
    use_cases: ApiUseCases,
    authenticator: Authenticator,
    *,
    is_bot_ready: Callable[[], bool] = lambda: True,
) -> FastAPI:
    """Build the API. is_bot_ready tells whether the Discord client is connected and its cache filled."""
    app = FastAPI(title="Knowledge bot API", version="1.0", description=DESCRIPTION)
    app.add_exception_handler(DomainError, domain_error_handler)
    bearer = HTTPBearer(
        auto_error=False,
        description="A Discord OAuth2 access token with the identify scope, issued for the bot's application.",
    )

    async def current_user(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> int:
        """The Discord user ID of the member calling, from their token."""
        if credentials is None:
            raise _unauthorized("Send a Discord access token as 'Authorization: Bearer <token>'.")
        # Until the client is ready, the bot cannot see channels or members,
        # and every check would wrongly refuse.
        if not is_bot_ready():
            raise _unavailable("The bot is still connecting to Discord. Try again in a moment.")
        try:
            user_id = await authenticator.authenticate(credentials.credentials)
        except AuthenticationUnavailable:
            raise _unavailable("Couldn't check your token with Discord. Try again in a moment.") from None
        if user_id is None:
            raise _unauthorized(
                "That token is not valid: it has expired or been revoked, lacks the identify scope, "
                "or was issued for another application."
            )
        return user_id

    CurrentUser = Annotated[int, Depends(current_user)]

    @app.get("/health", tags=["status"])
    async def health() -> dict[str, str]:
        """Whether the API is up, and the bot connected to Discord. Needs no token."""
        return {"status": "ok", "discord": "connected" if is_bot_ready() else "connecting"}

    @app.get("/channels", tags=["channels"], responses=_REFUSALS)
    async def list_channels(user_id: CurrentUser) -> list[Channel]:
        """The knowledge channels you can see, and so submit nuggets to."""
        channels = await use_cases.list_knowledge_channels.execute(
            ListKnowledgeChannelsRequest(user_id=user_id)
        )
        return [Channel.of(channel) for channel in channels]

    @app.post(
        "/nuggets",
        tags=["submitters"],
        status_code=status.HTTP_201_CREATED,
        responses={**_REFUSALS, status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": Problem}},
    )
    async def submit_nugget(body: SubmitNuggetBody, user_id: CurrentUser) -> SubmittedNugget:
        """Submit a nugget for a knowledge channel. It is shown to members once approved."""
        nugget_id = await use_cases.submit_nugget.execute(
            SubmitNuggetRequest(
                actor_id=user_id, channel_id=body.channel_id, title=body.title, body=body.body
            )
        )
        return SubmittedNugget(id=nugget_id, status=NuggetStatus.PENDING)

    @app.get("/nuggets/mine", tags=["submitters"], responses=_REFUSALS)
    async def list_my_nuggets(user_id: CurrentUser) -> list[Nugget]:
        """The nuggets you submitted, oldest first, with their review and reactions."""
        nuggets = await use_cases.list_my_nuggets.execute(ListMyNuggetsRequest(actor_id=user_id))
        return [Nugget.of(nugget) for nugget in nuggets]

    @app.get("/channels/{channel_id}/nuggets", tags=["approvers"], responses=_REFUSALS)
    async def list_channel_nuggets(
        channel_id: ChannelId,
        user_id: CurrentUser,
        nugget_status: Annotated[
            NuggetStatus | None, Query(alias="status", description="Only nuggets with this status.")
        ] = None,
    ) -> list[Nugget]:
        """A channel's nuggets, oldest first: for example `?status=pending` for those to review."""
        nuggets = await use_cases.list_channel_nuggets.execute(
            ListChannelNuggetsRequest(actor_id=user_id, channel_id=channel_id, status=nugget_status)
        )
        return [Nugget.of(nugget) for nugget in nuggets]

    async def review(nugget_id: int, user_id: int, verdict: Verdict) -> ReviewedNugget:
        await use_cases.review_nugget.execute(
            ReviewNuggetRequest(actor_id=user_id, nugget_id=nugget_id, verdict=verdict)
        )
        reviewed = NuggetStatus.APPROVED if verdict is Verdict.APPROVE else NuggetStatus.REJECTED
        return ReviewedNugget(id=nugget_id, status=reviewed)

    review_refusals = {**_REFUSALS, status.HTTP_409_CONFLICT: {"model": Problem}}

    @app.post("/nuggets/{nugget_id}/approve", tags=["approvers"], responses=review_refusals)
    async def approve_nugget(nugget_id: NuggetId, user_id: CurrentUser) -> ReviewedNugget:
        """Approve a pending nugget. Members of its channel start to be shown it."""
        return await review(nugget_id, user_id, Verdict.APPROVE)

    @app.post("/nuggets/{nugget_id}/reject", tags=["approvers"], responses=review_refusals)
    async def reject_nugget(nugget_id: NuggetId, user_id: CurrentUser) -> ReviewedNugget:
        """Reject a pending nugget. It is never shown."""
        return await review(nugget_id, user_id, Verdict.REJECT)

    return app


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"}
    )


def _unavailable(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=detail, headers={"Retry-After": "5"})
