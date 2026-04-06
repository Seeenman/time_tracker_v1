from __future__ import annotations

from datetime import datetime, timedelta, timezone

from flask import Flask, flash, make_response, redirect, render_template, request, url_for

from tt.db import get_connection
from tt.display import _entries_to_csv, fmt_date, fmt_datetime, fmt_duration
from tt.entries import add_entry, delete_entry, get_entry_by_id, normalize_tag, update_entry
from tt.filters import query_entries

app = Flask(__name__)
app.secret_key = "tt-local-dev-key"

app.jinja_env.globals.update(
    fmt_duration=fmt_duration,
    fmt_date=fmt_date,
    fmt_datetime=fmt_datetime,
)

PERIODS = [
    ("today", "Today"),
    ("yesterday", "Yesterday"),
    ("this-week", "This Week"),
    ("last-week", "Last Week"),
    ("this-month", "This Month"),
    ("last-month", "Last Month"),
    ("this-year", "This Year"),
    ("last-year", "Last Year"),
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_duration(s: str) -> int | None:
    """HH:MM → seconds, or None on failure."""
    try:
        parts = s.strip().split(":")
        if len(parts) != 2:
            return None
        h, m = int(parts[0]), int(parts[1])
        if not (0 <= m < 60) or h < 0:
            return None
        return h * 3600 + m * 60
    except (ValueError, AttributeError):
        return None


def _all_tags() -> list[str]:
    conn = get_connection()
    rows = conn.execute("SELECT name FROM tags ORDER BY name").fetchall()
    conn.close()
    return [r["name"] for r in rows]


def _active_projects() -> list[str]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT name FROM projects WHERE status = 'active' ORDER BY name COLLATE NOCASE"
    ).fetchall()
    conn.close()
    return [r["name"] for r in rows]


def _parse_tags(s: str) -> list[str]:
    return [t.strip() for t in s.split(",") if t.strip()]


# ---------------------------------------------------------------------------
# Log
# ---------------------------------------------------------------------------

@app.route("/")
def log():
    period = request.args.get("period", "this-week")
    tags_str = request.args.get("tags", "")
    project = request.args.get("project", "")
    fmt = request.args.get("format", "")

    tags = _parse_tags(tags_str)

    try:
        entries = query_entries(period=period, tags=tags or None, project=project or None)
    except ValueError as exc:
        flash(str(exc), "error")
        entries = []

    if fmt == "csv":
        csv_data = _entries_to_csv(entries)
        resp = make_response(csv_data)
        resp.headers["Content-Type"] = "text/csv"
        resp.headers["Content-Disposition"] = f'attachment; filename="tt_{period}.csv"'
        return resp

    total_sec = sum(e.duration_sec for e in entries)
    return render_template(
        "log.html",
        entries=entries,
        period=period,
        tags_str=tags_str,
        project=project,
        total_sec=total_sec,
        periods=PERIODS,
        all_projects=_active_projects(),
    )


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

@app.route("/summary")
def summary():
    period = request.args.get("period", "this-week")
    tags_str = request.args.get("tags", "")
    project = request.args.get("project", "")

    tags = _parse_tags(tags_str)

    try:
        entries = query_entries(period=period, tags=tags or None, project=project or None)
    except ValueError as exc:
        flash(str(exc), "error")
        entries = []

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

    return render_template(
        "summary.html",
        period=period,
        tags_str=tags_str,
        project=project,
        total_sec=total_sec,
        project_totals=sorted(project_totals.items(), key=lambda x: -x[1]),
        tag_totals=sorted(tag_totals.items(), key=lambda x: -x[1]),
        task_totals=sorted(task_totals.items(), key=lambda x: -x[1])[:10],
        periods=PERIODS,
        all_projects=_active_projects(),
    )


# ---------------------------------------------------------------------------
# Timer
# ---------------------------------------------------------------------------

@app.route("/timer")
def timer():
    return render_template("timer.html", all_tags=_all_tags(), all_projects=_active_projects())


