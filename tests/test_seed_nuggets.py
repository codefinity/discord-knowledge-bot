"""The seed script: the shipped nuggets, adding them approved, and looking up IDs in Discord."""

import asyncio
import json

import httpx
import pytest

from bot.adapters.driven.sqlite.nugget_reader import SqliteNuggetReader
from bot.core.domain.nugget import NuggetStatus
from scripts.seed_nuggets import DEFAULT_FILE, SeedError, load_seed_file, resolve_ids, seed

PHILOSOPHY_ID = 1583410980711305226
PSYCHOLOGY_ID = 1583411250690523136
GUILD_ID = 1234567890123456789
BOT_ID = 1111111111111111111


def read_channel(path, channel_id):
    async def run():
        reader = await SqliteNuggetReader.open(path)
        try:
            return await reader.list_for_channel(channel_id)
        finally:
            await reader.close()

    return asyncio.run(run())


def test_the_shipped_file_has_ten_valid_nuggets_for_each_channel():
    channels = load_seed_file(DEFAULT_FILE)

    assert [(c.label, c.channel_id, len(c.nuggets)) for c in channels] == [
        ("Philosophy", PHILOSOPHY_ID, 10),
        ("Psychology", PSYCHOLOGY_ID, 10),
    ]


def test_seeding_adds_approved_nuggets_in_file_order_once(tmp_path):
    path = tmp_path / "bot.db"
    channels = load_seed_file(DEFAULT_FILE)
    guild_of = {PHILOSOPHY_ID: GUILD_ID, PSYCHOLOGY_ID: GUILD_ID}

    first = asyncio.run(seed(path, channels, guild_of=guild_of, author_id=BOT_ID))
    again = asyncio.run(seed(path, channels, guild_of=guild_of, author_id=BOT_ID))

    assert first == {PHILOSOPHY_ID: 10, PSYCHOLOGY_ID: 10}
    assert again == {PHILOSOPHY_ID: 0, PSYCHOLOGY_ID: 0}
    for channel in channels:
        stored = read_channel(path, channel.channel_id)
        assert [n.title for n in stored] == [n.title for n in channel.nuggets]  # the order members learn them in
        assert {(n.status, n.guild_id, n.submitted_by, n.reviewed_by) for n in stored} == {
            (NuggetStatus.APPROVED, GUILD_ID, BOT_ID, BOT_ID)
        }


def test_seeding_adds_only_the_nuggets_a_channel_does_not_have(tmp_path):
    path = tmp_path / "bot.db"
    [philosophy, _] = load_seed_file(DEFAULT_FILE)
    first_three = type(philosophy)(philosophy.channel_id, philosophy.label, philosophy.nuggets[:3])

    asyncio.run(seed(path, [first_three], guild_of={PHILOSOPHY_ID: GUILD_ID}, author_id=BOT_ID))
    added = asyncio.run(seed(path, [philosophy], guild_of={PHILOSOPHY_ID: GUILD_ID}, author_id=BOT_ID))

    assert added == {PHILOSOPHY_ID: 7}
    assert len(read_channel(path, PHILOSOPHY_ID)) == 10


@pytest.mark.parametrize(
    "nugget",
    [{"title": " ", "body": "Text"}, {"title": "Title", "body": "x" * 4001}],
)
def test_a_nugget_of_the_wrong_length_is_refused(tmp_path, nugget):
    path = tmp_path / "nuggets.json"
    path.write_text(json.dumps([{"label": "X", "channel_id": "1", "nuggets": [nugget]}]), encoding="utf-8")
    with pytest.raises(SeedError):
        load_seed_file(path)


def discord(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_ids_are_looked_up_in_discord_with_the_bot_token():
    seen = []

    def handler(request):
        seen.append((request.url.path, request.headers["Authorization"]))
        if request.url.path.endswith("/users/@me"):
            return httpx.Response(200, json={"id": str(BOT_ID)})
        return httpx.Response(200, json={"id": request.url.path.split("/")[-1], "guild_id": str(GUILD_ID)})

    guild_of, author_id = asyncio.run(
        resolve_ids([PHILOSOPHY_ID], token="secret", guild_id=None, author_id=None, http=discord(handler))
    )

    assert (guild_of, author_id) == ({PHILOSOPHY_ID: GUILD_ID}, BOT_ID)
    assert seen == [("/api/v10/users/@me", "Bot secret"), (f"/api/v10/channels/{PHILOSOPHY_ID}", "Bot secret")]


@pytest.mark.parametrize(("path_suffix", "status"), [("/users/@me", 401), ("/channels", 404), ("/channels", 403)])
def test_discord_refusals_are_explained(path_suffix, status):
    def handler(request):
        if path_suffix in request.url.path:
            return httpx.Response(status)
        return httpx.Response(200, json={"id": str(BOT_ID), "guild_id": str(GUILD_ID)})

    with pytest.raises(SeedError):
        asyncio.run(resolve_ids([PHILOSOPHY_ID], token="t", guild_id=None, author_id=None, http=discord(handler)))


def test_both_options_skip_discord_and_neither_without_a_token_is_refused():
    assert asyncio.run(resolve_ids([PHILOSOPHY_ID], token="", guild_id=5, author_id=6)) == ({PHILOSOPHY_ID: 5}, 6)
    with pytest.raises(SeedError, match="DISCORD_TOKEN"):
        asyncio.run(resolve_ids([PHILOSOPHY_ID], token="", guild_id=5, author_id=None))
