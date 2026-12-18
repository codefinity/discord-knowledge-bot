"""The nugget's rules: its title and text, and its review."""

import pytest

from bot.core.domain.errors import InvalidBody, InvalidTitle, NuggetNotPending
from bot.core.domain.nugget import (
    BODY_MAX_LENGTH,
    TITLE_MAX_LENGTH,
    Nugget,
    NuggetStatus,
    Verdict,
    clean_body,
    clean_title,
)

PENDING = Nugget(
    nugget_id=1,
    guild_id=1,
    channel_id=10,
    title="Tuples are immutable",
    body="You can't change a tuple once it's made.",
    submitted_by=100,
    status=NuggetStatus.PENDING,
    reviewed_by=None,
)


def test_a_title_is_put_on_one_line_without_extra_spaces():
    assert clean_title("  Tuples\n are   immutable ") == "Tuples are immutable"


@pytest.mark.parametrize("raw", ["", "   ", "\n\t", "x" * (TITLE_MAX_LENGTH + 1)])
def test_a_title_must_be_1_to_256_characters(raw):
    with pytest.raises(InvalidTitle):
        clean_title(raw)


def test_a_title_may_be_exactly_256_characters():
    assert clean_title("x" * TITLE_MAX_LENGTH) == "x" * TITLE_MAX_LENGTH


def test_a_body_keeps_its_line_breaks_but_not_surrounding_blank_space():
    assert clean_body("\n  First line.\n\n- a point\n  ") == "First line.\n\n- a point"


@pytest.mark.parametrize("raw", ["", "  \n ", "x" * (BODY_MAX_LENGTH + 1)])
def test_a_body_must_be_1_to_4000_characters(raw):
    with pytest.raises(InvalidBody):
        clean_body(raw)


def test_approving_records_the_approver():
    approved = PENDING.review(Verdict.APPROVE, reviewer_id=900)
    assert (approved.status, approved.reviewed_by) == (NuggetStatus.APPROVED, 900)


def test_rejecting_records_the_approver():
    rejected = PENDING.review(Verdict.REJECT, reviewer_id=900)
    assert (rejected.status, rejected.reviewed_by) == (NuggetStatus.REJECTED, 900)


@pytest.mark.parametrize("status", [NuggetStatus.APPROVED, NuggetStatus.REJECTED])
@pytest.mark.parametrize("verdict", list(Verdict))
def test_a_review_is_final(status, verdict):
    reviewed = PENDING.review(Verdict.APPROVE if status is NuggetStatus.APPROVED else Verdict.REJECT, 900)
    with pytest.raises(NuggetNotPending) as refusal:
        reviewed.review(verdict, reviewer_id=901)
    assert refusal.value.status is status
