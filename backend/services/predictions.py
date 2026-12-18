"""In-memory prediction history (most recent first)."""
from __future__ import annotations

from collections import deque
from threading import Lock

from utils import config

_lock = Lock()
_history: deque[dict] = deque(maxlen=config.PREDICTION_HISTORY_LIMIT)


def add(record: dict) -> None:
    with _lock:
        _history.appendleft(record)


def recent(limit: int = 20) -> list[dict]:
    with _lock:
        return list(_history)[:limit]
