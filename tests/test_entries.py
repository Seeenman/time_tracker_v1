"""Tests for tt.entries."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from tt.entries import (
    add_entry,
    delete_entry,
    get_entry_by_id,
    get_recent_task_names,
    normalize_tag,
    update_entry,
)


# ---------------------------------------------------------------------------
# normalize_tag
# ---------------------------------------------------------------------------

def test_normalize_tag_strips_hash():
    assert normalize_tag("#work") == "work"


def test_normalize_tag_lowercases():
    assert normalize_tag("WORK") == "work"


def test_normalize_tag_strips_spaces():
    assert normalize_tag("  work  ") == "work"


def test_normalize_tag_replaces_inner_spaces():
    assert normalize_tag("my tag") == "my_tag"


# ---------------------------------------------------------------------------
# add_entry / get_entry_by_id
# ---------------------------------------------------------------------------

@pytest.fixture()
def sample_entry(tmp_db):
    now = datetime.now(timezone.utc)
    return add_entry(
        name="Write tests",
        start_time=now - timedelta(hours=1),
        end_time=now,
        duration_sec=3600,
        mode="timer",
        tags=["work", "#coding"],
        project_name="MyProject",
    )


def test_add_entry_returns_id(tmp_db):
    now = datetime.now(timezone.utc)
    entry_id = add_entry(
        name="Task A",
        start_time=now - timedelta(minutes=30),
        end_time=now,
        duration_sec=1800,
        mode="entry",
    )
    assert isinstance(entry_id, int)
    assert entry_id > 0


def test_get_entry_by_id_roundtrip(tmp_db, sample_entry):
    entry = get_entry_by_id(sample_entry)
    assert entry is not None
    assert entry.name == "Write tests"
    assert entry.duration_sec == 3600
    assert entry.mode == "timer"
    assert entry.project_name == "MyProject"
    assert set(entry.tags) == {"work", "coding"}  # # stripped by normalization


def test_get_entry_by_id_not_found(tmp_db):
    assert get_entry_by_id(999) is None


def test_add_entry_normalizes_tags(tmp_db):
    now = datetime.now(timezone.utc)
    eid = add_entry("T", now - timedelta(minutes=5), now, 300, "entry", tags=["#UPPER"])
    entry = get_entry_by_id(eid)
    assert entry is not None
    assert entry.tags == ["upper"]


def test_add_entry_auto_creates_project(tmp_db):
    now = datetime.now(timezone.utc)
    eid = add_entry("T", now - timedelta(minutes=5), now, 300, "entry", project_name="AutoProj")
    entry = get_entry_by_id(eid)
    assert entry is not None
    assert entry.project_name == "AutoProj"


# ---------------------------------------------------------------------------
# update_entry
# ---------------------------------------------------------------------------

def test_update_entry_name(tmp_db, sample_entry):
    entry = get_entry_by_id(sample_entry)
    assert entry is not None
    update_entry(
        entry_id=sample_entry,
        name="Updated name",
        duration_sec=entry.duration_sec,
        project_name=entry.project_name or "",
        tags=entry.tags,
    )
    updated = get_entry_by_id(sample_entry)
    assert updated is not None
    assert updated.name == "Updated name"


def test_update_entry_remove_project(tmp_db, sample_entry):
    update_entry(
        entry_id=sample_entry,
        name="Write tests",
        duration_sec=3600,
        project_name="",
        tags=["work"],
    )
    entry = get_entry_by_id(sample_entry)
    assert entry is not None
    assert entry.project_name is None


def test_update_entry_clears_tags(tmp_db, sample_entry):
    update_entry(
        entry_id=sample_entry,
        name="Write tests",
        duration_sec=3600,
        project_name="MyProject",
        tags=[],
    )
    entry = get_entry_by_id(sample_entry)
    assert entry is not None
    assert entry.tags == []


def test_update_entry_duration_recalculates_end(tmp_db, sample_entry):
    original = get_entry_by_id(sample_entry)
    assert original is not None
    new_dur = 1800
    update_entry(
        entry_id=sample_entry,
        name=original.name,
        duration_sec=new_dur,
        project_name=original.project_name or "",
        tags=original.tags,
    )
    updated = get_entry_by_id(sample_entry)
    assert updated is not None
    assert updated.duration_sec == new_dur
    diff = (updated.end_time - updated.start_time).total_seconds()
    assert int(diff) == new_dur


# ---------------------------------------------------------------------------
# delete_entry
# ---------------------------------------------------------------------------

def test_delete_entry(tmp_db, sample_entry):
    assert delete_entry(sample_entry) is True
    assert get_entry_by_id(sample_entry) is None


def test_delete_entry_missing(tmp_db):
    assert delete_entry(9999) is False


# ---------------------------------------------------------------------------
# get_recent_task_names
# ---------------------------------------------------------------------------

def test_get_recent_task_names(tmp_db):
    now = datetime.now(timezone.utc)
    for i in range(12):
        add_entry(f"Task {i}", now - timedelta(hours=i + 1), now - timedelta(hours=i), 3600, "entry")
    names = get_recent_task_names(10)
    assert len(names) == 10
    # Tasks are inserted 0..11; Task 11 has the highest created_at so appears first.
    # The top-10 by recency are Tasks 11 down to Task 2; Task 0 and Task 1 are excluded.
    assert "Task 11" in names
    assert "Task 0" not in names