@app.route("/timer/save", methods=["POST"])
def timer_save():
    name = request.form.get("name", "").strip()
    duration_sec = request.form.get("duration_sec", 0, type=int)
    tags_str = request.form.get("tags", "")
    project = request.form.get("project", "").strip()

    if not name:
        flash("Task name is required.", "error")
        return redirect(url_for("timer"))

    if duration_sec <= 0:
        flash("Timer duration was 0 — nothing saved.", "error")
        return redirect(url_for("timer"))

    end_time = datetime.now(timezone.utc)
    start_time = end_time - timedelta(seconds=duration_sec)

    entry_id = add_entry(
        name=name,
        start_time=start_time,
        end_time=end_time,
        duration_sec=duration_sec,
        mode="timer",
        tags=_parse_tags(tags_str),
        project_name=project or None,
    )
    flash(f"Saved: {name} — {fmt_duration(duration_sec)}", "success")
    return redirect(url_for("log"))


# ---------------------------------------------------------------------------
# Add entry
# ---------------------------------------------------------------------------

@app.route("/add", methods=["GET", "POST"])
def add():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        duration_str = request.form.get("duration", "").strip()
        tags_str = request.form.get("tags", "")
        project = request.form.get("project", "").strip()
        at_str = request.form.get("at", "").strip()

        if not name:
            flash("Task name is required.", "error")
            return redirect(url_for("add"))

        duration_sec = _parse_duration(duration_str)
        if duration_sec is None:
            flash("Invalid duration — use HH:MM (e.g. 1:30).", "error")
            return redirect(url_for("add"))

        if at_str:
            try:
                from dateutil import parser as dtparser
                start_time = dtparser.parse(at_str)
                if start_time.tzinfo is None:
                    start_time = start_time.astimezone(timezone.utc)
                else:
                    start_time = start_time.astimezone(timezone.utc)
            except Exception:
                flash(f"Cannot parse start time: {at_str!r}", "error")
                return redirect(url_for("add"))
        else:
            start_time = datetime.now(timezone.utc) - timedelta(seconds=duration_sec)

        end_time = start_time + timedelta(seconds=duration_sec)

        add_entry(
            name=name,
            start_time=start_time,
            end_time=end_time,
            duration_sec=duration_sec,
            mode="entry",
            tags=_parse_tags(tags_str),
            project_name=project or None,
        )
        flash(f"Added: {name} — {fmt_duration(duration_sec)}", "success")
        return redirect(url_for("log"))

    return render_template("add.html", all_tags=_all_tags(), all_projects=_active_projects())


# ---------------------------------------------------------------------------
# Edit entry
# ---------------------------------------------------------------------------

