# Time Tracker V1 — Implementation Outline

## 1. Technology Stack

### Language
- **Python**

### CLI Framework
- **Click**

### Storage Backend
- **SQLite** — relational, query-friendly for filtering views, transactions, mature tooling

### Configuration
- A config file (`~/.config/time_tracker/config.toml` or `~/.time_tracker/config.toml`) storing:
  - Path to the database file
  - Default time display format
  - Any user preferences

---

## 2. Data Model

### `entries` table
| Field        | Type     | Notes                                      |
|-------------|----------|--------------------------------------------|
| id           | INTEGER  | Primary key, auto-increment                |
| name         | TEXT     | Task name                                  |
| start_time   | DATETIME | UTC timestamp when task started            |
| end_time     | DATETIME | UTC timestamp when task ended              |
| duration_sec | INTEGER  | Duration in seconds (computed or entered)  |
| mode         | TEXT     | `"timer"` or `"entry"`                     |
| project_id   | INTEGER  | Foreign key to `projects`, nullable        |
| created_at   | DATETIME | UTC timestamp of record creation           |

### `tags` table
| Field | Type    | Notes                    |
|-------|---------|--------------------------|
| id    | INTEGER | Primary key              |
| name  | TEXT    | Tag name (unique)        |

### `entry_tags` table (many-to-many join)
| Field    | Type    | Notes                    |
|----------|---------|--------------------------|
| entry_id | INTEGER | FK to `entries`          |
| tag_id   | INTEGER | FK to `tags`             |

### `projects` table
| Field      | Type    | Notes                    |
|------------|---------|--------------------------|
| id         | INTEGER | Primary key              |
| name       | TEXT    | Project name (unique)    |
| created_at | DATETIME|                          |

---

## 3. Feature Implementation

### 3.1 Timer Mode

**Command:**
```
tt start "Task name" [--tags tag1,tag2] [--project proj]
```

**Flow:**
`tt start` is a long-running foreground command. It blocks the terminal, displaying a live elapsed-time counter. The user stops the timer by pressing `q` or sending SIGINT (Ctrl+C), at which point `duration_sec` is computed and a new row is inserted into `entries`. If the user presses `d` then a message warning the user that the timer will be discarded without saving is shown and then if the users confirms by pressing `y` then the timer is discarded. 

There is no separate `tt stop`, `tt cancel`, or `tt status` command — the timer exists only for the lifetime of the `tt start` process.

