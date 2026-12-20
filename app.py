"""LogPilot AI — Streamlit entry point.

- Bootstraps DB + collector singleton (once per server instance).
- Injects dark theme.
- Renders the sidebar navigation.
- Routes to the selected page module.
"""
from __future__ import annotations

import streamlit as st
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
st.set_page_config(
    page_title="LogPilot AI",
    page_icon="🛰️",
    layout="wide",
    initial_sidebar_state="expanded",
)

from collector.service import get_service
from dashboard.theme import inject_css
from dashboard.utils import time_ago


@st.cache_resource
def _bootstrap() -> bool:
    """Run once per Streamlit server instance: init DB, start collector, prime psutil."""
    import psutil

    from database.db import init_db

    init_db()
    psutil.cpu_percent(interval=None)  # prime CPU sampler
    svc = get_service()
    svc.start()
    return True


def main() -> None:
    inject_css(st)
    _bootstrap()

    with st.sidebar:
        st.markdown("## 🛰️ LogPilot AI")
        st.caption("Understand Your Computer. Detect Problems. Find Solutions.")
        st.divider()
        page = st.radio(
            "Navigation",
            options=[
                "Overview",
                "Live System Logs",
                "Incident & Diagnostics",
                "AI Assistant",
                "System Health",
                "Settings",
            ],
            label_visibility="collapsed",
        )
        st.divider()

        svc = get_service()
        status = svc.status()
        if status.running:
            st.caption(f"🟢 Collector active · {time_ago(status.last_poll_at)}")
        else:
            st.caption("🔴 Collector stopped")

        st.caption("Phase 8 · MVP complete")

    if page == "Overview":
        from dashboard.overview import render
        render()
    elif page == "Live System Logs":
        from dashboard.live_logs import render
        render()
    elif page == "Incident & Diagnostics":
        from dashboard.incidents import render
        render()
    elif page == "AI Assistant":
        from dashboard.assistant import render
        render()
    elif page == "System Health":
        from dashboard.health import render
        render()
    elif page == "Settings":
        from dashboard.settings import render
        render()


if __name__ == "__main__":
    main()