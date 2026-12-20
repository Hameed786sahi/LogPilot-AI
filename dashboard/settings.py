"""Settings — configuration, manual controls, and demo data management."""
from __future__ import annotations

import shutil
from pathlib import Path

import streamlit as st

from dashboard.utils import time_ago


def render() -> None:
    st.header("⚙️ Settings")
    st.caption("Configuration overview and manual controls.")

    # --- AI Configuration ---
    st.subheader("🤖 AI Configuration")
    try:
        from agents.gemini_client import has_api_key, ping
        from config import GEMINI_MODEL

        c1, c2 = st.columns(2)
        with c1:
            st.metric("Model", GEMINI_MODEL)
        with c2:
            if has_api_key():
                st.success("✅ API key configured")
            else:
                st.error("❌ API key missing or invalid")

        if st.button("🔌 Test Gemini connection"):
            with st.spinner("Pinging Gemini…"):
                ok, msg = ping()
            if ok:
                st.success(f"✅ {msg}")
            else:
                st.error(f"❌ {msg}")
    except Exception as exc:
        st.error(f"AI configuration error: {exc}")

    st.divider()

    # --- Collector ---
    st.subheader("📡 Collector")
    try:
        from collector.service import get_service
        from config import (
            COLLECT_CHANNELS,
            COLLECT_LOOKBACK_MINUTES,
            POLL_INTERVAL_SECONDS,
        )

        c1, c2, c3 = st.columns(3)
        c1.metric("Poll interval", f"{POLL_INTERVAL_SECONDS}s")
        c2.metric("Channels", ", ".join(COLLECT_CHANNELS))
        c3.metric("Lookback", f"{COLLECT_LOOKBACK_MINUTES} min")

        svc = get_service()
        status = svc.status()
        if status.running:
            st.success(
                f"🟢 Running · last poll {time_ago(status.last_poll_at)} · "
                f"{status.total_successes}/{status.total_polls} cycles OK"
            )
        else:
            st.warning("🔴 Not running")

        if st.button("▶️ Trigger one manual collection"):
            with st.spinner("Collecting events…"):
                try:
                    from collector.powershell_collector import collect_once

                    fetched, inserted = collect_once()
                    st.success(
                        f"✅ Fetched {fetched} event(s), inserted {inserted} new"
                    )
                except Exception as exc:
                    st.error(f"❌ Failed: {exc}")
    except Exception as exc:
        st.error(f"Collector configuration error: {exc}")

    st.divider()

    # --- Demo Data ---
    st.subheader("🧪 Demo Mode")
    st.caption(
        "Load synthetic sample events to test and demo the app. "
        "Demo events are clearly separated from live data (source='demo')."
    )
    try:
        from demo.sample_events import (
            clear_demo_data,
            get_demo_count,
            seed_demo_data,
        )

        count = get_demo_count()
        if count > 0:
            st.success(f"🎬 **{count}** demo events currently loaded.")
        else:
            st.info("No demo events loaded.")

        col1, col2 = st.columns(2)
        with col1:
            if st.button("🎬 Load demo data", width="stretch", key="seed_demo"):
                with st.spinner("Seeding demo events…"):
                    n = seed_demo_data()
                if n > 0:
                    st.success(
                        f"✅ Loaded **{n}** demo events. "
                        "Go to **Live System Logs** and switch source to "
                        "**Demo** to view them."
                    )
                else:
                    st.info("Demo data already loaded (no new events added).")
                st.rerun()
        with col2:
            if st.button(
                "🗑️ Clear demo data", width="stretch",
                key="clear_demo", disabled=(count == 0),
            ):
                with st.spinner("Removing demo events…"):
                    n = clear_demo_data()
                st.success(f"✅ Removed {n} demo events.")
                st.rerun()
    except Exception as exc:
        st.error(f"Demo data error: {exc}")

    st.divider()

    # --- AI Response Cache ---
    st.subheader("💾 AI Response Cache")
    cache_dir = Path("data/ai_cache")
    if cache_dir.exists():
        files = list(cache_dir.glob("*.json"))
        total_size = sum(f.stat().st_size for f in files)
        st.caption(
            f"{len(files)} cached response(s) · {total_size / 1024:.1f} KB"
        )
        if st.button("🗑️ Clear AI cache"):
            try:
                shutil.rmtree(cache_dir)
                st.success(f"Cleared {len(files)} cached response(s).")
                st.rerun()
            except Exception as exc:
                st.error(f"Failed: {exc}")
    else:
        st.caption("Cache is empty (no Gemini calls made yet).")

    st.divider()

    # --- Database ---
    st.subheader("🗄️ Database")
    try:
        from config import DB_PATH
        from database.db import get_db_stats

        stats = get_db_stats()
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total events", f"{stats['events_total']:,}")
        c2.metric(
            "Live / Demo",
            f"{stats['events_live']:,} / {stats['events_demo']:,}",
        )
        c3.metric("Incidents", stats["incidents"])
        c4.metric("Conversations", stats["distinct_conversations"])

        if DB_PATH.exists():
            size_mb = DB_PATH.stat().st_size / (1024 * 1024)
            st.caption(f"DB file: `{DB_PATH}` · {size_mb:.2f} MB")
    except Exception as exc:
        st.error(f"DB stats error: {exc}")

    st.divider()
    st.caption("LogPilot AI · Phase 9 · MVP complete")