"""Windows Event Log collector (Application + System channels).

Design:
- Uses Windows PowerShell 5.1 `Get-WinEvent` with a `StartTime` filter so each poll
  reads only the recent window instead of scanning the whole log.
- Script is passed via -EncodedCommand (base64 UTF-16LE) to avoid quoting issues.
- Output is JSON; both single-object and array responses are handled.
- `Get-WinEvent` throws "No events were found..." when the filter matches nothing;
  that specific case is treated as zero events, not an error.
- Only reads. Never writes, clears, or modifies the event log.

CLI:
    python -m collector.powershell_collector --once
    python -m collector.powershell_collector --watch --interval 5
"""
from __future__ import annotations

import argparse
import base64
import json
import logging
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Optional

from config import (
    COLLECT_LOOKBACK_MINUTES,
    COLLECT_MAX_EVENTS_PER_CHANNEL,
    DB_PATH,
    LEVEL_NAMES,
    MAX_MESSAGE_STORE_CHARS,
    POLL_INTERVAL_SECONDS,
    PS_TIMEOUT_SECONDS,
)

log = logging.getLogger("logpilot.collector")


# PowerShell template. Doubled braces are literal braces after .format().
PS_TEMPLATE = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'Continue'
$channels = @('Application','System')
$since = (Get-Date).AddMinutes(-{lookback})
$out = New-Object System.Collections.ArrayList
foreach ($ch in $channels) {{
    try {{
        $events = Get-WinEvent -FilterHashtable @{{LogName=$ch; StartTime=$since}} -ErrorAction Stop |
                  Sort-Object RecordId |
                  Select-Object -Last {max_events}
        foreach ($e in $events) {{
            $msg = $null
            try {{ $msg = $e.Message }} catch {{ $msg = $null }}
            $null = $out.Add([PSCustomObject]@{{
                record_id  = [int64]$e.RecordId
                timestamp  = $e.TimeCreated.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss.fffZ')
                channel    = [string]$e.LogName
                provider   = [string]$e.ProviderName
                event_id   = [int]$e.Id
                level      = [int]$e.Level
                level_name = [string]$e.LevelDisplayName
                message    = [string]$msg
            }})
        }}
    }} catch {{
        $null = $out.Add([PSCustomObject]@{{
            error = ('{{0}}: {{1}}' -f $ch, $_.Exception.Message)
        }})
    }}
}}
if ($out.Count -eq 0) {{ '[]' }}
else {{ ConvertTo-Json -InputObject @($out) -Depth 4 -Compress }}
"""


@dataclass(frozen=True)
class RawEvent:
    record_id: int
    timestamp: str      # ISO-8601 UTC
    channel: str
    provider: str
    event_id: int
    level: int
    level_name: str
    message: str

    def to_row(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# PowerShell invocation
# ---------------------------------------------------------------------------

def _encode_ps(script: str) -> str:
    """Encode a PowerShell script for -EncodedCommand (UTF-16LE base64)."""
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


def _run_powershell(script: str, timeout: int) -> Optional[str]:
    """Run a PowerShell script, return stdout or None on failure."""
    if sys.platform != "win32":
        log.error("LogPilot collector requires Windows (current platform: %s).", sys.platform)
        return None
    try:
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy", "Bypass",
                "-EncodedCommand", _encode_ps(script),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except FileNotFoundError:
        log.error("PowerShell executable not found on PATH.")
        return None
    except subprocess.TimeoutExpired:
        log.error("PowerShell event query timed out after %ss.", timeout)
        return None

    if proc.returncode != 0:
        log.error(
            "PowerShell exited with rc=%s: %s",
            proc.returncode,
            (proc.stderr or "").strip()[:500],
        )
    out = (proc.stdout or "").strip()
    return out or None


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

def _parse_timestamp(raw: str) -> str:
    """Normalize to UTC ISO-8601. Fall back to 'now' if unparseable."""
    s = (raw or "").strip()
    if not s:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds")
    except ValueError:
        log.warning("Unparseable timestamp %r; using current UTC time.", raw)
        return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_message(msg: str) -> str:
    m = (msg or "").strip()
    if len(m) > MAX_MESSAGE_STORE_CHARS:
        m = m[:MAX_MESSAGE_STORE_CHARS] + "\n...[truncated]"
    return m


def _level_name(level: int, provided: str) -> str:
    """Prefer the locale-independent numeric mapping; fall back to PS display name."""
    return LEVEL_NAMES.get(level) or provided or f"Level {level}"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def fetch_events(
    lookback_minutes: int = COLLECT_LOOKBACK_MINUTES,
    max_events: int = COLLECT_MAX_EVENTS_PER_CHANNEL,
) -> list[RawEvent]:
    """Fetch recent Application/System events. Returns [] on any failure."""
    script = PS_TEMPLATE.format(lookback=int(lookback_minutes), max_events=int(max_events))
    raw = _run_powershell(script, PS_TIMEOUT_SECONDS)
    if raw is None:
        return []

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        log.error("Could not parse PowerShell JSON output: %s", raw[:300])
        return []

    # ConvertTo-Json emits a single object when the array has one element.
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        log.error("Unexpected PowerShell payload type: %s", type(data).__name__)
        return []

    events: list[RawEvent] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        # Error entries from the PowerShell loop look like {"error": "..."}
        if "error" in item and "record_id" not in item:
            err = str(item["error"])
            if "No events were found" in err:
                log.debug("No events in window (%s).", err)
            else:
                log.warning("Collector warning: %s", err)
            continue

        try:
            record_id = int(item["record_id"])
            event_id = int(item["event_id"])
            level = int(item.get("level") or 0)
        except (KeyError, TypeError, ValueError):
            log.warning("Skipping malformed event record: %r", item)
            continue

        events.append(
            RawEvent(
                record_id=record_id,
                timestamp=_parse_timestamp(str(item.get("timestamp", ""))),
                channel=str(item.get("channel") or ""),
                provider=str(item.get("provider") or ""),
                event_id=event_id,
                level=level,
                level_name=_level_name(level, str(item.get("level_name") or "")),
                message=_clean_message(str(item.get("message") or "")),
            )
        )
    return events


def collect_once(source: str = "live") -> tuple[int, int]:
    """Fetch once and persist. Returns (fetched, newly_inserted)."""
    from database.db import insert_events  # local import keeps collector import-light

    events = fetch_events()
    inserted = insert_events([e.to_row() for e in events], source=source)
    return len(events), inserted


# ---------------------------------------------------------------------------
# CLI (also serves as the Phase 1 acceptance test)
# ---------------------------------------------------------------------------

def _main() -> int:
    ap = argparse.ArgumentParser(description="LogPilot AI Windows event collector")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="Fetch once and exit")
    mode.add_argument("--watch", action="store_true", help="Poll continuously")
    ap.add_argument("--interval", type=int, default=POLL_INTERVAL_SECONDS)
    ap.add_argument("--lookback", type=int, default=COLLECT_LOOKBACK_MINUTES)
    ap.add_argument("--max-events", type=int, default=COLLECT_MAX_EVENTS_PER_CHANNEL)
    ap.add_argument("--show", type=int, default=5, help="Rows to print after --once")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if not args.once and not args.watch:
        args.once = True

    from database.db import get_recent_events, init_db

    init_db()

    if args.once:
        t0 = time.perf_counter()
        fetched, inserted = collect_once()
        elapsed = time.perf_counter() - t0
        print(f"[LogPilot] Fetched {fetched} event(s) in {elapsed:.2f}s")
        print(f"[LogPilot] Inserted {inserted} new row(s) into {DB_PATH}")
        print("[LogPilot] Most recent events:")
        for row in get_recent_events(limit=args.show):
            ts = row["timestamp"]
            print(
                f"  - [{row['channel']}] id={row['event_id']} "
                f"level={row['level_name']} provider={row['provider']} at {ts}"
            )
        return 0

    print(f"[LogPilot] Watching Application/System logs every {args.interval}s. Ctrl+C to stop.")
    try:
        while True:
            try:
                fetched, inserted = collect_once()
                if fetched or inserted:
                    now = datetime.now().strftime("%H:%M:%S")
                    print(f"[{now}] fetched={fetched} inserted={inserted}")
            except Exception as exc:  # noqa: BLE001 — keep the loop alive
                log.exception("Collector cycle failed: %s", exc)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\n[LogPilot] Collector stopped.")
        return 0


if __name__ == "__main__":
    raise SystemExit(_main())