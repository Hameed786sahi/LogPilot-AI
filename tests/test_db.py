"""Unit tests for database.db — schema, insert, dedup, queries."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from database.db import (
    get_event_by_channel_record,
    get_event_counts,
    get_recent_events,
    init_db,
    insert_events,
    search_events,
)


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Redirect the DB to a temp file for each test."""
    db_path = tmp_path / "test.db"
    monkeypatch.setattr("database.db.DB_PATH", db_path)
    init_db()
    yield db_path


def _recent_ts(minutes_ago: int = 0) -> str:
    return (
        datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    ).isoformat(timespec="milliseconds")


def _event(record_id: int, **overrides) -> dict:
    base = {
        "record_id": record_id,
        "timestamp": _recent_ts(0),
        "channel": "Application",
        "provider": "TestProvider",
        "event_id": 1000,
        "level": 2,
        "level_name": "Error",
        "message": f"Test event {record_id}",
    }
    base.update(overrides)
    return base


def test_insert_and_retrieve(temp_db):
    assert insert_events([_event(1), _event(2)]) == 2
    rows = get_recent_events(limit=10)
    assert len(rows) == 2


def test_dedup_same_channel_record(temp_db):
    evt = _event(1)
    assert insert_events([evt]) == 1
    assert insert_events([evt]) == 0  # duplicate ignored


def test_dedup_allows_same_id_different_channel(temp_db):
    e1 = _event(1, channel="Application")
    e2 = _event(1, channel="System")
    assert insert_events([e1, e2]) == 2


def test_counts_by_level(temp_db):
    insert_events([
        _event(1, level=2),
        _event(2, level=2),
        _event(3, level=3, level_name="Warning"),
        _event(4, level=4, level_name="Information"),
    ])
    counts = get_event_counts()
    assert counts["total"] == 4
    assert counts["error"] == 2
    assert counts["warning"] == 1
    assert counts["information"] == 1


def test_search_by_event_id(temp_db):
    insert_events([
        _event(1, event_id=1000),
        _event(2, event_id=7036),
    ])
    rows = search_events(windows_event_id=1000, hours=24, limit=10)
    assert len(rows) == 1
    assert rows[0]["event_id"] == 1000


def test_search_by_channel(temp_db):
    insert_events([
        _event(1, channel="Application"),
        _event(2, channel="System"),
    ])
    rows = search_events(channel="System", hours=24, limit=10)
    assert len(rows) == 1
    assert rows[0]["channel"] == "System"


def test_source_isolation(temp_db):
    insert_events([_event(1)], source="live")
    insert_events([_event(2)], source="demo")
    assert len(get_recent_events(limit=10, source="live")) == 1
    assert len(get_recent_events(limit=10, source="demo")) == 1


def test_lookup_by_channel_record(temp_db):
    insert_events([_event(42, channel="System")])
    row = get_event_by_channel_record("System", 42)
    assert row is not None
    assert row["record_id"] == 42