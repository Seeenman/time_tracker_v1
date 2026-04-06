from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "time_tracker"
CONFIG_FILE = CONFIG_DIR / "config.toml"
DEFAULT_DB_PATH = CONFIG_DIR / "time_tracker.db"
LOCK_FILE = CONFIG_DIR / "timer.lock"


@dataclass
class Config:
    db_path: Path = DEFAULT_DB_PATH
    week_start: str = "monday"  # "monday" or "sunday"

    def __post_init__(self) -> None:
        if isinstance(self.db_path, str):
            self.db_path = Path(self.db_path)


def load_config() -> Config:
    if not CONFIG_FILE.exists():
        return Config()
    with open(CONFIG_FILE, "rb") as f:
        data = tomllib.load(f)
    return Config(
        db_path=Path(data.get("db_path", str(DEFAULT_DB_PATH))),
        week_start=data.get("week_start", "monday"),
    )
