"""Small shared helpers for dashboard pages."""
from __future__ import annotations

from datetime import datetime, timezone


def time_ago(iso: str | None) -> str:
    """Human-friendly relative time from an ISO timestamp."""
    if not iso:
        return "never"
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = (datetime.now(timezone.utc) - dt).total_seconds()
    except Exception:
        return "?"
    if delta < 0:
        return "just now"
    if delta < 60:
        return f"{int(delta)}s ago"
    if delta < 3600:
        return f"{int(delta / 60)}m ago"
    if delta < 86400:
        return f"{int(delta / 3600)}h ago"
    return f"{int(delta / 86400)}d ago"


def format_timestamp(iso: str) -> str:
    """Format ISO-8601 UTC timestamp for table display."""
    return (iso or "").replace("T", " ")[:19]