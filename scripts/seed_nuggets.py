"""Adds the nuggets in a JSON file to the database, already approved, so members are shown them at once.

    uv run python -m scripts.seed_nuggets                       # the nuggets in scripts/nuggets.json
    uv run python -m scripts.seed_nuggets other.json
    uv run python -m scripts.seed_nuggets --guild-id 123 --author-id 456   # without asking Discord
    uv run python -m scripts.seed_nuggets --profile dev --channel Philosophy=789   # into another channel

This is an operator's tool and, like main.py, a composition root of its own. It
writes through the write side's repository rather than the use cases, because
no member's permission is involved, and approves each nugget with the domain's
own rule (Nugget.review). The nuggets are recorded as submitted and approved by
the bot itself (its Discord user ID) unless --author-id says otherwise. Each
channel's server is looked up in Discord with DISCORD_TOKEN, unless --guild-id
is given.

A nugget whose title its channel already has is skipped, so running the script
again adds only the new ones. Members are shown nuggets in the order they were
added, so the order in the file is the order they learn them in.

The settings come from .env, or from .env.<profile> with --profile, as for
main.py. --channel LABEL=ID adds the nuggets labelled LABEL to another channel
than the file's, such as one in a test server; with --channel, only the
channels it names are added.

The file is a list of channels: {"label", "channel_id", "nuggets": [{"title", "body"}]}.
"""

import argparse
import asyncio
import json
from dataclasses import dataclass, replace
from pathlib import Path

import httpx

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.nugget_repository import SqlAlchemyNuggetRepository
from bot.adapters.driven.sqlite.nugget_reader import SqliteNuggetReader
from bot.core.domain.errors import DomainError
from bot.core.domain.nugget import BODY_MAX_LENGTH, TITLE_MAX_LENGTH, NewNugget, Verdict, clean_body, clean_title
from main import check_separate, default_database_path, env_file, parse_channel_ids, read_env

DEFAULT_FILE = Path(__file__).with_name("nuggets.json")
DISCORD_API = "https://discord.com/api/v10"


class SeedError(Exception):
    """A problem the person running the script has to fix. main() prints it and stops."""


@dataclass(frozen=True)
class SeedNugget:
    title: str
    body: str


@dataclass(frozen=True)
class SeedChannel:
    channel_id: int
    label: str
    nuggets: tuple[SeedNugget, ...]


def load_seed_file(path: Path) -> list[SeedChannel]:
    """Read and check the file. Titles and texts are cleaned as if they had been submitted."""
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SeedError(f"Could not read {path}: {error}") from None

    channels = []
    for entry in entries:
        label = entry.get("label") or str(entry["channel_id"])
        nuggets = []
        for item in entry["nuggets"]:
            try:
                nuggets.append(SeedNugget(title=clean_title(item["title"]), body=clean_body(item["body"])))
            except DomainError:
                raise SeedError(
                    f"{label}: {item['title']!r} needs a title of 1 to {TITLE_MAX_LENGTH} characters "
                    f"and a text of 1 to {BODY_MAX_LENGTH}."
                ) from None
        titles = [nugget.title for nugget in nuggets]
        if len(set(titles)) != len(titles):
            raise SeedError(f"{label}: two nuggets have the same title.")
        channels.append(SeedChannel(channel_id=int(entry["channel_id"]), label=label, nuggets=tuple(nuggets)))
    return channels


def parse_channel_option(raw: str) -> tuple[str, int]:
    """Parse --channel LABEL=CHANNEL_ID."""
    label, equals, channel_id = raw.partition("=")
    if not equals or not label.strip() or not channel_id.strip().isdecimal():
        raise argparse.ArgumentTypeError(
            f"expected LABEL=CHANNEL_ID, such as Philosophy=123456789012345678, not {raw!r}"
        )
    return label.strip(), int(channel_id)


def move_channels(channels: list[SeedChannel], targets: list[tuple[str, int]]) -> list[SeedChannel]:
    """Keep only the channels whose labels are given, each with the channel ID given for it.

    Labels are matched ignoring case. Several labels may name the same channel.
    """
    by_label = {channel.label.casefold(): channel for channel in channels}
    moved = []
    for label, channel_id in targets:
        channel = by_label.get(label.casefold())
        if channel is None:
            labels = ", ".join(channel.label for channel in channels)
            raise SeedError(f"The file has no channel labelled {label!r}. Its labels are: {labels}.")
        moved.append(replace(channel, channel_id=channel_id))
    return moved


async def look_up_in_discord(
    http: httpx.AsyncClient, token: str, channel_ids: list[int]
) -> tuple[dict[int, int], int]:
    """Return each channel's server ID, and the bot's own user ID, as Discord knows them."""
    headers = {"Authorization": f"Bot {token}"}
    me = await http.get(f"{DISCORD_API}/users/@me", headers=headers)
    if me.status_code == httpx.codes.UNAUTHORIZED:
        raise SeedError("Discord refused the token in DISCORD_TOKEN.")
    me.raise_for_status()

    guild_of = {}
    for channel_id in channel_ids:
        response = await http.get(f"{DISCORD_API}/channels/{channel_id}", headers=headers)
        if response.status_code in (httpx.codes.FORBIDDEN, httpx.codes.NOT_FOUND):
            raise SeedError(
                f"The bot can't see channel {channel_id}. Check the ID, and that the bot is in its server. "
                "To add a channel's nuggets to another channel, pass --channel LABEL=CHANNEL_ID."
            )
        response.raise_for_status()
        guild_id = response.json().get("guild_id")
        if guild_id is None:
            raise SeedError(f"Channel {channel_id} is not a channel in a server.")
        guild_of[channel_id] = int(guild_id)
    return guild_of, int(me.json()["id"])


