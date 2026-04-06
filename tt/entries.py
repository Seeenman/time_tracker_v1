from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Optional

from tt.db import get_connection
from tt.models import Entry


# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------

def normalize_tag(tag: str) -> str:
    """Lowercase, strip leading '#', replace spaces with underscores."""
    return tag.lstrip('#').lower().strip().replace(' ', '_')


# ---------------------------------------------------------------------------
# Low-level DB helpers
# ---------------------------------------------------------------------------

def _fmt_dt(dt: datetime) -> str:
    """Return a naive UTC string suitable for SQLite storage."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.strftime('%Y-%m-%d %H:%M:%S')


def _row_to_entry(row: sqlite3.Row, tags: list[str]) -> Entry:
    return Entry(
        id=row['id'],
        name=row['name'],
        start_time=datetime.fromisoformat(row['start_time']),
        end_time=datetime.fromisoformat(row['end_time']),
        duration_sec=row['duration_sec'],
        mode=row['mode'],
        created_at=datetime.fromisoformat(row['created_at']),
        project_id=row['project_id'],
        project_name=row['project_name'],
        tags=tags,
    )


def _get_or_create_tag(conn: sqlite3.Connection, name: str) -> int:
    name = normalize_tag(name)
    row = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
    if row:
        return row['id']
    cur = conn.execute("INSERT INTO tags (name) VALUES (?)", (name,))
    return cur.lastrowid  # type: ignore[return-value]


def get_or_create_project(conn: sqlite3.Connection, name: str) -> int:
    row = conn.execute(
        "SELECT id FROM projects WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone()
    if row:
        return row['id']
    cur = conn.execute(
        "INSERT INTO projects (name, status) VALUES (?, 'active')", (name,)
    )
    conn.commit()
    return cur.lastrowid  # type: ignore[return-value]


def _fetch_tags_for_entry(conn: sqlite3.Connection, entry_id: int) -> list[str]:
    rows = conn.execute(
        """SELECT t.name FROM tags t
           JOIN entry_tags et ON t.id = et.tag_id
           WHERE et.entry_id = ?
           ORDER BY t.name""",
        (entry_id,),
    ).fetchall()
    return [r['name'] for r in rows]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def add_entry(
    name: str,
    start_time: datetime,
    end_time: datetime,
    duration_sec: int,
    mode: str,
    tags: list[str] | None = None,
    project_name: str | None = None,
) -> int:
    conn = get_connection()
    try:
        project_id: Optional[int] = None
        if project_name:
            project_id = get_or_create_project(conn, project_name)

        cur = conn.execute(
            """INSERT INTO entries (name, start_time, end_time, duration_sec, mode, project_id)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (name, _fmt_dt(start_time), _fmt_dt(end_time), duration_sec, mode, project_id),
        )
        entry_id: int = cur.lastrowid  # type: ignore[assignment]

        for tag in (tags or []):
            tag_id = _get_or_create_tag(conn, tag)
            conn.execute(
                "INSERT OR IGNORE INTO entry_tags (entry_id, tag_id) VALUES (?, ?)",
                (entry_id, tag_id),
            )

        conn.commit()
        return entry_id
    finally:
        conn.close()


def get_entry_by_id(entry_id: int) -> Optional[Entry]:
    conn = get_connection()
    try:
        row = conn.execute(
            """SELECT e.*, p.name AS project_name
               FROM entries e
               LEFT JOIN projects p ON e.project_id = p.id
               WHERE e.id = ?""",
            (entry_id,),
        ).fetchone()
        if row is None:
            return None
        return _row_to_entry(row, _fetch_tags_for_entry(conn, entry_id))
    finally:
        conn.close()


def update_entry(
    entry_id: int,
    name: str,
    duration_sec: int,
    project_name: str,   # '' = remove project association
    tags: list[str],
) -> None:
    """Overwrite all mutable fields. project_name='' dissociates the project."""
    conn = get_connection()
    try:
        current = conn.execute(
            "SELECT start_time FROM entries WHERE id = ?", (entry_id,)
        ).fetchone()
        if current is None:
            raise ValueError(f"Entry #{entry_id} not found")

        start_utc = datetime.fromisoformat(current['start_time']).replace(tzinfo=timezone.utc)
        end_utc = start_utc + timedelta(seconds=duration_sec)

        if project_name == '':
            conn.execute(
                """UPDATE entries
                   SET name = ?, duration_sec = ?, end_time = ?, project_id = NULL
                   WHERE id = ?""",
                (name, duration_sec, _fmt_dt(end_utc), entry_id),
            )
        else:
            project_id = get_or_create_project(conn, project_name)
            conn.execute(
                """UPDATE entries
                   SET name = ?, duration_sec = ?, end_time = ?, project_id = ?
                   WHERE id = ?""",
                (name, duration_sec, _fmt_dt(end_utc), project_id, entry_id),
            )

        conn.execute("DELETE FROM entry_tags WHERE entry_id = ?", (entry_id,))
        for tag in tags:
            tag_id = _get_or_create_tag(conn, tag)
            conn.execute(
                "INSERT OR IGNORE INTO entry_tags (entry_id, tag_id) VALUES (?, ?)",
                (entry_id, tag_id),
            )

        conn.commit()
    finally:
        conn.close()


def delete_entry(entry_id: int) -> bool:
    conn = get_connection()
    try:
        cur = conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def get_recent_task_names(limit: int = 10) -> list[str]:
    conn = get_connection()
    try:
        rows = conn.execute(
            """SELECT name
               FROM entries
               GROUP BY name
               ORDER BY MAX(created_at) DESC
               LIMIT ?""",
            (limit,),
        ).fetchall()
        return [r['name'] for r in rows]
    finally:
        conn.close()
