from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(
    name="tt",
    help="Time Tracker — track how you spend your time.",
    no_args_is_help=True,
    invoke_without_command=True,
)
tags_app = typer.Typer(help="Manage tags.", no_args_is_help=True)
projects_app = typer.Typer(help="Manage projects.", no_args_is_help=True)
app.add_typer(tags_app, name="tags")
app.add_typer(projects_app, name="projects")

console = Console()


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

def _parse_tags(tags_str: Optional[str]) -> list[str]:
    if not tags_str:
        return []
    return [t.strip() for t in tags_str.split(",") if t.strip()]


def _parse_duration(duration_str: str) -> int:
    """
    Parse duration string to seconds.
    Accepts HH:MM (e.g. "1:30") or human strings via pytimeparse (e.g. "1h30m").
    """
    if ":" in duration_str:
        parts = duration_str.split(":")
        if len(parts) != 2:
            raise typer.BadParameter("Duration must be HH:MM (e.g. 1:30)")
        try:
            hours, minutes = int(parts[0]), int(parts[1])
        except ValueError:
            raise typer.BadParameter("Duration must be HH:MM (e.g. 1:30)")
        if not (0 <= minutes < 60):
            raise typer.BadParameter("Minutes must be 0–59")
        if hours < 0:
            raise typer.BadParameter("Hours must be non-negative")
        return hours * 3600 + minutes * 60

    # Fallback: pytimeparse
    try:
        import pytimeparse
        seconds = pytimeparse.parse(duration_str)
        if seconds is None:
            raise ValueError
        return int(seconds)
    except Exception:
        raise typer.BadParameter(
            f"Cannot parse duration {duration_str!r}. Use HH:MM (e.g. 1:30) or '1h30m'."
        )


def _complete_projects(incomplete: str) -> list[str]:
    try:
        from tt.db import get_connection
        conn = get_connection()
        rows = conn.execute(
            "SELECT name FROM projects WHERE name LIKE ? COLLATE NOCASE ORDER BY name",
            (f"{incomplete}%",),
        ).fetchall()
        conn.close()
        return [r["name"] for r in rows]
    except Exception:
        return []


def _complete_tags(incomplete: str) -> list[str]:
    try:
        from tt.db import get_connection
        conn = get_connection()
        # Handle comma-separated: complete the last fragment
        prefix, _, fragment = incomplete.rpartition(",")
        rows = conn.execute(
            "SELECT name FROM tags WHERE name LIKE ? ORDER BY name",
            (f"{fragment.strip()}%",),
        ).fetchall()
        conn.close()
        if prefix:
            return [f"{prefix},{r['name']}" for r in rows]
        return [r["name"] for r in rows]
    except Exception:
        return []


# ---------------------------------------------------------------------------
# tt start
# ---------------------------------------------------------------------------

@app.command()
def start(
    name: Optional[str] = typer.Argument(None, help="Task name"),
    tags: Optional[str] = typer.Option(
        None, "--tags", "-t",
        help="Comma-separated tags (e.g. work,coding)",
        autocompletion=_complete_tags,
    ),
    project: Optional[str] = typer.Option(
        None, "--project", "-p",
        help="Project name",
        autocompletion=_complete_projects,
    ),
) -> None:
    """Start a live timer. q / Ctrl+C saves; d discards."""
    import questionary
    from tt.entries import get_recent_task_names
    from tt.timer import run_timer

    if name is None:
        recent = get_recent_task_names(10)
        if recent:
            choices = recent + ["── new task ──"]
            choice = questionary.select(
                "Select a recent task or start a new one:",
                choices=choices,
            ).ask()
            if choice is None:
                raise SystemExit(0)
            if choice == "── new task ──":
                name = questionary.text("Task name:").ask()
            else:
                name = choice
        else:
            name = questionary.text("Task name:").ask()

        if not name:
            raise SystemExit(0)

    run_timer(name.strip(), _parse_tags(tags), project)


# ---------------------------------------------------------------------------
# tt add
# ---------------------------------------------------------------------------

