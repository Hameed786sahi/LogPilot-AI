"""Agent-callable tools for reading system metrics (read-only via psutil)."""
from __future__ import annotations

from pathlib import Path

import psutil


def get_system_metrics() -> dict:
    """Return current CPU, RAM, disk and basic OS info.

    All values are floats/strings — JSON-safe for AI tool calls.
    """
    cpu = psutil.cpu_percent(interval=None)
    mem = psutil.virtual_memory()
    disk_path = Path.home().anchor or "/"
    disk = psutil.disk_usage(disk_path)

    return {
        "cpu_percent": round(cpu, 1),
        "cpu_count": psutil.cpu_count(logical=True),
        "ram_percent": round(mem.percent, 1),
        "ram_used_gb": round(mem.used / (1024 ** 3), 2),
        "ram_total_gb": round(mem.total / (1024 ** 3), 2),
        "disk_path": disk_path,
        "disk_percent": round(disk.percent, 1),
        "disk_used_gb": round(disk.used / (1024 ** 3), 2),
        "disk_total_gb": round(disk.total / (1024 ** 3), 2),
    }


def get_system_info() -> dict:
    """Basic, non-sensitive system information (OS, hostname)."""
    import platform

    return {
        "os": platform.system(),
        "os_release": platform.release(),
        "os_version": platform.version(),
        "hostname": platform.node(),
        "python_version": platform.python_version(),
    }