@app.route("/edit/<int:entry_id>", methods=["GET", "POST"])
def edit(entry_id: int):
    entry = get_entry_by_id(entry_id)
    if entry is None:
        flash(f"Entry #{entry_id} not found.", "error")
        return redirect(url_for("log"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        duration_str = request.form.get("duration", "").strip()
        tags_str = request.form.get("tags", "")
        project = request.form.get("project", "").strip()

        if not name:
            flash("Task name is required.", "error")
            return redirect(url_for("edit", entry_id=entry_id))

        duration_sec = _parse_duration(duration_str)
        if duration_sec is None:
            flash("Invalid duration — use HH:MM (e.g. 1:30).", "error")
            return redirect(url_for("edit", entry_id=entry_id))

        update_entry(
            entry_id=entry_id,
            name=name,
            duration_sec=duration_sec,
            project_name=project,
            tags=_parse_tags(tags_str),
        )
        flash(f"Updated entry #{entry_id}.", "success")
        return redirect(url_for("log"))

    return render_template(
        "edit.html",
        entry=entry,
        all_tags=_all_tags(),
        all_projects=_active_projects(),
    )


# ---------------------------------------------------------------------------
# Delete entry
# ---------------------------------------------------------------------------

@app.route("/delete/<int:entry_id>", methods=["POST"])
def delete_entry_route(entry_id: int):
    if delete_entry(entry_id):
        flash(f"Deleted entry #{entry_id}.", "success")
    else:
        flash(f"Entry #{entry_id} not found.", "error")
    return redirect(url_for("log"))


# ---------------------------------------------------------------------------
# Tags
# ---------------------------------------------------------------------------

@app.route("/tags")
def tags():
    conn = get_connection()
    rows = conn.execute(
        """SELECT t.name, COUNT(et.entry_id) AS cnt
           FROM tags t
           LEFT JOIN entry_tags et ON t.id = et.tag_id
           GROUP BY t.id
           ORDER BY cnt DESC, t.name"""
    ).fetchall()
    conn.close()
    return render_template("tags.html", tags=rows)


@app.route("/tags/delete", methods=["POST"])
def tags_delete():
    name = normalize_tag(request.form.get("name", ""))
    conn = get_connection()
    conn.execute("DELETE FROM tags WHERE name = ?", (name,))
    conn.commit()
    conn.close()
    flash(f"Deleted tag #{name}.", "success")
    return redirect(url_for("tags"))


@app.route("/tags/rename", methods=["POST"])
def tags_rename():
    old = normalize_tag(request.form.get("old", ""))
    new = normalize_tag(request.form.get("new", ""))

    if not new or " " in new:
        flash("New tag name is invalid (no spaces allowed).", "error")
        return redirect(url_for("tags"))

    conn = get_connection()
    if conn.execute("SELECT id FROM tags WHERE name = ?", (old,)).fetchone() is None:
        flash(f"Tag #{old} not found.", "error")
        conn.close()
        return redirect(url_for("tags"))

    if conn.execute("SELECT id FROM tags WHERE name = ?", (new,)).fetchone() is not None:
        flash(f"Tag #{new} already exists.", "error")
        conn.close()
        return redirect(url_for("tags"))

    conn.execute("UPDATE tags SET name = ? WHERE name = ?", (new, old))
    conn.commit()
    conn.close()
    flash(f"Renamed #{old} to #{new}.", "success")
    return redirect(url_for("tags"))


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------

@app.route("/projects")
def projects():
    conn = get_connection()
    rows = conn.execute(
        """SELECT p.*, COUNT(e.id) AS entry_count
           FROM projects p
           LEFT JOIN entries e ON e.project_id = p.id
           GROUP BY p.id
           ORDER BY p.status ASC, p.name COLLATE NOCASE ASC"""
    ).fetchall()
    conn.close()
    return render_template("projects.html", projects=rows)


@app.route("/projects/create", methods=["POST"])
def projects_create():
    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()

    if not name:
        flash("Project name is required.", "error")
        return redirect(url_for("projects"))

    conn = get_connection()
    if conn.execute(
        "SELECT id FROM projects WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone():
        flash(f"Project '{name}' already exists.", "error")
        conn.close()
        return redirect(url_for("projects"))

    conn.execute(
        "INSERT INTO projects (name, description, status) VALUES (?, ?, 'active')",
        (name, description or None),
    )
    conn.commit()
    conn.close()
    flash(f"Created project '{name}'.", "success")
    return redirect(url_for("projects"))


@app.route("/projects/delete", methods=["POST"])
def projects_delete():
    name = request.form.get("name", "").strip()
    conn = get_connection()
    row = conn.execute(
        "SELECT id FROM projects WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone()
    if row is None:
        flash(f"Project '{name}' not found.", "error")
        conn.close()
        return redirect(url_for("projects"))

    count = conn.execute(
        "SELECT COUNT(*) AS c FROM entries WHERE project_id = ?", (row["id"],)
    ).fetchone()["c"]
    if count > 0:
        flash(f"Cannot delete '{name}' — it has {count} entries.", "error")
        conn.close()
        return redirect(url_for("projects"))

    conn.execute("DELETE FROM projects WHERE id = ?", (row["id"],))
    conn.commit()
    conn.close()
    flash(f"Deleted project '{name}'.", "success")
    return redirect(url_for("projects"))


@app.route("/projects/archive", methods=["POST"])
def projects_archive():
    name = request.form.get("name", "").strip()
    action = request.form.get("action", "archive")
    new_status = "archived" if action == "archive" else "active"

    conn = get_connection()
    cur = conn.execute(
        "UPDATE projects SET status = ? WHERE name = ? COLLATE NOCASE", (new_status, name)
    )
    conn.commit()
    conn.close()

    if cur.rowcount == 0:
        flash(f"Project '{name}' not found.", "error")
    else:
        verb = "Archived" if action == "archive" else "Restored"
        flash(f"{verb} project '{name}'.", "success")
    return redirect(url_for("projects"))


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    app.run(debug=True, port=5000)
