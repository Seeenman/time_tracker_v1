"""Tests for tt.display formatting helpers."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from tt.display import fmt_duration, fmt_date, _entries_to_csv, _entries_to_json
from tt.models import Entry


def _make_entry(**kwargs) -> Entry:
    defaults = dict(
        id=1,
        name="Test task",
        start_time=datetime(2024, 1, 15, 9, 0, 0),
        end_time=datetime(2024, 1, 15, 10, 30, 0),
        duration_sec=5400,
        mode="timer",
        created_at=datetime(2024, 1, 15, 9, 0, 0),
        project_name="Proj",
        tags=["work"],
    )
    defaults.update(kwargs)
    return Entry(**defaults)


# ---------------------------------------------------------------------------
# fmt_duration
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("seconds,expected", [
    (0, "0:00"),
    (60, "0:01"),
    (3600, "1:00"),
    (3661, "1:01"),
    (5400, "1:30"),
    (36000, "10:00"),
    (90, "0:01"),  # 90s = 1m30s → 0:01 (minutes truncated, not rounded)
])
def test_fmt_duration(seconds, expected):
    assert fmt_duration(seconds) == expected


def test_fmt_duration_large():
    # 100 hours
    assert fmt_duration(360000) == "100:00"


# ---------------------------------------------------------------------------
# fmt_date
# ---------------------------------------------------------------------------

def test_fmt_date_utc():
    # UTC noon on Jan 15 → depends on local tz, but must be a valid date string
    dt = datetime(2024, 1, 15, 12, 0, 0)
    result = fmt_date(dt)
    assert result.startswith("2024-01-1")  # either 14 or 15 depending on tz offset


def test_fmt_date_timezone_aware():
    dt = datetime(2024, 1, 15, 12, 0, 0, tzinfo=timezone.utc)
    result = fmt_date(dt)
    assert result.startswith("2024-01-1")


# ---------------------------------------------------------------------------
# CSV export
# ---------------------------------------------------------------------------

def test_entries_to_csv_header():
    entries = [_make_entry()]
    csv_out = _entries_to_csv(entries)
    first_line = csv_out.splitlines()[0]
    assert "id" in first_line
    assert "task" in first_line
    assert "duration" in first_line


def test_entries_to_csv_row():
    entry = _make_entry(id=42, name="My task", duration_sec=3600, project_name="P", tags=["a", "b"])
    csv_out = _entries_to_csv([entry])
    lines = csv_out.strip().splitlines()
    assert len(lines) == 2  # header + 1 row
    row = lines[1]
    assert "42" in row
    assert "My task" in row
    assert "1:00" in row


# ---------------------------------------------------------------------------
# JSON export
# ---------------------------------------------------------------------------

def test_entries_to_json():
    import json
    entry = _make_entry(id=7, name="JSON task", duration_sec=7200, project_name="Q", tags=["x"])
    result = _entries_to_json([entry])
    data = json.loads(result)
    assert len(data) == 1
    assert data[0]["id"] == 7
    assert data[0]["name"] == "JSON task"
    assert data[0]["duration"] == "2:00"
    assert data[0]["tags"] == ["x"]
    assert data[0]["project"] == "Q"