async def resolve_ids(
    channel_ids: list[int],
    *,
    token: str,
    guild_id: int | None,
    author_id: int | None,
    http: httpx.AsyncClient | None = None,
    settings_file: str = ".env",
) -> tuple[dict[int, int], int]:
    """Each channel's server ID and the author's ID: from the options, or else from Discord."""
    if guild_id is not None and author_id is not None:
        return {channel_id: guild_id for channel_id in channel_ids}, author_id
    if not token:
        raise SeedError(
            "DISCORD_TOKEN is not set, so the channels' server can't be looked up. "
            f"Add the bot's token to {settings_file}, or pass both --guild-id and --author-id."
        )
    client = http if http is not None else httpx.AsyncClient(timeout=10.0)
    try:
        guild_of, bot_id = await look_up_in_discord(client, token, list(dict.fromkeys(channel_ids)))
    except httpx.HTTPError as error:
        raise SeedError(f"Could not ask Discord: {error}") from None
    finally:
        if http is None:
            await client.aclose()
    if guild_id is not None:
        guild_of = {channel_id: guild_id for channel_id in channel_ids}
    return guild_of, author_id if author_id is not None else bot_id


async def seed(
    database_path: Path, channels: list[SeedChannel], *, guild_of: dict[int, int], author_id: int
) -> list[int]:
    """Add each channel's nuggets that it does not have yet, approved. Return how many were added, channel by channel."""
    database = await Database.open(database_path)  # Creates the tables if they don't exist yet.
    try:
        reader = await SqliteNuggetReader.open(database_path)
        try:
            nuggets = SqlAlchemyNuggetRepository(database.sessions)
            added = []
            for channel in channels:
                existing = {nugget.title for nugget in await reader.list_for_channel(channel.channel_id)}
                added.append(0)
                for item in channel.nuggets:
                    if item.title in existing:
                        continue
                    nugget_id = await nuggets.add(
                        NewNugget(
                            guild_id=guild_of[channel.channel_id],
                            channel_id=channel.channel_id,
                            title=item.title,
                            body=item.body,
                            submitted_by=author_id,
                        )
                    )
                    pending = await nuggets.get(nugget_id)
                    assert pending is not None
                    await nuggets.save_review(pending.review(Verdict.APPROVE, author_id))
                    existing.add(item.title)
                    added[-1] += 1
            return added
        finally:
            await reader.close()
    finally:
        await database.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.seed_nuggets",
        description="Add the nuggets in a JSON file to the database, already approved.",
    )
    parser.add_argument("file", nargs="?", type=Path, default=DEFAULT_FILE, help="default: scripts/nuggets.json")
    parser.add_argument("--profile", help="read the settings in .env.PROFILE instead of .env, such as dev")
    parser.add_argument(
        "--channel",
        type=parse_channel_option,
        action="append",
        metavar="LABEL=CHANNEL_ID",
        help="add the nuggets labelled LABEL to this channel instead; then only the channels named are added",
    )
    parser.add_argument("--guild-id", type=int, help="the server of every channel in the file, instead of asking Discord")
    parser.add_argument(
        "--author-id", type=int, help="the Discord user ID to record as submitter and approver, instead of the bot's"
    )
    args = parser.parse_args(argv)

    settings = read_env(args.profile)
    settings_file = env_file(args.profile).name
    token = settings.get("DISCORD_TOKEN", "").strip()
    database_path = Path(settings.get("DATABASE_PATH", "").strip() or default_database_path(args.profile))
    if args.profile is not None:
        check_separate(args.profile, database_path=database_path)
    try:
        channels = load_seed_file(args.file)
        if args.channel:
            channels = move_channels(channels, args.channel)
        guild_of, author_id = asyncio.run(
            resolve_ids(
                [channel.channel_id for channel in channels],
                token=token,
                guild_id=args.guild_id,
                author_id=args.author_id,
                settings_file=settings_file,
            )
        )
        added = asyncio.run(seed(database_path, channels, guild_of=guild_of, author_id=author_id))
    except SeedError as error:
        raise SystemExit(str(error)) from None

    for channel, new in zip(channels, added, strict=True):
        print(
            f"{channel.label}: added {new} nugget(s) to channel {channel.channel_id}; "
            f"{len(channel.nuggets) - new} were already there."
        )
    print(f"Database: {database_path.resolve()}")

    try:
        knowledge_channel_ids = parse_channel_ids(settings.get("KNOWLEDGE_CHANNEL_IDS", ""))
    except ValueError:
        knowledge_channel_ids = frozenset()
    for channel in channels:
        if channel.channel_id not in knowledge_channel_ids:
            print(
                f"Note: {channel.label} ({channel.channel_id}) is not in KNOWLEDGE_CHANNEL_IDS, so members "
                f"won't be shown its nuggets until you add it to {settings_file} and restart the bot."
            )


if __name__ == "__main__":
    main()
