"""Tests for tt.filters — period parsing and entry querying."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from tt.filters import _week_start, parse_period, query_entries
from tt.entries import add_entry


# ---------------------------------------------------------------------------
# _week_start
# ---------------------------------------------------------------------------

def test_week_start_monday():
    # Wednesday 2024-01-10 → Monday 2024-01-08
    d = date(2024, 1, 10)
    assert _week_start(d, "monday") == date(2024, 1, 8)


def test_week_start_sunday():
    # Wednesday 2024-01-10 → Sunday 2024-01-07
    d = date(2024, 1, 10)
    assert _week_start(d, "sunday") == date(2024, 1, 7)


def test_week_start_on_monday():
    d = date(2024, 1, 8)  # a Monday
    assert _week_start(d, "monday") == date(2024, 1, 8)


# ---------------------------------------------------------------------------
# parse_period — basic smoke tests
# ---------------------------------------------------------------------------

def test_period_today():
    start, end = parse_period("today")
    assert start <= end
    today = date.today()
    # start should fall on today
    assert start.date() == today or start.date() == today - timedelta(days=1)  # allow UTC offset


def test_period_yesterday():
    start, end = parse_period("yesterday")
    assert start < end


def test_period_this_week():
    start, end = parse_period("this-week")
    assert start <= end


def test_period_last_week():
    start, end = parse_period("last-week")
    this_start, _ = parse_period("this-week")
    assert end < this_start or end == this_start  # last week ends before this week starts


def test_period_n_weeks_ago():
    start2, end2 = parse_period("2-weeks-ago")
    start3, end3 = parse_period("3-weeks-ago")
    assert start3 < start2


def test_period_this_month():
    start, end = parse_period("this-month")
    assert start <= end


def test_period_last_month():
    start, end = parse_period("last-month")
    this_start, _ = parse_period("this-month")
    assert end < this_start


def test_period_n_months_ago():
    s2, _ = parse_period("2-months-ago")
    s3, _ = parse_period("3-months-ago")
    assert s3 < s2


def test_period_this_year():
    start, end = parse_period("this-year")
    assert start <= end


def test_period_last_year():
    start, end = parse_period("last-year")
    this_start, _ = parse_period("this-year")
    assert end < this_start


def test_period_n_years_ago():
    s2, _ = parse_period("2-years-ago")
    s3, _ = parse_period("3-years-ago")
    assert s3 < s2


def test_period_custom_range():
    start, end = parse_period("2024-01-01:2024-01-31")
    assert start < end


def test_period_invalid():
    with pytest.raises(ValueError):
        parse_period("not-a-period")


# ---------------------------------------------------------------------------
# query_entries
# ---------------------------------------------------------------------------

def _make_entry(name, hours_ago, duration_sec=3600, tags=None, project=None):
    now = datetime.now(timezone.utc)
    return add_entry(
        name=name,
        start_time=now - timedelta(hours=hours_ago),
        end_time=now - timedelta(hours=hours_ago) + timedelta(seconds=duration_sec),
        duration_sec=duration_sec,
        mode="entry",
        tags=tags,
        project_name=project,
    )


def test_query_today_returns_today_entries(tmp_db):
    _make_entry("recent task", hours_ago=1)
    entries = query_entries(period="today")
    assert any(e.name == "recent task" for e in entries)


def test_query_filters_by_tag(tmp_db):
    _make_entry("tagged", hours_ago=1, tags=["work"])
    _make_entry("untagged", hours_ago=2)
    entries = query_entries(period="today", tags=["work"])
    names = [e.name for e in entries]
    assert "tagged" in names
    assert "untagged" not in names


def test_query_tag_and_filter(tmp_db):
    _make_entry("both", hours_ago=1, tags=["work", "coding"])
    _make_entry("only_work", hours_ago=2, tags=["work"])
    entries = query_entries(period="today", tags=["work", "coding"])
    names = [e.name for e in entries]
    assert "both" in names
    assert "only_work" not in names


def test_query_filters_by_project(tmp_db):
    _make_entry("proj task", hours_ago=1, project="MyProj")
    _make_entry("no proj", hours_ago=2)
    entries = query_entries(period="today", project="MyProj")
    names = [e.name for e in entries]
    assert "proj task" in names
    assert "no proj" not in names
