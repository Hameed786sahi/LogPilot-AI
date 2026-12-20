"""SQLite access layer for LogPilot AI.

Concurrency model:
- WAL journal mode so the collector thread can write while the UI reads.
- Each operation opens a short-lived connection (timeout=10s) and closes it.
- Deduplication is enforced by UNIQUE(channel, record_id, source) + INSERT OR IGNORE.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Iterable, Iterator, Optional

from config import DB_PATH, SCHEMA_PATH


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = _connect()
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


def insert_events(events: Iterable[dict], source: str = "live") -> int:
    rows = [
        (
            int(e["record_id"]),
            str(e["timestamp"]),
            str(e["channel"]),
            str(e.get("provider") or ""),
            int(e["event_id"]),
            int(e["level"]) if e.get("level") is not None else 0,
            str(e.get("level_name") or ""),
            str(e.get("message") or ""),
            source,
        )
        for e in events
    ]
    if not rows:
        return 0
    with get_conn() as conn:
        before = conn.total_changes
        conn.executemany(
            """
            INSERT OR IGNORE INTO system_events
                (record_id, timestamp, channel, provider, event_id,
                 level, level_name, message, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        return conn.total_changes - before


def get_recent_events(limit: int = 100, source: str = "live") -> list[dict]:
    with get_conn() as conn:
        cur = conn.execute(
            """
            SELECT id, record_id, timestamp, channel, provider, event_id,
                   level, level_name, message, source, created_at
            FROM system_events
            WHERE source = ?
            ORDER BY timestamp DESC, id DESC
            LIMIT ?
            """,
            (source, int(limit)),
        )
        return [dict(r) for r in cur.fetchall()]


def get_event_counts(source: str = "live") -> dict[str, int]:
    with get_conn() as conn:
        cur = conn.execute(
            """
            SELECT
                COUNT(*)                                              AS total,
                SUM(CASE WHEN level = 1 THEN 1 ELSE 0 END)            AS critical,
                SUM(CASE WHEN level = 2 THEN 1 ELSE 0 END)            AS error,
                SUM(CASE WHEN level = 3 THEN 1 ELSE 0 END)            AS warning,
                SUM(CASE WHEN level = 4 THEN 1 ELSE 0 END)            AS information
            FROM system_events
            WHERE source = ?
            """,
            (source,),
        )
        row = dict(cur.fetchone())
    return {k: int(v or 0) for k, v in row.items()}


def get_event_by_channel_record(
    channel: str, record_id: int, source: str = "live"
) -> Optional[dict]:
    with get_conn() as conn:
        cur = conn.execute(
            """
            SELECT id, record_id, timestamp, channel, provider, event_id,
                   level, level_name, message, source, created_at
            FROM system_events
            WHERE channel = ? AND record_id = ? AND source = ?
            LIMIT 1
            """,
            (channel, int(record_id), source),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def search_events(
    query: str = "",
    windows_event_id: Optional[int] = None,
    level: Optional[int] = None,
    channel: Optional[str] = None,
    hours: int = 24,
    limit: int = 50,
    source: str = "live",
) -> list[dict]:
    since = (datetime.now(timezone.utc) - timedelta(hours=int(hours))).isoformat(
        timespec="seconds"
    )
    clauses = ["source = ?", "timestamp >= ?"]
    params: list = [source, since]
    if query:
        clauses.append("(LOWER(message) LIKE ? OR LOWER(provider) LIKE ?)")
        like = f"%{query.lower()}%"
        params.extend([like, like])
    if windows_event_id is not None:
        clauses.append("event_id = ?")
        params.append(int(windows_event_id))
    if level is not None:
        clauses.append("level = ?")
        params.append(int(level))
    if channel:
        clauses.append("channel = ?")
        params.append(channel)
    where = " AND ".join(clauses)
    sql = f"""
        SELECT id, record_id, timestamp, channel, provider, event_id,
               level, level_name, message, source, created_at
        FROM system_events
        WHERE {where}
        ORDER BY timestamp DESC, id DESC
        LIMIT ?
    """
    params.append(int(limit))
    with get_conn() as conn:
        cur = conn.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def get_related_events(
    channel: str, record_id: int, window_minutes: int = 5,
    source: str = "live", limit: int = 50,
) -> list[dict]:
    target = get_event_by_channel_record(channel, record_id, source)
    if not target:
        return []
    try:
        ts = datetime.fromisoformat(target["timestamp"])
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
    except Exception:
        return []
    start = (ts - timedelta(minutes=int(window_minutes))).isoformat(timespec="milliseconds")
    end = (ts + timedelta(minutes=int(window_minutes))).isoformat(timespec="milliseconds")
    with get_conn() as conn:
        cur = conn.execute(
            """
            SELECT id, record_id, timestamp, channel, provider, event_id,
                   level, level_name, message, source, created_at
            FROM system_events
            WHERE source = ?
              AND channel = ?
              AND timestamp BETWEEN ? AND ?
              AND NOT (channel = ? AND record_id = ?)
            ORDER BY timestamp ASC, id ASC
            LIMIT ?
            """,
            (source, channel, start, end, channel, int(record_id), int(limit)),
        )
        return [dict(r) for r in cur.fetchall()]


def save_conversation(
    conversation_id: str, user_message: str, agent_response: str,
    related_incident: Optional[str] = None,
    tools_used: Optional[list[str]] = None,
) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO ai_conversations
                (conversation_id, user_message, agent_response,
                 related_incident, tools_used, timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                conversation_id, user_message, agent_response,
                related_incident,
                json.dumps(tools_used) if tools_used else None,
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
            ),
        )
        return cur.lastrowid


def get_conversation_turns(conversation_id: str, limit: int = 200) -> list[dict]:
    with get_conn() as conn:
        cur = conn.execute(
            """
            SELECT id, conversation_id, user_message, agent_response,
                   related_incident, tools_used, timestamp
            FROM ai_conversations
            WHERE conversation_id = ?
            ORDER BY timestamp ASC, id ASC
            LIMIT ?
            """,
            (conversation_id, int(limit)),
        )
        rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        try:
            r["tools_used"] = json.loads(r["tools_used"]) if r["tools_used"] else []
        except Exception:
            r["tools_used"] = []
    return rows


# ---------------------------------------------------------------------------
# Phase 8 — DB stats for the Settings page
# ---------------------------------------------------------------------------

def get_db_stats() -> dict:
    """Return counts used on the Settings page."""
    with get_conn() as conn:
        events_total = conn.execute("SELECT COUNT(*) FROM system_events").fetchone()[0]
        events_live = conn.execute(
            "SELECT COUNT(*) FROM system_events WHERE source = 'live'"
        ).fetchone()[0]
        events_demo = conn.execute(
            "SELECT COUNT(*) FROM system_events WHERE source = 'demo'"
        ).fetchone()[0]
        incidents = conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
        conversation_turns = conn.execute(
            "SELECT COUNT(*) FROM ai_conversations"
        ).fetchone()[0]
        distinct_conversations = conn.execute(
            "SELECT COUNT(DISTINCT conversation_id) FROM ai_conversations"
        ).fetchone()[0]
    return {
        "events_total": int(events_total or 0),
        "events_live": int(events_live or 0),
        "events_demo": int(events_demo or 0),
        "incidents": int(incidents or 0),
        "conversation_turns": int(conversation_turns or 0),
        "distinct_conversations": int(distinct_conversations or 0),
    }