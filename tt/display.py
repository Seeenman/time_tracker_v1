from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone

from rich.console import Console
from rich.table import Table

from tt.models import Entry

console = Console()


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def fmt_duration(seconds: int) -> str:
    """Format seconds as H:MM (e.g. 1:05, 10:30)."""
    h = seconds // 3600
    m = (seconds % 3600) // 60
    return f"{h}:{m:02d}"


def fmt_datetime(dt: datetime) -> str:
    """UTC naive → local time string 'YYYY-MM-DD HH:MM'."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().strftime("%Y-%m-%d %H:%M")


def fmt_date(dt: datetime) -> str:
    """UTC naive → local date string 'YYYY-MM-DD'."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# Entry table
# ---------------------------------------------------------------------------

def render_entries_table(entries: list[Entry], output_format: str = "table") -> str | None:
    """
    Render entries. For 'table' format: prints directly, returns None.
    For 'csv'/'json': returns the string.
    """
    if output_format == "csv":
        return _entries_to_csv(entries)
    if output_format == "json":
        return _entries_to_json(entries)
    _render_entries_rich(entries)
    return None


def _render_entries_rich(entries: list[Entry]) -> None:
    if not entries:
        console.print("[dim]No entries found.[/dim]")
        return

    table = Table(show_header=True, header_style="bold cyan", box=None, pad_edge=False)
    table.add_column("ID", style="dim", width=5, justify="right")
    table.add_column("Date", min_width=10)
    table.add_column("Task", min_width=20)
    table.add_column("Duration", min_width=8, justify="right")
    table.add_column("Project", min_width=12)
    table.add_column("Tags")

    for e in entries:
        table.add_row(
            str(e.id),
            fmt_date(e.start_time),
            e.name,
            fmt_duration(e.duration_sec),
            e.project_name or "",
            " ".join(f"#{t}" for t in e.tags),
        )

    console.print(table)


def _entries_to_csv(entries: list[Entry]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "date", "task", "duration", "duration_sec", "project", "tags", "mode"])
    for e in entries:
        writer.writerow([
            e.id,
            fmt_date(e.start_time),
            e.name,
            fmt_duration(e.duration_sec),
            e.duration_sec,
            e.project_name or "",
            ",".join(e.tags),
            e.mode,
        ])
    return buf.getvalue()


def _entries_to_json(entries: list[Entry]) -> str:
    data = [
        {
            "id": e.id,
            "name": e.name,
            "date": fmt_date(e.start_time),
            "start_time": fmt_datetime(e.start_time),
            "duration_sec": e.duration_sec,
            "duration": fmt_duration(e.duration_sec),
            "project": e.project_name,
            "tags": e.tags,
            "mode": e.mode,
        }
        for e in entries
    ]
    return json.dumps(data, indent=2)


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

def render_summary(entries: list[Entry]) -> None:
    if not entries:
        console.print("[dim]No entries found.[/dim]")
        return

    total_sec = sum(e.duration_sec for e in entries)

    project_totals: dict[str, int] = {}
    tag_totals: dict[str, int] = {}
    task_totals: dict[str, int] = {}

    for e in entries:
        proj = e.project_name or "(no project)"
        project_totals[proj] = project_totals.get(proj, 0) + e.duration_sec
        for tag in e.tags:
            tag_totals[tag] = tag_totals.get(tag, 0) + e.duration_sec
        task_totals[e.name] = task_totals.get(e.name, 0) + e.duration_sec

    console.print(f"\n[bold]Total tracked:[/bold] {fmt_duration(total_sec)}\n")

    _summary_table("By Project", project_totals, key_label="Project")
    if tag_totals:
        _summary_table("By Tag", tag_totals, key_label="Tag", prefix="#")
    _summary_table("Top Tasks", task_totals, key_label="Task", limit=10)


def _summary_table(
    title: str,
    totals: dict[str, int],
    key_label: str,
    prefix: str = "",
    limit: int | None = None,
) -> None:
    table = Table(title=title, show_header=True, header_style="bold cyan", box=None)
    table.add_column(key_label)
    table.add_column("Duration", justify="right")

    rows = sorted(totals.items(), key=lambda x: -x[1])
    if limit:
        rows = rows[:limit]

    for key, sec in rows:
        table.add_row(f"{prefix}{key}", fmt_duration(sec))

    console.print(table)
    console.print()
