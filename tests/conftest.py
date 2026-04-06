"""Shared pytest fixtures."""
from __future__ import annotations

from pathlib import Path

import pytest

from tt import config as _config
from tt.config import Config


@pytest.fixture()
def tmp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Patch load_config so every DB call goes to a temp SQLite file."""
    db_file = tmp_path / "test.db"

    def _mock_load() -> Config:
        return Config(db_path=db_file)

    monkeypatch.setattr(_config, "load_config", _mock_load)
    return db_file
