"""Config loading + small helpers shared across modules."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path


def load(path):
    import yaml
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def today():
    return datetime.now(timezone.utc).date()


def ws_path(cfg, *parts):
    return Path(cfg["paths"]["workspace"]).resolve().joinpath(*parts)
