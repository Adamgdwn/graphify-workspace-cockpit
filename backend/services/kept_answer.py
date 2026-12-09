"""An answer kept in the cockpit's state for a while, so opening a screen again is instant.

Used by the map's check of folders not chosen (M4) and the clean-up list (M6). The kept file holds the
answer's ``key`` (the rules version and the scope it answered) beside the ``result``; a different key, an
answer older than ``keep_for`` or ``refresh`` works the answer out again.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path


def kept_answer(
    cache_file: Path,
    key: Mapping[str, object],
    keep_for: timedelta,
    compute: Callable[[], dict],
    write_json_atomic: Callable[[Path, object], None],
    *,
    refresh: bool = False,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> dict:
    """The kept result for ``key`` while it is younger than ``keep_for``; otherwise a new one, kept.

    The result carries ``checked_at``.
    """
    current = now()
    if not refresh:
        kept = _young_result(cache_file, key, keep_for, current)
        if kept is not None:
            return kept
    result = {**compute(), "checked_at": current.isoformat(timespec="seconds")}
    write_json_atomic(cache_file, {**key, "result": result})
    return result


def _young_result(cache_file: Path, key: Mapping[str, object], keep_for: timedelta, current: datetime) -> dict | None:
    try:
        kept = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(kept, dict) or not isinstance(kept.get("result"), dict):
        return None
    if any(kept.get(name) != value for name, value in key.items()):
        return None
    try:
        checked = datetime.fromisoformat(str(kept["result"].get("checked_at")))
    except ValueError:
        return None
    return kept["result"] if timedelta(0) <= current - checked < keep_for else None
