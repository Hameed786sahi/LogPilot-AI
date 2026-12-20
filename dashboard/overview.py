"""Overview page — KPIs, recent events, severity distribution, live metrics.

Auto-falls back to demo data when no live events are available
(e.g., on Streamlit Cloud where the Windows-only collector cannot run).
"""
from __future__ import annotations

from pathlib import Path

import plotly.graph_objects as go
import psutil
import streamlit as st

from collector.service import get_service
from config import POLL_INTERVAL_SECONDS
from dashboard.theme import COLORS, LEVEL_COLORS, plotly_layout
from dashboard.utils import format_timestamp, time_ago
from database.db import get_event_counts, get_recent_events


def _resolve_source() -> str:
    """Pick 'live' if live events exist, else 'demo' if demo exists, else 'live'."""
    live = get_event_counts(source="live")
    if live["total"] > 0:
        return "live"
    demo = get_event_counts(source="demo")
    if demo["total"] > 0:
        return "demo"
    return "live"


def render() -> None:
    st.header("📊 Overview")
    st.caption("Real-time summary of Windows system events and machine health.")
    _live_body()


@st.fragment(run_every=f"{POLL_INTERVAL_SECONDS}s")
def _live_body() -> None:
    """Auto-refreshing body. Re-runs every POLL_INTERVAL_SECONDS."""
    source = _resolve_source()

    if source == "demo":
        st.info(
            "🧪 **Demo Mode active** — showing **synthetic sample data**. "
            "The live collector requires Windows and is not available here. "
            "Load/clear demo data from **Settings**."
        )

    counts = get_event_counts(source=source)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Events", f"{counts['total']:,}")
    c2.metric("🔴 Critical",  f"{counts['critical']:,}")
    c3.metric("🟠 Errors",    f"{counts['error']:,}")
    c4.metric("🟡 Warnings",  f"{counts['warning']:,}")

    st.divider()

    left, right = st.columns([1.3, 1])
    with left:
        st.subheader("Severity Distribution")
        _render_severity_chart(counts)
    with right:
        st.subheader("Live System Health")
        _render_system_metrics()

    st.divider()

    st.subheader(f"Recent Events ({source})")
    _render_recent_events(source=source)


def _render_severity_chart(counts: dict) -> None:
    labels = ["Critical", "Error", "Warning", "Information"]
    values = [counts["critical"], counts["error"], counts["warning"], counts["information"]]
    colors = [LEVEL_COLORS[l] for l in labels]

    if sum(values) == 0:
        st.info(
            "No events collected yet. On Windows the collector runs automatically; "
            "on other platforms load **demo data** from Settings."
        )
        return

    fig = go.Figure(
        data=[go.Bar(
            x=labels, y=values,
            marker_color=colors,
            text=values, textposition="outside",
        )]
    )
    fig.update_layout(**plotly_layout("Events by Severity"))
    st.plotly_chart(fig, width="stretch")


def _render_system_metrics() -> None:
    cpu = psutil.cpu_percent(interval=None)
    mem = psutil.virtual_memory()
    disk_path = Path.home().anchor or "/"
    disk = psutil.disk_usage(disk_path)

    st.metric("CPU", f"{cpu:.1f}%")
    st.metric(
        "RAM", f"{mem.percent:.1f}%",
        delta=f"{mem.used / (1024**3):.1f} / {mem.total / (1024**3):.1f} GB",
        delta_color="off",
    )
    st.metric(
        f"Disk ({disk_path})", f"{disk.percent:.1f}%",
        delta=f"{disk.used / (1024**3):.1f} / {disk.total / (1024**3):.1f} GB",
        delta_color="off",
    )

    svc = get_service()
    status = svc.status()
    if status.running:
        st.success(f"Collector running · last poll {time_ago(status.last_poll_at)}")
    else:
        st.warning("Collector stopped (Windows-only; expected on cloud)")


def _render_recent_events(source: str = "live") -> None:
    events = get_recent_events(limit=20, source=source)
    if not events:
        st.info("No events yet.")
        return

    rows = [
        {
            "Time (UTC)": format_timestamp(e["timestamp"]),
            "Channel": e["channel"],
            "Event ID": e["event_id"],
            "Level": e["level_name"],
            "Provider": e["provider"],
            "Message": (e["message"] or "").splitlines()[0][:100] if e["message"] else "",
        }
        for e in events
    ]
    st.dataframe(rows, width="stretch", hide_index=True)