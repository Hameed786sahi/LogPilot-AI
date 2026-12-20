"""Synthetic demo events for LogPilot AI hackathon demo.

Two realistic scenarios, clearly tagged source='demo':
  Scenario 1: Chrome keeps crashing (Application Error 1000 + WER 1001)
  Scenario 2: Windows Update service keeps stopping (SCM 7034 + 7036)

These events NEVER mix with live data — every query filters by source.
Use seed_demo_data() from the Settings page (or programmatically).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from database.db import get_conn, insert_events


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ts(minutes_ago: int) -> str:
    """ISO-8601 UTC timestamp 'minutes_ago' before now."""
    dt = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return dt.isoformat(timespec="milliseconds")


# ---------------------------------------------------------------------------
# Demo events
# ---------------------------------------------------------------------------

CHROME_CRASH_MSGS = [
    (
        "Faulting application name: chrome.exe, version: 120.0.6099.109, "
        "time stamp: 0x655e2b1a\n"
        "Faulting module name: chrome_child.dll, version: 120.0.6099.109, "
        "time stamp: 0x655e2b20\n"
        "Exception code: 0xc0000005\n"
        "Fault offset: 0x0000000000123456\n"
        "Faulting process id: 0x1a2c\n"
        "Faulting application start time: 0x01da123456789abc\n"
        "Faulting application path: C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"
    ),
    (
        "Faulting application name: chrome.exe, version: 120.0.6099.109\n"
        "Faulting module name: chrome_child.dll\n"
        "Exception code: 0xc0000005\n"
        "Fault offset: 0x0000000000234567\n"
        "Faulting process id: 0x2b3d"
    ),
    (
        "Faulting application name: chrome.exe\n"
        "Faulting module name: chrome_elf.dll\n"
        "Exception code: 0xc0000409\n"
        "Fault offset: 0x0000000000089123\n"
        "Faulting process id: 0x3c4e"
    ),
]

WER_MSGS = [
    (
        "Fault bucket , type 0\n"
        "Event Name: APPCRASH\n"
        "Response: Not available\n"
        "Cab Id: 0\n"
        "Problem signature:\n"
        "P1: chrome.exe\n"
        "P2: 120.0.6099.109\n"
        "P3: 655e2b1a\n"
        "P4: chrome_child.dll\n"
        "P5: 120.0.6099.109\n"
        "P6: 655e2b20\n"
        "P7: c0000005\n"
        "P8: 0000000000123456"
    ),
    (
        "Fault bucket , type 0\n"
        "Event Name: APPCRASH\n"
        "P1: chrome.exe\n"
        "P2: 120.0.6099.109\n"
        "P7: c0000005\n"
        "P8: 0000000000234567"
    ),
]

UPDATE_SERVICE_MSGS = [
    "The Windows Update service terminated unexpectedly.  It has done this 1 time(s).",
    "The Windows Update service terminated unexpectedly.  It has done this 2 time(s).",
    "The Windows Update service terminated unexpectedly.  It has done this 3 time(s).",
]

UPDATE_STATE_MSGS = [
    "The Windows Update service entered the stopped state.",
    "The Windows Update service entered the running state.",
    "The Windows Update service entered the stopped state.",
]


# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------

def _build_demo_events() -> list[dict]:
    """Return a list of event dicts ready for insert_events()."""
    events: list[dict] = []
    rec_id = 900_001  # high range to avoid collisions with live record_ids

    # --- Scenario 1: Chrome crashes (over the last 90 minutes) ---
    chrome_times = [90, 70, 50, 30, 12]
    for i, minutes_ago in enumerate(chrome_times):
        # Application Error 1000 (Error, level 2)
        events.append({
            "record_id": rec_id,
            "timestamp": _ts(minutes_ago),
            "channel": "Application",
            "provider": "Application Error",
            "event_id": 1000,
            "level": 2,
            "level_name": "Error",
            "message": CHROME_CRASH_MSGS[i % len(CHROME_CRASH_MSGS)],
        })
        rec_id += 1

        # Matching Windows Error Reporting 1001
        events.append({
            "record_id": rec_id,
            "timestamp": _ts(max(1, minutes_ago - 1)),
            "channel": "Application",
            "provider": "Windows Error Reporting",
            "event_id": 1001,
            "level": 4,
            "level_name": "Information",
            "message": WER_MSGS[i % len(WER_MSGS)],
        })
        rec_id += 1

    # --- Scenario 2: Windows Update service keeps stopping (over last 4 hours) ---
    update_crash_times = [240, 180, 120, 60]
    for i, minutes_ago in enumerate(update_crash_times):
        events.append({
            "record_id": rec_id,
            "timestamp": _ts(minutes_ago),
            "channel": "System",
            "provider": "Service Control Manager",
            "event_id": 7034,
            "level": 2,
            "level_name": "Error",
            "message": UPDATE_SERVICE_MSGS[i % len(UPDATE_SERVICE_MSGS)],
        })
        rec_id += 1

        events.append({
            "record_id": rec_id,
            "timestamp": _ts(max(1, minutes_ago - 2)),
            "channel": "System",
            "provider": "Service Control Manager",
            "event_id": 7036,
            "level": 4,
            "level_name": "Information",
            "message": UPDATE_STATE_MSGS[i % len(UPDATE_STATE_MSGS)],
        })
        rec_id += 1

    # --- A handful of routine info events to add noise ---
    for i in range(5):
        events.append({
            "record_id": rec_id,
            "timestamp": _ts(300 - i * 10),
            "channel": "System",
            "provider": "Service Control Manager",
            "event_id": 7036,
            "level": 4,
            "level_name": "Information",
            "message": f"The {'Print Spooler' if i % 2 else 'Task Scheduler'} "
                       f"service entered the running state.",
        })
        rec_id += 1

    return events


def seed_demo_data() -> int:
    """Insert synthetic demo events. Returns number of newly inserted rows.

    Idempotent — running twice inserts nothing new (dedup by record_id).
    """
    events = _build_demo_events()
    return insert_events(events, source="demo")


def clear_demo_data() -> int:
    """Delete all demo events. Returns number of rows removed."""
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM system_events WHERE source = 'demo'")
        return cur.rowcount


def get_demo_count() -> int:
    """Count of demo events currently in the DB."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM system_events WHERE source = 'demo'"
        ).fetchone()
    return int(row[0] or 0)