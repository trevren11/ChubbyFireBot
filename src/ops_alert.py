"""Consecutive-failure tracking so cron/watchdog can Discord-ping after N failures."""

from __future__ import annotations

from pathlib import Path


def record_failure(state_path: Path) -> int:
    count = _read_count(state_path) + 1
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(str(count))
    return count


def record_success(state_path: Path) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text("0")


def should_notify_failure(fail_count: int, threshold: int = 3) -> bool:
    return fail_count >= threshold and fail_count % threshold == 0


def _read_count(state_path: Path) -> int:
    if not state_path.exists():
        return 0
    try:
        return int(state_path.read_text().strip() or "0")
    except ValueError:
        return 0