@app.command()
def add(
    name: Optional[str] = typer.Argument(None, help="Task name"),
    duration: Optional[str] = typer.Option(None, "--duration", "-d", help="Duration HH:MM"),
    tags: Optional[str] = typer.Option(
        None, "--tags", "-t",
        help="Comma-separated tags",
        autocompletion=_complete_tags,
    ),
    project: Optional[str] = typer.Option(
        None, "--project", "-p",
        help="Project name",
        autocompletion=_complete_projects,
    ),
    at: Optional[str] = typer.Option(
        None, "--at",
        help="Start time, e.g. '14:30' or '2024-01-15 09:00'",
    ),
) -> None:
    """Add a time entry manually."""
    import questionary
    from dateutil import parser as dtparser
    from tt.entries import add_entry
    from tt.display import fmt_duration

    # Track whether we entered fully-interactive mode (no name given on CLI).
    # In that case we also prompt for optional fields.
    fully_interactive = name is None

    # Prompt for required fields
    if name is None:
        name = questionary.text("Task name:").ask()
        if not name:
            raise SystemExit(0)

    if duration is None:
        duration = questionary.text("Duration (HH:MM):").ask()
        if not duration:
            raise SystemExit(0)

    duration_sec = _parse_duration(duration)

    # Optional interactive prompts — only when fully interactive
    if fully_interactive:
        if tags is None:
            tags_input = questionary.text("Tags (comma-separated, or Enter to skip):").ask()
            tags = tags_input if tags_input else None

        if project is None:
            proj_input = questionary.text("Project (or Enter to skip):").ask()
            project = proj_input if proj_input else None

        if at is None:
            at_input = questionary.text(
                "Start time (e.g. '14:30' or '2024-01-15 09:00', or Enter for now):"
            ).ask()
            at = at_input if at_input else None

    # Resolve start/end times
    if at:
        try:
            start_time = dtparser.parse(at)
            if start_time.tzinfo is None:
                start_time = start_time.astimezone(timezone.utc)
            else:
                start_time = start_time.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            raise typer.BadParameter(f"Cannot parse --at value: {at!r}")
    else:
        start_time = datetime.now(timezone.utc) - timedelta(seconds=duration_sec)

    end_time = start_time + timedelta(seconds=duration_sec)

    entry_id = add_entry(
        name=name.strip(),
        start_time=start_time,
        end_time=end_time,
        duration_sec=duration_sec,
        mode="entry",
        tags=_parse_tags(tags),
        project_name=project or None,
    )
    console.print(
        f"[green]Added![/green] Entry [dim]#{entry_id}[/dim]: "
        f"[bold]{name.strip()}[/bold] — {fmt_duration(duration_sec)}"
    )


# ---------------------------------------------------------------------------
# tt log
# ---------------------------------------------------------------------------

@app.command(name="log")
def log_cmd(
    period: str = typer.Option("this-week", "--period", help="Time period"),
    tags: Optional[str] = typer.Option(None, "--tags", help="Comma-separated tags (AND filter)"),
    project: Optional[str] = typer.Option(
        None, "--project", autocompletion=_complete_projects
    ),
    format: str = typer.Option("table", "--format", help="table | csv | json"),
) -> None:
    """List time entries."""
    from tt.filters import query_entries
    from tt.display import render_entries_table

    try:
        entries = query_entries(period=period, tags=_parse_tags(tags), project=project)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise SystemExit(1)

    result = render_entries_table(entries, output_format=format)
    if result:
        typer.echo(result, nl=False)


# ---------------------------------------------------------------------------
# tt summary
# ---------------------------------------------------------------------------

@app.command()
def summary(
    period: str = typer.Option("this-week", "--period", help="Time period"),
    tags: Optional[str] = typer.Option(None, "--tags", help="Comma-separated tags (AND filter)"),
    project: Optional[str] = typer.Option(
        None, "--project", autocompletion=_complete_projects
    ),
) -> None:
    """Show an aggregated summary."""
    from tt.filters import query_entries
    from tt.display import render_summary

    try:
        entries = query_entries(period=period, tags=_parse_tags(tags), project=project)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise SystemExit(1)

    render_summary(entries)


# ---------------------------------------------------------------------------
# tt edit
# ---------------------------------------------------------------------------

@app.command()
def edit(
    entry_id: int = typer.Argument(..., help="ID of the entry to edit"),
) -> None:
    """Interactively edit an existing entry."""
    import questionary
    from tt.entries import get_entry_by_id, update_entry
    from tt.display import fmt_duration, fmt_datetime

    entry = get_entry_by_id(entry_id)
    if entry is None:
        console.print(f"[red]Error:[/red] Entry #{entry_id} not found.")
        raise SystemExit(1)

    console.print(f"\nEditing [bold]#{entry_id}[/bold]: {entry.name}")
    console.print(f"  Date:     {fmt_datetime(entry.start_time)}")
    console.print(f"  Duration: {fmt_duration(entry.duration_sec)}")
    console.print(f"  Project:  {entry.project_name or '(none)'}")
    console.print(f"  Tags:     {', '.join(entry.tags) or '(none)'}\n")

    name = questionary.text("Name:", default=entry.name).ask()
    if name is None:
        console.print("Cancelled.")
        return
    name = name or entry.name

    dur_str = questionary.text(
        "Duration (HH:MM):", default=fmt_duration(entry.duration_sec)
    ).ask()
    if dur_str is None:
        console.print("Cancelled.")
        return
    duration_sec = _parse_duration(dur_str or fmt_duration(entry.duration_sec))

    proj = questionary.text(
        "Project (blank to remove):", default=entry.project_name or ""
    ).ask()
    if proj is None:
        console.print("Cancelled.")
        return

    tags_str = questionary.text(
        "Tags (comma-separated, blank to clear):", default=",".join(entry.tags)
    ).ask()
    if tags_str is None:
        console.print("Cancelled.")
        return

    update_entry(
        entry_id=entry_id,
        name=name.strip(),
        duration_sec=duration_sec,
        project_name=proj.strip(),
        tags=_parse_tags(tags_str),
    )
    console.print(f"[green]Updated![/green] Entry #{entry_id}")


