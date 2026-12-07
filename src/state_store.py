"""Persistent JSON state management for the ticket monitor bot."""

from __future__ import annotations

import copy
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from src.config import BST_TZ

DEFAULT_STATE: dict[str, Any] = {
    "mode": "5m",
    "heartbeat_enabled": True,
    "last_check_ts": 0,
    "last_check_result": "Never checked yet",
    "last_check_ok": None,
    "total_checks": 0,
    "consecutive_failures": 0,
    "last_failure_warning_count": 0,
    "last_heartbeat_ts": 0,
    "last_update_id": 0,
    "alerted_signatures": [],
    "alert": {
        "active": False,
        "acknowledged": False,
        "is_test": False,
        "last_sent_ts": 0,
        "message_text": "",
        "halls": [],
        "showtimes": [],
        "booking_url": "",
    },
}


def _deep_merge(defaults: dict[str, Any], loaded: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(defaults)
    for key, value in loaded.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_state(path: Path) -> dict[str, Any]:
    """Load state JSON from disk, filling in missing default fields."""
    if not path.exists():
        return copy.deepcopy(DEFAULT_STATE)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return copy.deepcopy(DEFAULT_STATE)
        return _deep_merge(DEFAULT_STATE, raw)
    except (json.JSONDecodeError, OSError):
        return copy.deepcopy(DEFAULT_STATE)


def save_state(path: Path, state: dict[str, Any]) -> None:
    """Atomically write state JSON to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(
        json.dumps(state, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    tmp_path.replace(path)


def format_bst(timestamp: float | int) -> str:
    """Format a Unix timestamp in Bangladesh Standard Time (UTC+6)."""
    if not timestamp:
        return "Never"
    dt = datetime.fromtimestamp(float(timestamp), tz=BST_TZ)
    return dt.strftime("%Y-%m-%d %I:%M:%S %p BST (UTC+6)")