**Live display:**
- Show task name, tags, project, and a ticking elapsed-time counter (e.g., using `rich`'s Live or a simple loop with `\r`).

**Task name history / quick-restart:**
- Query the `entries` table for the most recent unique task names.
- On `tt start` with no name argument, present an interactive picker (e.g., using `questionary` or `InquirerPy` for Python) showing recent task names. Maximum number of recent tasks to show in the picker: 10

**Challenges:**
- Keeping the terminal in a clean state if the process is killed unexpectedly (use `try/finally` to restore terminal settings).
- Clock skew or system sleep: `duration_sec` should be computed from wall-clock timestamps, not process uptime, which this design already handles correctly.
- What happens if the user's machine clock changes (e.g., NTP adjustment) while a timer is running?

**Notes:**
- The user should not be allowed to have more than one concurrent timer.

---

### 3.2 Entry Mode

**Command:**
```
tt add "Task name" --duration <duration> [--tags tag1,tag2] [--project proj] [--at <datetime>]
```

**Duration format:**
- HH:MM format: `"1:30"`

**The `--at` flag (optional):** Let the user specify when the task started, so they can backfill entries for tasks they forgot to track in real time.

**Notes:**
- Entry mode should also support interactive prompts if flags are omitted.
- There should be an edit command to correct existing entries.

---

### 3.3 Tags

**Implementation:**
- Tags are stored in the `tags` table with a unique name index.
- When a task is created, each tag name is looked up (or inserted) in `tags`, then a row is added to `entry_tags`.
- Tag names should be normalized: lowercased, stripped of leading `#`.

**Commands:**
```
tt tags list                   # list all tags ever used
tt tags delete <name>          # remove a tag and all its associations
```

**Notes:**
- Tag names should not allow spaces.
- Deleting a tag should not delete entries that had that tag, it should just remove the association.
- There should be a tag rename command
- Tags should be surfaced with autocomplete in the CLI

**Challenges:**
- Keeping the tag normalization consistent across `start`, `add`, and filter commands.

---

### 3.4 Projects

**Implementation:**
- Projects are stored in the `projects` table.
- Each `entries` row has a nullable `project_id` FK.
- At most one project per entry (enforced by the schema — single FK column).
- Deleting a project should dissociate refuse deletion while entries exist
- project names should be case-insensitive
- There should be a project description field
- Projects should have a status (active/archived) to hide old projects from pickers without deleting them

**Commands:**
```
tt projects list               # list all projects
tt projects create <name>      # explicitly create a project
tt projects delete <name>      # delete a project (and optionally dissociate entries)
```

**Auto-creation:** If a user specifies `--project new_project` and `new_project` does not exist, auto-create it rather than erroring.


**Challenges:**
- Enforcing the one-project-per-entry constraint at the application layer in addition to the schema.

---

### 3.5 Views / Filtering

**Command:**
```
tt log [--period <period>] [--tags tag1,tag2] [--project <name>] [--format <format>]
tt summary [--period <period>] [--tags tag1,tag2] [--project <name>]
```

**Supported `--period` values:**
- `this-week`, `last-week`, `2-weeks-ago`, ...
- `this-month`, `last-month`, `2-months-ago`, ...
- `this-year`, `last-year`, ...
- `YYYY-MM-DD:YYYY-MM-DD` for custom ranges
- `today`, `yesterday`

**Implementation:**
- Translate each period keyword into a `(start_datetime, end_datetime)` pair in the query layer.
- Use parameterized SQL queries against the `entries` table, joining `entry_tags` and `tags` as needed.
- Multiple `--tags` values form an AND or OR filter (design choice).
- The `--tags` filter should be AND (entry must have ALL listed tags) 
- Default period when no `--period` is specified: this week
- How to display durations: `HH:MM`

**`tt log` output:** A table of entries with columns: date, task name, duration, project, tags.

**`tt summary` output:** Aggregated totals:
- Total time tracked in the period
- Time per project
- Time per tag
- Top tasks by time

**Output format options:**
- Plain text table (default, using `rich` or `tabulate`)
- CSV (`--format csv`) for export

**Challenges:**
- Translating relative week/month/year periods correctly with respect to locale start-of-week (Monday vs Sunday).
- Handling the "2-weeks-ago" pattern generically without hardcoding every possible value.
- Timezone handling: store in UTC, display in local time.

**Notes:**
- the view should respect local timezone
- there should be an export feature (e.g., to CSV or JSON)
- there should be a `tt edit <id>` command to correct past entries

---

## 4. CLI Structure Summary

```
tt start [name] [--tags ...] [--project ...]   # blocks until stopped with keypress; Ctrl+C discards
tt add <name> --duration <dur> [--tags ...] [--project ...] [--at ...]
tt log [--period ...] [--tags ...] [--project ...] [--format ...]
tt summary [--period ...] [--tags ...] [--project ...]
tt tags list
tt tags delete <name>
tt projects list
tt projects create <name>
tt projects delete <name>
tt edit <id>        (optional / future)
tt delete <id>      (optional / future)
```

---

## 5. Project Structure (Python)

```
time_tracker_v1/
├── tt/                        # main package
│   ├── __init__.py
│   ├── cli.py                 # Typer app, command definitions
│   ├── db.py                  # SQLite connection, schema migrations
│   ├── models.py              # dataclasses / pydantic models for Entry, Tag, Project
│   ├── timer.py               # timer start/stop/status logic
│   ├── entries.py             # entry creation, querying
│   ├── filters.py             # period/tag/project query builders
│   ├── display.py             # table rendering, summary formatting
│   └── config.py              # config file loading
├── tests/
│   ├── test_timer.py
│   ├── test_entries.py
│   ├── test_filters.py
│   └── test_display.py
├── pyproject.toml             # dependencies, entry point (tt = tt.cli:app)
└── README.md
```

---

## 6. Key Dependencies (Python)

| Library       | Purpose                                      |
|--------------|----------------------------------------------|
| `typer`       | CLI framework                                |
| `rich`        | Terminal table rendering, pretty output      |
| `questionary` | Interactive prompts (task name picker)       |
| `pytimeparse` | Parse human duration strings like "1h 30m"  |
| `python-dateutil` | Relative date arithmetic for periods    |

---

## 7. Implementation Challenges Summary

| Challenge                          | Mitigation                                              |
|-----------------------------------|---------------------------------------------------------|
| Terminal cleanup on unexpected exit| Wrap timer loop in `try/finally` to restore terminal    |
| Relative period arithmetic         | Use `dateutil.relativedelta` for month/year boundaries  |
| Timezone correctness               | Store all datetimes as UTC, convert to local on display |
| Tag normalization consistency      | Centralize normalization in a single utility function   |
| Duration string parsing            | Use `pytimeparse` + validation layer                    |
| Interactive name picker UX         | `questionary` with fuzzy search over recent task names  |

---