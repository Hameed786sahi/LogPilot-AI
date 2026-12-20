"""Unit tests for collector powershell parser helpers (no OS dependency)."""
from __future__ import annotations

from collector.powershell_collector import (
    RawEvent,
    _clean_message,
    _level_name,
    _parse_timestamp,
)


def test_parse_timestamp_valid():
    ts = _parse_timestamp("2026-12-20T10:30:45.123Z")
    assert "2026-12-20" in ts
    assert "+00:00" in ts or ts.endswith("Z")


def test_parse_timestamp_empty_returns_now():
    ts = _parse_timestamp("")
    assert "T" in ts


def test_parse_timestamp_invalid_falls_back():
    ts = _parse_timestamp("not a date")
    assert len(ts) > 0


def test_clean_message_short():
    assert _clean_message("short message") == "short message"


def test_clean_message_truncated():
    long = "x" * 10000
    result = _clean_message(long)
    assert len(result) <= 8100
    assert "truncated" in result


def test_clean_message_strips_whitespace():
    assert _clean_message("  hello  ") == "hello"


def test_level_name_known():
    assert _level_name(2, "Error") == "Error"
    assert _level_name(3, "Warning") == "Warning"
    assert _level_name(4, "Information") == "Information"


def test_level_name_unknown_falls_back():
    assert _level_name(99, "Custom") == "Custom"
    assert _level_name(99, "") == "Level 99"


def test_raw_event_to_row():
    evt = RawEvent(
        record_id=123,
        timestamp="2026-12-20T10:00:00.000+00:00",
        channel="Application",
        provider="Test",
        event_id=1000,
        level=2,
        level_name="Error",
        message="Test",
    )
    row = evt.to_row()
    assert row["record_id"] == 123
    assert row["event_id"] == 1000
    assert row["level"] == 2
    assert row["channel"] == "Application"