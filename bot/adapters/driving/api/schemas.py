"""The API's request and response bodies.

Discord IDs (snowflakes) go out as strings, as Discord's own API sends them:
they can exceed the largest integer JavaScript represents exactly. They come
in as strings or numbers.
"""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, PlainSerializer

from bot.core.domain.nugget import NuggetStatus
from bot.core.ports.driving.queries.curation import NuggetSummary
from bot.core.ports.driving.queries.learning import KnowledgeChannel

# Discord IDs and the database's integers are signed 64-bit.
MAX_ID = 2**63 - 1

Snowflake = Annotated[int, Field(gt=0, le=MAX_ID), PlainSerializer(str, return_type=str, when_used="json")]


class SubmitNuggetBody(BaseModel):
    channel_id: Snowflake = Field(description="The knowledge channel the nugget is for.")
    title: str = Field(description="1 to 256 characters, on one line.")
    body: str = Field(description="1 to 4000 characters. Discord Markdown and line breaks are kept.")


class SubmittedNugget(BaseModel):
    id: int
    status: NuggetStatus


class ReviewedNugget(BaseModel):
    id: int
    status: NuggetStatus


class Channel(BaseModel):
    id: Snowflake
    guild_id: Snowflake
    name: str

    @classmethod
    def of(cls, channel: KnowledgeChannel) -> "Channel":
        return cls(id=channel.channel_id, guild_id=channel.guild_id, name=channel.name)


class Nugget(BaseModel):
    id: int
    guild_id: Snowflake
    channel_id: Snowflake
    title: str
    body: str
    status: NuggetStatus
    submitted_by: Snowflake
    submitted_at: datetime
    reviewed_by: Snowflake | None
    reviewed_at: datetime | None
    views: int = Field(description="How many members have been shown it.")
    likes: int
    dislikes: int

    @classmethod
    def of(cls, nugget: NuggetSummary) -> "Nugget":
        return cls(
            id=nugget.nugget_id,
            guild_id=nugget.guild_id,
            channel_id=nugget.channel_id,
            title=nugget.title,
            body=nugget.body,
            status=nugget.status,
            submitted_by=nugget.submitted_by,
            submitted_at=nugget.submitted_at,
            reviewed_by=nugget.reviewed_by,
            reviewed_at=nugget.reviewed_at,
            views=nugget.views,
            likes=nugget.likes,
            dislikes=nugget.dislikes,
        )


class Problem(BaseModel):
    """The body of every refusal."""

    detail: str
    error: str | None = Field(default=None, description="The refusal's name, such as NotAnApprover.")
