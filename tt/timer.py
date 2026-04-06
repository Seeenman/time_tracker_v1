from __future__ import annotations

import os
import select
import sys
import termios
import tty
from datetime import datetime, timezone
from typing import Optional

from rich.console import Console

from tt.config import LOCK_FILE

console = Console()

_STATE_RUNNING = "running"
_STATE_CONFIRM_DISCARD = "confirm_discard"
_STATE_STOPPED = "stopped"
_STATE_DISCARDED = "discarded"

# Number of lines the timer display occupies
_DISPLAY_LINES = 7


# ---------------------------------------------------------------------------
# Lock file helpers (prevent concurrent timers)
# ---------------------------------------------------------------------------

def _acquire_lock() -> bool:
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    if LOCK_FILE.exists():
        try:
            pid = int(LOCK_FILE.read_text().strip())
            os.kill(pid, 0)  # raises if process is dead
            return False     # another timer is running
        except (ProcessLookupError, ValueError, PermissionError):
            pass  # stale lock — reclaim it
    LOCK_FILE.write_text(str(os.getpid()))
    return True


def _release_lock() -> None:
    try:
        LOCK_FILE.unlink(missing_ok=True)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Display helpers (raw-mode safe: uses explicit \r\n)
# ---------------------------------------------------------------------------

def _fmt_elapsed(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def _draw(
    name: str,
    tags: list[str],
    project: Optional[str],
    elapsed: float,
    state: str,
    first: bool = False,
) -> None:
    tag_str = "  ".join(f"#{t}" for t in tags) if tags else "—"
    proj_str = project or "—"

    if state == _STATE_CONFIRM_DISCARD:
        lines = [
            f"  Task:    {name}",
            f"  Project: {proj_str}",
            f"  Tags:    {tag_str}",
            f"  Time:    {_fmt_elapsed(elapsed)}",
            "",
            "  Discard timer without saving? (y/N)",
            "",
        ]
    else:
        lines = [
            "  ┌─ Timer Running ──────────────────────┐",
            f"  Task:    {name}",
            f"  Project: {proj_str}",
            f"  Tags:    {tag_str}",
            f"  Time:    {_fmt_elapsed(elapsed)}",
            "",
            "  q / Ctrl+C = save   d = discard",
        ]

    if not first:
        # Move cursor up to overwrite previous display
        sys.stdout.write(f"\033[{_DISPLAY_LINES}A")

    for line in lines:
        # In raw mode OPOST is disabled, so we must use \r\n explicitly.
        sys.stdout.write(f"\r\033[K{line}\r\n")

    sys.stdout.flush()


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def run_timer(name: str, tags: list[str], project: Optional[str]) -> None:
    if not _acquire_lock():
        console.print("[red]Error:[/red] A timer is already running in another terminal.")
        raise SystemExit(1)

    start_time = datetime.now(timezone.utc)
    state = _STATE_RUNNING

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)

    try:
        tty.setraw(fd)
        _draw(name, tags, project, 0.0, state, first=True)

        while state in (_STATE_RUNNING, _STATE_CONFIRM_DISCARD):
            elapsed = (datetime.now(timezone.utc) - start_time).total_seconds()
            _draw(name, tags, project, elapsed, state)

            rlist, _, _ = select.select([sys.stdin], [], [], 0.25)
            if not rlist:
                continue

            key = sys.stdin.read(1)

            if state == _STATE_RUNNING:
                if key in ("q", "\x03"):   # q  or  Ctrl+C
                    state = _STATE_STOPPED
                elif key == "d":
                    state = _STATE_CONFIRM_DISCARD

            elif state == _STATE_CONFIRM_DISCARD:
                if key.lower() == "y":
                    state = _STATE_DISCARDED
                else:
                    state = _STATE_RUNNING

    except Exception:
        # On any unexpected error, stop and save what we have.
        state = _STATE_STOPPED
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
        _release_lock()

    # Blank the last timer line so output looks clean
    sys.stdout.write("\r\033[K\n")
    sys.stdout.flush()

    if state == _STATE_DISCARDED:
        console.print("[dim]Timer discarded — nothing was saved.[/dim]")
        return

    end_time = datetime.now(timezone.utc)
    duration_sec = int((end_time - start_time).total_seconds())

    from tt.entries import add_entry
    from tt.display import fmt_duration

    entry_id = add_entry(
        name=name,
        start_time=start_time,
        end_time=end_time,
        duration_sec=duration_sec,
        mode="timer",
        tags=tags,
        project_name=project,
    )

    console.print(
        f"[green]Saved![/green] Entry [dim]#{entry_id}[/dim]: "
        f"[bold]{name}[/bold] — {fmt_duration(duration_sec)}"
    )
