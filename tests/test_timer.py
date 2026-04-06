"""Tests for tt.timer utilities (non-interactive parts only)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from tt.timer import _acquire_lock, _release_lock, _fmt_elapsed


# ---------------------------------------------------------------------------
# _fmt_elapsed
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("seconds,expected", [
    (0, "00:00:00"),
    (61, "00:01:01"),
    (3600, "01:00:00"),
    (3661, "01:01:01"),
    (36000, "10:00:00"),
])
def test_fmt_elapsed(seconds, expected):
    assert _fmt_elapsed(float(seconds)) == expected


# ---------------------------------------------------------------------------
# lock file helpers
# ---------------------------------------------------------------------------

def test_acquire_and_release(tmp_path, monkeypatch):
    lock = tmp_path / "timer.lock"
    monkeypatch.setattr("tt.timer.LOCK_FILE", lock)

    assert _acquire_lock() is True
    assert lock.exists()
    assert int(lock.read_text()) == os.getpid()

    _release_lock()
    assert not lock.exists()


def test_acquire_twice_fails(tmp_path, monkeypatch):
    lock = tmp_path / "timer.lock"
    monkeypatch.setattr("tt.timer.LOCK_FILE", lock)

    assert _acquire_lock() is True
    assert _acquire_lock() is False  # same PID still "running"

    _release_lock()


def test_stale_lock_is_reclaimed(tmp_path, monkeypatch):
    lock = tmp_path / "timer.lock"
    monkeypatch.setattr("tt.timer.LOCK_FILE", lock)

    # Write a PID that cannot exist (PID 0 is never a user process)
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("999999999")  # very unlikely to exist

    # Should reclaim the stale lock
    assert _acquire_lock() is True
    _release_lock()
