"""Agent-callable tools for querying Windows event data.

These are the ONLY functions the AI orchestrator is allowed to call for
event data. All are read-only. All return JSON-friendly dicts/lists.
"""
from __future__ import annotations

from typing import Optional

from database.db import (
    get_event_by_channel_record,
    get_recent_events as _db_recent,
    get_related_events as _db_related,
    search_events as _db_search,
)
from tools.redact import redact, truncate


def _format_event(e: dict) -> dict:
    """Trim to what the AI needs; redact + truncate the message."""
    msg, _ = redact(e.get("message") or "")
    msg = truncate(msg, 1500)
    return {
        "row_id": e["id"],
        "record_id": e["record_id"],
        "timestamp": e["timestamp"],
        "channel": e["channel"],
        "provider": e["provider"],
        "windows_event_id": e["event_id"],
        "level": e["level"],
        "level_name": e["level_name"],
        "message": msg,
    }


# --- Tool 1: recent events -------------------------------------------------

def get_recent_events(limit: int = 20, source: str = "live") -> list[dict]:
    """Return the most recent events (newest first)."""
    rows = _db_recent(limit=int(limit), source=source)
    return [_format_event(r) for r in rows]


# --- Tool 2: search events -------------------------------------------------

def search_events(
    query: str = "",
    windows_event_id: Optional[int] = None,
    level: Optional[int] = None,
    channel: Optional[str] = None,
    hours: int = 24,
    limit: int = 50,
    source: str = "live",
) -> list[dict]:
    """Search events with optional filters. All filters AND together."""
    rows = _db_search(
        query=query,
        windows_event_id=windows_event_id,
        level=level,
        channel=channel,
        hours=hours,
        limit=limit,
        source=source,
    )
    return [_format_event(r) for r in rows]


# --- Tool 3: related events (neighborhood) ---------------------------------

def get_related_events(
    channel: str,
    record_id: int,
    window_minutes: int = 5,
    source: str = "live",
    limit: int = 50,
) -> list[dict]:
    """Return events in the same channel within ±window_minutes of the target.

    Use this to see what happened around a specific error.
    """
    rows = _db_related(
        channel=channel,
        record_id=int(record_id),
        window_minutes=int(window_minutes),
        source=source,
        limit=int(limit),
    )
    return [_format_event(r) for r in rows]


# --- Tool 4: single event lookup -------------------------------------------

def get_event(channel: str, record_id: int, source: str = "live") -> Optional[dict]:
    """Fetch one event by (channel, record_id). Returns None if not found."""
    row = get_event_by_channel_record(channel, int(record_id), source)
    return _format_event(row) if row else None