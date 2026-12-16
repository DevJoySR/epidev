"""Vérifie la conversion des dates d'ouverture (`backend/opening_dates.py`)."""

import pytest

from backend.opening_dates import (
    INVALID_OPENING_DATE,
    format_opening_date,
    format_paris_date,
    is_in_future,
    parse_opening_date,
    to_datetime_local,
)


@pytest.mark.parametrize(
    ("typed_value", "stored_value"),
    [
        # heure d'hiver : Paris = UTC+1
        ("2026-11-30T10:00", "2026-11-30 09:00:00"),
        # heure d'été : Paris = UTC+2
        ("2026-06-15T14:30", "2026-06-15 12:30:00"),
        # minuit à Paris : la veille en UTC
        ("2027-01-01T00:15", "2026-12-31 23:15:00"),
    ],
)
def test_paris_time_is_stored_in_utc(typed_value, stored_value):
    assert parse_opening_date(typed_value) == stored_value


@pytest.mark.parametrize("typed_value", [None, "", "   "])
def test_empty_value_means_immediate_opening(typed_value):
    assert parse_opening_date(typed_value) is None


@pytest.mark.parametrize(
    "typed_value",
    [
        "demain",
        "2026-11-30 10:00",
        "2026-11-30T10:00:00",
        "30/11/2026 10:00",
        "2026-13-01T10:00",
        "2026-02-30T10:00",
        "2026-11-30T25:00",
        "1999-12-31T23:59",
        "2101-01-01T00:00",
        "0001-01-01T00:00",
    ],
)
def test_malformed_or_out_of_range_value_is_refused(typed_value):
    assert parse_opening_date(typed_value) is INVALID_OPENING_DATE


@pytest.mark.parametrize(
    ("stored_value", "displayed_value", "input_value"),
    [
        ("2026-11-30 09:00:00", "30/11/2026 à 10:00", "2026-11-30T10:00"),
        ("2026-06-15 12:30:00", "15/06/2026 à 14:30", "2026-06-15T14:30"),
    ],
)
def test_utc_date_is_shown_and_prefilled_in_paris_time(
    stored_value, displayed_value, input_value
):
    assert format_opening_date(stored_value) == displayed_value
    assert to_datetime_local(stored_value) == input_value


def test_missing_date_is_shown_as_nothing():
    assert format_opening_date(None) is None
    assert to_datetime_local(None) == ""


def test_round_trip_keeps_the_typed_value():
    assert to_datetime_local(parse_opening_date("2026-03-29T03:30")) == (
        "2026-03-29T03:30"
    )


@pytest.mark.parametrize(
    ("stored_value", "expected"),
    [
        (None, False),
        ("2000-01-01 00:00:00", False),
        ("2099-01-01 00:00:00", True),
    ],
)
def test_future_dates_are_recognised(stored_value, expected):
    assert is_in_future(stored_value) is expected


@pytest.mark.parametrize(
    ("stored_value", "expected"),
    [
        ("2026-12-14 19:59:01", "14/12/2026"),
        # minuit passé à Paris : le jour change par rapport à l'UTC
        ("2026-12-31 23:30:00", "01/01/2027"),
        (None, None),
    ],
)
def test_the_day_of_a_utc_date_is_shown_in_paris_time(stored_value, expected):
    assert format_paris_date(stored_value) == expected


def test_templates_show_database_dates_as_in_the_other_pages(app):
    template = app.jinja_env.from_string(
        "{{ day | paris_date }} / {{ moment | paris_datetime }}"
    )

    shown = template.render(
        day="2026-12-14 19:59:01", moment="2026-12-14 09:05:00"
    )

    assert shown == "14/12/2026 / 14/12/2026 à 10:05"
