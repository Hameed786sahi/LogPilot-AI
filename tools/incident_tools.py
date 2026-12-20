"""Agent-callable tools for incidents (save, retrieve, verify).

- save_incident: persist a new incident from an AI analysis
- get_previous_incidents: retrieve past incidents for context (read-only)
- verify_incident: check whether an incident's events have recurred after the fix attempt

verification is pure Python — no AI involved — so it never overclaims.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from database.db import get_conn


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hydrate(row: dict) -> dict:
    """Parse JSON-encoded columns into Python lists."""
    out = dict(row)
    for key in ("evidence", "recommendation"):
        try:
            out[key] = json.loads(out[key]) if out.get(key) else []
        except Exception:
            out[key] = []
    return out


# ---------------------------------------------------------------------------
# Save
# ---------------------------------------------------------------------------

def save_incident(
    title: str,
    severity: str,
    root_cause: str,
    evidence: list[dict],
    recommendation: list[dict],
    status: str = "open",
    source: str = "live",
) -> str:
    """Persist a new incident. Returns the short incident_id."""
    incident_id = uuid.uuid4().hex[:8]
    now = _now_iso()

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO incidents
                (incident_id, title, severity, root_cause, evidence,
                 recommendation, status, source, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                (title or "Untitled incident")[:200],
                severity or "unknown",
                root_cause or "",
                json.dumps(evidence or []),
                json.dumps(recommendation or []),
                status,
                source,
                now,
                now,
            ),
        )
    return incident_id


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------

def get_previous_incidents(
    limit: int = 10,
    source: str = "live",
    status: Optional[str] = None,
) -> list[dict]:
    """Return previous incidents, newest first. JSON columns hydrated."""
    sql = "SELECT * FROM incidents WHERE source = ?"
    params: list = [source]
    if status:
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(int(limit))

    with get_conn() as conn:
        cur = conn.execute(sql, params)
        rows = [dict(r) for r in cur.fetchall()]
    return [_hydrate(r) for r in rows]


def get_incident(incident_id: str) -> Optional[dict]:
    """Fetch a single incident by ID. Returns None if not found."""
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT * FROM incidents WHERE incident_id = ?", (incident_id,)
        )
        row = cur.fetchone()
    return _hydrate(dict(row)) if row else None


def update_incident_status(incident_id: str, status: str) -> bool:
    """Update the status of an incident. Returns True if a row was modified."""
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE incidents SET status = ?, updated_at = ? WHERE incident_id = ?",
            (status, _now_iso(), incident_id),
        )
        return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Verify (pure Python — no Gemini)
# ---------------------------------------------------------------------------

def verify_incident(
    incident_id: str,
    since: Optional[str] = None,
) -> dict:
    """Check whether the events associated with an incident have recurred.

    Parameters
    ----------
    incident_id : str
        The incident to verify.
    since : str | None
        ISO-8601 UTC timestamp. If None, uses the incident's created_at.
        Typically you pass the time the user marked their fix as attempted.

    Returns
    -------
    dict with keys:
        observed_recurrence      bool
        incident_id              str
        observed_since           ISO str
        observed_until           ISO str
        observation_window_seconds int
        patterns_checked         int
        matched_events           list[dict]  (up to 10)
        caveats                  str — never claims permanent fix
    """
    incident = get_incident(incident_id)
    if not incident:
        return {"error": f"Incident {incident_id} not found"}

    evidence = incident.get("evidence") or []
    if not evidence:
        return {
            "observed_recurrence": False,
            "incident_id": incident_id,
            "patterns_checked": 0,
            "observed_since": since or incident["created_at"],
            "observed_until": _now_iso(),
            "observation_window_seconds": 0,
            "matched_events": [],
            "caveats": "No evidence patterns recorded for this incident; cannot verify.",
        }

    # Extract unique (channel, windows_event_id) patterns from evidence.
    patterns: set[tuple[str, int]] = set()
    for ev in evidence:
        if not isinstance(ev, dict):
            continue
        ch = ev.get("channel")
        eid = ev.get("event_id")
        if ch and eid is not None:
            try:
                patterns.add((str(ch), int(eid)))
            except (TypeError, ValueError):
                continue

    since_ts = since or incident["created_at"]
    now_ts = _now_iso()

    matched: list[dict] = []
    with get_conn() as conn:
        for ch, eid in patterns:
            cur = conn.execute(
                """
                SELECT id, record_id, timestamp, channel, provider, event_id,
                       level, level_name, message
                FROM system_events
                WHERE source = ?
                  AND channel = ?
                  AND event_id = ?
                  AND timestamp >= ?
                ORDER BY timestamp DESC
                LIMIT 20
                """,
                (incident["source"], ch, eid, since_ts),
            )
            matched.extend(dict(r) for r in cur.fetchall())

    # Observation window in seconds
    try:
        since_dt = datetime.fromisoformat(since_ts.replace("Z", "+00:00"))
        if since_dt.tzinfo is None:
            since_dt = since_dt.replace(tzinfo=timezone.utc)
        window = int((datetime.now(timezone.utc) - since_dt).total_seconds())
    except Exception:
        window = 0

    return {
        "observed_recurrence": len(matched) > 0,
        "incident_id": incident_id,
        "observed_since": since_ts,
        "observed_until": now_ts,
        "observation_window_seconds": window,
        "patterns_checked": len(patterns),
        "matched_events": matched[:10],
        "caveats": (
            "Based on available local log data in the observation window. "
            "Absence of recurrence in this window does NOT guarantee a "
            "permanent fix. Continue monitoring over a longer period."
        ),
    }