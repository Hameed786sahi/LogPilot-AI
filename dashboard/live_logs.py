"""Live System Logs — filterable browser for collected Windows events.

Supports both 'live' and 'demo' data sources via a source selector.
"""
from __future__ import annotations

import streamlit as st

from dashboard.theme import COLORS, LEVEL_COLORS
from dashboard.utils import format_timestamp
from database.db import search_events


def render() -> None:
    st.header("📋 Live System Logs")
    st.caption("Browse, filter, and inspect Windows event logs collected in real time.")

    # --- Source selector (Live vs Demo) ---
    source_labels = ["Live (real Windows events)", "Demo (synthetic samples)"]
    source_choice = st.radio(
        "Data source",
        source_labels,
        horizontal=True,
        key="logs_source",
        help="Demo events are synthetic samples for testing. "
             "Never mixed with live data.",
    )
    source = "demo" if source_choice.startswith("Demo") else "live"

    if source == "demo":
        st.info(
            "🧪 **Demo Mode active** — showing synthetic sample events. "
            "Load or clear demo data from **Settings**."
        )

    st.divider()

    with st.expander("🔍 Filters", expanded=True):
        col1, col2, col3 = st.columns(3)
        with col1:
            channel = st.selectbox(
                "Channel", ["All", "Application", "System"],
                key="logs_channel",
            )
        with col2:
            level_map = {
                "All": None, "Critical": 1, "Error": 2,
                "Warning": 3, "Information": 4,
            }
            level_choice = st.selectbox(
                "Level", list(level_map.keys()), key="logs_level"
            )
        with col3:
            hours = st.selectbox(
                "Time window", [1, 6, 24, 72, 168], index=2,
                format_func=lambda h: f"last {h}h" if h < 24 else f"last {h // 24}d",
                key="logs_hours",
            )

        col4, col5, col6 = st.columns([3, 1, 1])
        with col4:
            query = st.text_input(
                "Search message or provider", key="logs_query",
                placeholder="e.g. crash, service, Application Error",
            )
        with col5:
            event_id_str = st.text_input(
                "Event ID", key="logs_event_id",
                placeholder="e.g. 1000",
            )
        with col6:
            limit = st.number_input(
                "Max rows", min_value=10, max_value=1000, value=100, step=10,
                key="logs_limit",
            )

    event_id = None
    if event_id_str.strip():
        try:
            event_id = int(event_id_str.strip())
        except ValueError:
            st.warning("Event ID must be a number. Ignoring filter.")

    filters = {
        "query": query.strip(),
        "windows_event_id": event_id,
        "level": level_map[level_choice],
        "channel": None if channel == "All" else channel,
        "hours": int(hours),
        "limit": int(limit),
        "source": source,
    }

    col_a, col_b = st.columns([4, 1])
    with col_b:
        if st.button("🔄 Refresh", width="stretch", key="logs_refresh"):
            st.rerun()

    events = search_events(**filters)
    if not events:
        st.info(
            "No events match the current filters. "
            + (
                "Try loading demo data from **Settings**."
                if source == "demo"
                else "Try widening the time window or clearing the search."
            )
        )
        return

    st.caption(f"Showing **{len(events)}** event(s) from `{source}` source")

    rows = [
        {
            "Time (UTC)": format_timestamp(e["timestamp"]),
            "Channel": e["channel"],
            "Event ID": e["event_id"],
            "Level": e["level_name"],
            "Provider": e["provider"],
            "Message": (
                (e["message"] or "").splitlines()[0][:100]
                if e["message"] else ""
            ),
        }
        for e in events
    ]
    st.dataframe(rows, width="stretch", hide_index=True)

    st.divider()
    st.subheader("🔎 Inspect Event")
    options = {
        f"[{e['channel']}] Event {e['event_id']} · "
        f"{format_timestamp(e['timestamp'])} · {e['provider']}": e
        for e in events
    }
    selected_label = st.selectbox(
        "Select an event to view full details",
        list(options.keys()),
        key="logs_inspect_select",
    )
    if selected_label:
        _render_detail(options[selected_label])


def _render_detail(e: dict) -> None:
    level_color = LEVEL_COLORS.get(e["level_name"], COLORS["text_muted"])
    st.markdown(
        f"<div style='border-left: 4px solid {level_color}; padding-left: 12px;'>"
        f"<strong>{e['level_name']}</strong> · {e['provider']} · "
        f"Event ID <code>{e['event_id']}</code> · "
        f"<em>source: {e['source']}</em></div>",
        unsafe_allow_html=True,
    )
    c1, c2, c3 = st.columns(3)
    c1.metric("Channel", e["channel"])
    c2.metric("Record ID", e["record_id"])
    c3.metric("Row ID", e["id"])
    st.caption(f"Timestamp (UTC): {e['timestamp']}")
    st.markdown("**Full message:**")
    msg = e["message"] or "(no message text)"
    st.code(msg, language="text")