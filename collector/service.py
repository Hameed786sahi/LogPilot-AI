"""Background collector service — singleton thread that polls Windows Event Logs.

Design:
- One global instance, guarded by a lock.
- Daemon thread; dies with the process (safe for Streamlit).
- Thread-safe status snapshot for the dashboard.
- Only read-only operations; delegates to powershell_collector.collect_once.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Optional

from config import POLL_INTERVAL_SECONDS

log = logging.getLogger("logpilot.service")


@dataclass
class CollectorStatus:
    running: bool = False
    last_poll_at: Optional[str] = None      # ISO-8601 UTC
    last_success_at: Optional[str] = None
    last_error: Optional[str] = None
    last_fetched: int = 0
    last_inserted: int = 0
    total_polls: int = 0
    total_successes: int = 0
    total_events_inserted: int = 0
    consecutive_failures: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


class CollectorService:
    """Singleton background thread collecting Windows events."""

    def __init__(self, interval: int = POLL_INTERVAL_SECONDS):
        self._interval = max(1, int(interval))
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._status = CollectorStatus()
        self._started_at: Optional[str] = None

    # -- Public API ---------------------------------------------------------

    def start(self) -> None:
        """Start the background thread. Idempotent."""
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._status = CollectorStatus(running=True)
            self._started_at = _now_iso()
            self._thread = threading.Thread(
                target=self._run, name="logpilot-collector", daemon=True
            )
            self._thread.start()
            log.info("Collector service started (interval=%ss).", self._interval)

    def stop(self, timeout: float = 5.0) -> None:
        """Signal the thread to stop and wait briefly. Idempotent."""
        with self._lock:
            if not self._thread:
                return
            self._stop_event.set()
            self._status.running = False
            thread = self._thread
            self._thread = None
        if thread.is_alive():
            thread.join(timeout=timeout)
        log.info("Collector service stopped.")

    def status(self) -> CollectorStatus:
        """Thread-safe snapshot of current status."""
        with self._lock:
            return CollectorStatus(**asdict(self._status))

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # -- Internal -----------------------------------------------------------

    def _run(self) -> None:
        """Main loop. Runs until stop_event is set."""
        from collector.powershell_collector import collect_once

        while not self._stop_event.is_set():
            cycle_start = time.perf_counter()
            try:
                fetched, inserted = collect_once()
                self._on_success(fetched, inserted)
            except Exception as exc:  # noqa: BLE001
                self._on_failure(f"Cycle failed: {exc}")

            elapsed = time.perf_counter() - cycle_start
            sleep_for = max(0.0, self._interval - elapsed)
            self._stop_event.wait(timeout=sleep_for)

        log.info("Collector loop exited.")

    def _on_success(self, fetched: int, inserted: int) -> None:
        with self._lock:
            now = _now_iso()
            self._status.last_poll_at = now
            self._status.last_success_at = now
            self._status.last_fetched = fetched
            self._status.last_inserted = inserted
            self._status.total_polls += 1
            self._status.total_successes += 1
            self._status.total_events_inserted += inserted
            self._status.consecutive_failures = 0
            self._status.last_error = None

    def _on_failure(self, error: str) -> None:
        with self._lock:
            now = _now_iso()
            self._status.last_poll_at = now
            self._status.total_polls += 1
            self._status.consecutive_failures += 1
            self._status.last_error = error
        log.error("Collector error: %s", error)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- Module-level singleton ------------------------------------------------

_service: Optional[CollectorService] = None
_service_lock = threading.Lock()


def get_service() -> CollectorService:
    """Return the global CollectorService, creating it on first call."""
    global _service
    with _service_lock:
        if _service is None:
            _service = CollectorService()
        return _service