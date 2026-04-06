from __future__ import annotations

import sqlite3

from tt import config as _config


def get_connection() -> sqlite3.Connection:
    cfg = _config.load_config()
    db_path = cfg.db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _migrate(conn)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS projects (
            id          INTEGER  PRIMARY KEY AUTOINCREMENT,
            name        TEXT     NOT NULL UNIQUE COLLATE NOCASE,
            description TEXT,
            status      TEXT     NOT NULL DEFAULT 'active',
            created_at  DATETIME NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS entries (
            id           INTEGER  PRIMARY KEY AUTOINCREMENT,
            name         TEXT     NOT NULL,
            start_time   DATETIME NOT NULL,
            end_time     DATETIME NOT NULL,
            duration_sec INTEGER  NOT NULL,
            mode         TEXT     NOT NULL CHECK(mode IN ('timer', 'entry')),
            project_id   INTEGER  REFERENCES projects(id),
            created_at   DATETIME NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS tags (
            id   INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT    NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS entry_tags (
            entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
            tag_id   INTEGER NOT NULL REFERENCES tags(id)   ON DELETE CASCADE,
            PRIMARY KEY (entry_id, tag_id)
        );
    """)
    conn.commit()