# ---------------------------------------------------------------------------
# tt delete
# ---------------------------------------------------------------------------

@app.command()
def delete(
    entry_id: int = typer.Argument(..., help="ID of the entry to delete"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
) -> None:
    """Delete a time entry."""
    import questionary
    from tt.entries import get_entry_by_id, delete_entry
    from tt.display import fmt_duration

    entry = get_entry_by_id(entry_id)
    if entry is None:
        console.print(f"[red]Error:[/red] Entry #{entry_id} not found.")
        raise SystemExit(1)

    if not yes:
        confirm = questionary.confirm(
            f"Delete #{entry_id}: {entry.name} ({fmt_duration(entry.duration_sec)})?",
            default=False,
        ).ask()
        if not confirm:
            console.print("Cancelled.")
            return

    if delete_entry(entry_id):
        console.print(f"[green]Deleted![/green] Entry #{entry_id}")
    else:
        console.print(f"[red]Error:[/red] Could not delete entry #{entry_id}")
        raise SystemExit(1)


# ---------------------------------------------------------------------------
# tt tags
# ---------------------------------------------------------------------------

@tags_app.command("list")
def tags_list() -> None:
    """List all tags and their usage counts."""
    from tt.db import get_connection

    conn = get_connection()
    rows = conn.execute(
        """SELECT t.name, COUNT(et.entry_id) AS cnt
           FROM tags t
           LEFT JOIN entry_tags et ON t.id = et.tag_id
           GROUP BY t.id
           ORDER BY cnt DESC, t.name""",
    ).fetchall()
    conn.close()

    if not rows:
        console.print("[dim]No tags found.[/dim]")
        return

    table = Table(show_header=True, header_style="bold cyan", box=None)
    table.add_column("Tag")
    table.add_column("Entries", justify="right")
    for row in rows:
        table.add_row(f"#{row['name']}", str(row['cnt']))
    console.print(table)


@tags_app.command("delete")
def tags_delete(
    name: str = typer.Argument(..., help="Tag name to delete"),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Delete a tag. Removes associations but keeps entries."""
    import questionary
    from tt.entries import normalize_tag
    from tt.db import get_connection

    name = normalize_tag(name)
    conn = get_connection()
    row = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
    if row is None:
        conn.close()
        console.print(f"[red]Error:[/red] Tag '#{name}' not found.")
        raise SystemExit(1)

    if not yes:
        confirm = questionary.confirm(
            f"Delete tag '#{name}'? (entry associations will be removed)",
            default=False,
        ).ask()
        if not confirm:
            conn.close()
            console.print("Cancelled.")
            return

    conn.execute("DELETE FROM tags WHERE name = ?", (name,))
    conn.commit()
    conn.close()
    console.print(f"[green]Deleted![/green] Tag '#{name}'")


@tags_app.command("rename")
def tags_rename(
    old_name: str = typer.Argument(..., help="Current tag name"),
    new_name: str = typer.Argument(..., help="New tag name"),
) -> None:
    """Rename a tag."""
    from tt.entries import normalize_tag
    from tt.db import get_connection

    old_name = normalize_tag(old_name)
    new_name = normalize_tag(new_name)

    if not new_name or " " in new_name:
        console.print("[red]Error:[/red] Tag names cannot be empty or contain spaces.")
        raise SystemExit(1)

    conn = get_connection()
    if conn.execute("SELECT id FROM tags WHERE name = ?", (old_name,)).fetchone() is None:
        conn.close()
        console.print(f"[red]Error:[/red] Tag '#{old_name}' not found.")
        raise SystemExit(1)

    if conn.execute("SELECT id FROM tags WHERE name = ?", (new_name,)).fetchone() is not None:
        conn.close()
        console.print(f"[red]Error:[/red] Tag '#{new_name}' already exists.")
        raise SystemExit(1)

    conn.execute("UPDATE tags SET name = ? WHERE name = ?", (new_name, old_name))
    conn.commit()
    conn.close()
    console.print(f"[green]Renamed![/green] '#{old_name}' → '#{new_name}'")


# ---------------------------------------------------------------------------
# tt projects
# ---------------------------------------------------------------------------

@projects_app.command("list")
def projects_list() -> None:
    """List all projects."""
    from tt.db import get_connection

    conn = get_connection()
    rows = conn.execute(
        """SELECT p.*, COUNT(e.id) AS entry_count
           FROM projects p
           LEFT JOIN entries e ON e.project_id = p.id
           GROUP BY p.id
           ORDER BY p.status ASC, p.name COLLATE NOCASE ASC""",
    ).fetchall()
    conn.close()

    if not rows:
        console.print("[dim]No projects found.[/dim]")
        return

    table = Table(show_header=True, header_style="bold cyan", box=None)
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Name")
    table.add_column("Status")
    table.add_column("Description")
    table.add_column("Entries", justify="right")

    for row in rows:
        status_style = "green" if row["status"] == "active" else "dim"
        table.add_row(
            str(row["id"]),
            row["name"],
            f"[{status_style}]{row['status']}[/{status_style}]",
            row["description"] or "",
            str(row["entry_count"]),
        )
    console.print(table)


@projects_app.command("create")
def projects_create(
    name: str = typer.Argument(..., help="Project name"),
    description: Optional[str] = typer.Option(None, "--description", "-d"),
) -> None:
    """Create a new project."""
    from tt.db import get_connection

    conn = get_connection()
    if conn.execute(
        "SELECT id FROM projects WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone():
        conn.close()
        console.print(f"[red]Error:[/red] Project '{name}' already exists.")
        raise SystemExit(1)

    conn.execute(
        "INSERT INTO projects (name, description, status) VALUES (?, ?, 'active')",
        (name, description),
    )
    conn.commit()
    conn.close()
    console.print(f"[green]Created![/green] Project '{name}'")


@projects_app.command("delete")
def projects_delete(
    name: str = typer.Argument(..., help="Project name"),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Delete a project. Refuses if entries are associated."""
    import questionary
    from tt.db import get_connection

    conn = get_connection()
    row = conn.execute(
        "SELECT id FROM projects WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone()
    if row is None:
        conn.close()
        console.print(f"[red]Error:[/red] Project '{name}' not found.")
        raise SystemExit(1)

    count = conn.execute(
        "SELECT COUNT(*) AS c FROM entries WHERE project_id = ?", (row["id"],)
    ).fetchone()["c"]
    if count > 0:
        conn.close()
        console.print(
            f"[red]Error:[/red] Cannot delete '{name}' — it has {count} entr"
            f"{'y' if count == 1 else 'ies'}. "
            "Use [bold]tt edit <id>[/bold] to reassign them first."
        )
        raise SystemExit(1)

    if not yes:
        confirm = questionary.confirm(f"Delete project '{name}'?", default=False).ask()
        if not confirm:
            conn.close()
            console.print("Cancelled.")
            return

    conn.execute("DELETE FROM projects WHERE id = ?", (row["id"],))
    conn.commit()
    conn.close()
    console.print(f"[green]Deleted![/green] Project '{name}'")


@projects_app.command("archive")
def projects_archive(
    name: str = typer.Argument(..., help="Project name"),
) -> None:
    """Archive a project (hides it from pickers)."""
    from tt.db import get_connection

    conn = get_connection()
    cur = conn.execute(
        "UPDATE projects SET status = 'archived' WHERE name = ? COLLATE NOCASE", (name,)
    )
    conn.commit()
    conn.close()

    if cur.rowcount == 0:
        console.print(f"[red]Error:[/red] Project '{name}' not found.")
        raise SystemExit(1)
    console.print(f"[green]Archived![/green] Project '{name}'")


@projects_app.command("unarchive")
def projects_unarchive(
    name: str = typer.Argument(..., help="Project name"),
) -> None:
    """Restore an archived project to active status."""
    from tt.db import get_connection

    conn = get_connection()
    cur = conn.execute(
        "UPDATE projects SET status = 'active' WHERE name = ? COLLATE NOCASE", (name,)
    )
    conn.commit()
    conn.close()

    if cur.rowcount == 0:
        console.print(f"[red]Error:[/red] Project '{name}' not found.")
        raise SystemExit(1)
    console.print(f"[green]Restored![/green] Project '{name}' is now active.")
