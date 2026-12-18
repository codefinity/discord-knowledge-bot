"""The seed script: the shipped nuggets, adding them approved, and looking up IDs in Discord."""

import argparse
import asyncio
import json

import httpx
import pytest

from bot.adapters.driven.sqlite.nugget_reader import SqliteNuggetReader
from bot.core.domain.nugget import NuggetStatus
from scripts.seed_nuggets import (
    DEFAULT_FILE,
    SeedError,
    load_seed_file,
    move_channels,
    parse_channel_option,
    resolve_ids,
    seed,
)

PHILOSOPHY_ID = 1583410980711305226
PSYCHOLOGY_ID = 1583411250690523136
GUILD_ID = 1234567890123456789
BOT_ID = 1111111111111111111
TEST_CHANNEL_ID = 2222222222222222222
TEST_GUILD_ID = 3333333333333333333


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

    assert first == [10, 10]
    assert again == [0, 0]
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

    assert added == [7]
    assert len(read_channel(path, PHILOSOPHY_ID)) == 10


def test_channels_can_be_moved_to_a_test_server_and_only_those_named_are_kept():
    channels = load_seed_file(DEFAULT_FILE)

    [moved] = move_channels(channels, [("psychology", TEST_CHANNEL_ID)])  # labels ignore case

    assert (moved.label, moved.channel_id, moved.nuggets) == ("Psychology", TEST_CHANNEL_ID, channels[1].nuggets)


def test_two_labels_can_share_one_test_channel(tmp_path):
    path = tmp_path / "bot-dev.db"
    channels = move_channels(
        load_seed_file(DEFAULT_FILE), [("Philosophy", TEST_CHANNEL_ID), ("Psychology", TEST_CHANNEL_ID)]
    )

    added = asyncio.run(seed(path, channels, guild_of={TEST_CHANNEL_ID: TEST_GUILD_ID}, author_id=BOT_ID))

    assert added == [10, 10]
    assert len(read_channel(path, TEST_CHANNEL_ID)) == 20


def test_moving_an_unknown_label_is_refused():
    with pytest.raises(SeedError, match="Philosophy, Psychology"):
        move_channels(load_seed_file(DEFAULT_FILE), [("History", TEST_CHANNEL_ID)])


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("Philosophy=123", ("Philosophy", 123)), (" Psychology = 456 ", ("Psychology", 456))],
)
def test_parses_a_channel_option(raw, expected):
    assert parse_channel_option(raw) == expected


@pytest.mark.parametrize("raw", ["Philosophy", "=123", "Philosophy=", "Philosophy=abc", "Philosophy=-5"])
def test_refuses_a_malformed_channel_option(raw):
    with pytest.raises(argparse.ArgumentTypeError):
        parse_channel_option(raw)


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


def test_a_channel_named_twice_is_looked_up_once():
    seen = []

    def handler(request):
        seen.append(request.url.path)
        return httpx.Response(200, json={"id": str(BOT_ID), "guild_id": str(TEST_GUILD_ID)})

    guild_of, _ = asyncio.run(
        resolve_ids([TEST_CHANNEL_ID, TEST_CHANNEL_ID], token="t", guild_id=None, author_id=None, http=discord(handler))
    )

    assert guild_of == {TEST_CHANNEL_ID: TEST_GUILD_ID}
    assert seen == ["/api/v10/users/@me", f"/api/v10/channels/{TEST_CHANNEL_ID}"]


def test_both_options_skip_discord_and_neither_without_a_token_is_refused():
    assert asyncio.run(resolve_ids([PHILOSOPHY_ID], token="", guild_id=5, author_id=6)) == ({PHILOSOPHY_ID: 5}, 6)
    with pytest.raises(SeedError, match="DISCORD_TOKEN"):
        asyncio.run(resolve_ids([PHILOSOPHY_ID], token="", guild_id=5, author_id=None))
    with pytest.raises(SeedError, match=r"to \.env\.dev,"):
        asyncio.run(resolve_ids([PHILOSOPHY_ID], token="", guild_id=None, author_id=None, settings_file=".env.dev"))
