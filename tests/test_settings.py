"""Reading the knowledge channel IDs and the API's port from .env."""

import pytest

from main import DEFAULT_API_PORT, parse_channel_ids, parse_port


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("123", {123}),
        ("123,456", {123, 456}),
        (" 123 , 456 ", {123, 456}),
        ("123,456,", {123, 456}),  # a trailing comma is fine
        ("123,123", {123}),
    ],
)
def test_parses_channel_ids(raw, expected):
    assert parse_channel_ids(raw) == frozenset(expected)


@pytest.mark.parametrize("raw", ["", "  ", ",", "abc", "123,abc", "123;456", "-5", "12.5", '"123"'])
def test_refuses_anything_but_channel_ids(raw):
    with pytest.raises(ValueError):
        parse_channel_ids(raw)


@pytest.mark.parametrize(("raw", "expected"), [("", DEFAULT_API_PORT), ("  ", DEFAULT_API_PORT), ("8080", 8080), (" 1 ", 1), ("65535", 65535)])
def test_parses_a_port(raw, expected):
    assert parse_port(raw) == expected


@pytest.mark.parametrize("raw", ["0", "65536", "-1", "http", "80.5", '"8000"'])
def test_refuses_anything_but_a_port(raw):
    with pytest.raises(ValueError):
        parse_port(raw)
