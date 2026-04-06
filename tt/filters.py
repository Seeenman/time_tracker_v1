from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from dateutil.relativedelta import relativedelta

from tt import config as _config
from tt.db import get_connection
from tt.entries import normalize_tag, _row_to_entry, _fetch_tags_for_entry
from tt.models import Entry


# ---------------------------------------------------------------------------
# Period helpers
# ---------------------------------------------------------------------------

def _local_start_of_day(d: date) -> datetime:
    """Start of a local calendar day, returned as a naive UTC datetime for DB queries."""
    local_dt = datetime(d.year, d.month, d.day, 0, 0, 0).astimezone()
    return local_dt.astimezone(timezone.utc).replace(tzinfo=None)


def _local_end_of_day(d: date) -> datetime:
    """End of a local calendar day (23:59:59), as a naive UTC datetime."""
    local_dt = datetime(d.year, d.month, d.day, 23, 59, 59).astimezone()
    return local_dt.astimezone(timezone.utc).replace(tzinfo=None)


def _week_start(d: date, week_start: str = "monday") -> date:
    """Return the Monday (or Sunday) of the week containing *d*."""
    dow = d.weekday()  # 0 = Monday … 6 = Sunday
    if week_start == "monday":
        return d - timedelta(days=dow)
    else:  # sunday
        return d - timedelta(days=(dow + 1) % 7)


def parse_period(period: str, week_start: str = "monday") -> tuple[datetime, datetime]:
    """Translate a period keyword into (start, end) naive UTC datetimes."""
    today = date.today()

    if period == "today":
        return _local_start_of_day(today), _local_end_of_day(today)

    if period == "yesterday":
        yest = today - timedelta(days=1)
        return _local_start_of_day(yest), _local_end_of_day(yest)

    if period == "this-week":
        ws = _week_start(today, week_start)
        return _local_start_of_day(ws), _local_end_of_day(today)

    if period == "last-week":
        ws = _week_start(today, week_start)
        last_ws = ws - timedelta(weeks=1)
        last_we = last_ws + timedelta(days=6)
        return _local_start_of_day(last_ws), _local_end_of_day(last_we)

    m = re.match(r"^(\d+)-weeks?-ago$", period)
    if m:
        n = int(m.group(1))
        ws = _week_start(today, week_start)
        target_ws = ws - timedelta(weeks=n)
        target_we = target_ws + timedelta(days=6)
        return _local_start_of_day(target_ws), _local_end_of_day(target_we)

    if period == "this-month":
        start = date(today.year, today.month, 1)
        return _local_start_of_day(start), _local_end_of_day(today)

    if period == "last-month":
        first_this = date(today.year, today.month, 1)
        first_last = first_this - relativedelta(months=1)
        last_last = first_this - timedelta(days=1)
        return _local_start_of_day(first_last), _local_end_of_day(last_last)

    m = re.match(r"^(\d+)-months?-ago$", period)
    if m:
        n = int(m.group(1))
        first_this = date(today.year, today.month, 1)
        target_first = first_this - relativedelta(months=n)
        target_last = (target_first + relativedelta(months=1)) - timedelta(days=1)
        return _local_start_of_day(target_first), _local_end_of_day(target_last)

    if period == "this-year":
        start = date(today.year, 1, 1)
        return _local_start_of_day(start), _local_end_of_day(today)

    if period == "last-year":
        start = date(today.year - 1, 1, 1)
        end = date(today.year - 1, 12, 31)
        return _local_start_of_day(start), _local_end_of_day(end)

    m = re.match(r"^(\d+)-years?-ago$", period)
    if m:
        n = int(m.group(1))
        year = today.year - n
        return _local_start_of_day(date(year, 1, 1)), _local_end_of_day(date(year, 12, 31))

    # Custom range: YYYY-MM-DD:YYYY-MM-DD
    m = re.match(r"^(\d{4}-\d{2}-\d{2}):(\d{4}-\d{2}-\d{2})$", period)
    if m:
        start = date.fromisoformat(m.group(1))
        end = date.fromisoformat(m.group(2))
        return _local_start_of_day(start), _local_end_of_day(end)

    raise ValueError(
        f"Unknown period {period!r}. "
        "Use: today, yesterday, this-week, last-week, N-weeks-ago, "
        "this-month, last-month, N-months-ago, this-year, last-year, "
        "N-years-ago, or YYYY-MM-DD:YYYY-MM-DD"
    )


# ---------------------------------------------------------------------------
# Query
# ---------------------------------------------------------------------------

def query_entries(
    period: Optional[str] = None,
    tags: Optional[list[str]] = None,
    project: Optional[str] = None,
) -> list[Entry]:
    cfg = _config.load_config()
    effective_period = period or "this-week"
    start, end = parse_period(effective_period, cfg.week_start)

    conn = get_connection()
    try:
        params: list = [
            start.strftime("%Y-%m-%d %H:%M:%S"),
            end.strftime("%Y-%m-%d %H:%M:%S"),
        ]

        sql = """
            SELECT e.*, p.name AS project_name
            FROM entries e
            LEFT JOIN projects p ON e.project_id = p.id
            WHERE e.start_time >= ? AND e.start_time <= ?
        """

        if project:
            sql += " AND p.name = ? COLLATE NOCASE"
            params.append(project)

        for tag in (tags or []):
            sql += """
                AND e.id IN (
                    SELECT et.entry_id FROM entry_tags et
                    JOIN tags t ON et.tag_id = t.id
                    WHERE t.name = ?
                )
            """
            params.append(normalize_tag(tag))

        sql += " ORDER BY e.start_time ASC"

        rows = conn.execute(sql, params).fetchall()
        return [
            _row_to_entry(row, _fetch_tags_for_entry(conn, row["id"]))
            for row in rows
        ]
    finally:
        conn.close()
