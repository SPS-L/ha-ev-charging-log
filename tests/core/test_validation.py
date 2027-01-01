from datetime import UTC, datetime

import pytest

from custom_components.ev_charging_log.core.models import Record
from custom_components.ev_charging_log.core.validation import (
    ReplyError,
    check,
    parse_end_reply,
    parse_start_reply,
)


def rec(**values):
    return Record(id="x", kind="home", start=datetime(2027, 1, 1, tzinfo=UTC), **values)


@pytest.mark.parametrize(
    "text",
    ["45210 34", "45.210 34%", "45,210  34 %", "45210,34", "45210/34", " 45210;34 ", "45210, 34", "45210 km 34 %"],
)
def test_start_reply_forms(text):
    assert parse_start_reply(text) == (45210, 34)


@pytest.mark.parametrize("text", ["", "45210", "abc 34", "45210 134", "1 2 3", "45.210"])
def test_bad_start_replies(text):
    with pytest.raises(ReplyError):
        parse_start_reply(text)


def test_end_reply():
    assert parse_end_reply("80 %") == 80


@pytest.mark.parametrize("text", ["", "abc", "101", "45210 80"])
def test_bad_end_replies(text):
    with pytest.raises(ReplyError):
        parse_end_reply(text)


def test_mistyped_km_is_caught_on_either_side():
    assert [p.field for p in check(rec(km=54210), rec(km=45000), rec(km=45400))] == ["km"]
    assert [p.field for p in check(rec(km=44000), rec(km=45000), None)] == ["km"]
    assert check(rec(km=45210), rec(km=45000), rec(km=45400)) == []


def test_km_message_names_value_and_limit():
    [problem] = check(rec(km=44000), rec(km=45000), None)
    assert problem.message == "km 44000 is below the previous 45000"


def test_end_below_start_and_out_of_range():
    assert [p.field for p in check(rec(start_pct=60, end_pct=40), None, None)] == ["end_pct"]
    assert [p.field for p in check(rec(start_pct=-1), None, None)] == ["start_pct"]


@pytest.mark.parametrize("text", ["45210.5 34", "45.210,5 34", "4.52 34", "45.2100 34"])
def test_km_with_decimals_is_refused(text):
    with pytest.raises(ReplyError, match="km reading"):
        parse_start_reply(text)
