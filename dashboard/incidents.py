"""Incident & Diagnostics — review saved investigations and verify fixes."""
from __future__ import annotations

import streamlit as st

from dashboard.utils import format_timestamp, time_ago
from tools.incident_tools import (
    get_incident,
    get_previous_incidents,
    update_incident_status,
    verify_incident,
)


SEVERITY_ICON = {
    "critical": "🔴", "error": "🟠", "warning": "🟡",
    "information": "🔵", "unknown": "⚪",
}


def render() -> None:
    st.header("🚨 Incident & Diagnostics")
    st.caption(
        "Saved investigations from the AI agents. Mark fixes attempted, "
        "then verify whether the issue recurs."
    )

    incidents = get_previous_incidents(limit=50)
    if not incidents:
        st.info(
            "No incidents yet.\n\n"
            "Run an investigation via the **AI Assistant** or:\n\n"
            "```powershell\n"
            "python -m tests.test_agents --latest\n"
            "```\n\n"
            "That creates the first incident entry."
        )
        return

    status_counts: dict[str, int] = {}
    for inc in incidents:
        s = inc.get("status") or "open"
        status_counts[s] = status_counts.get(s, 0) + 1

    cols = st.columns(len(status_counts) if status_counts else 1)
    for i, (status, count) in enumerate(sorted(status_counts.items())):
        with cols[i % len(cols)]:
            st.metric(status.title(), count)

    st.divider()

    status_filter = st.selectbox(
        "Filter by status",
        ["All"] + sorted(status_counts.keys()),
        key="inc_filter_status",
    )
    if status_filter != "All":
        incidents = [i for i in incidents if i.get("status") == status_filter]

    if not incidents:
        st.info("No incidents match the selected filter.")
        return

    for inc in incidents:
        _render_incident(inc)


def _render_incident(inc: dict) -> None:
    inc_id = inc["incident_id"]
    sev = (inc.get("severity") or "unknown").lower()
    icon = SEVERITY_ICON.get(sev, "⚪")
    status = inc.get("status") or "open"
    status_badge = {
        "open": "🟢 open",
        "investigating": "🔵 investigating",
        "attempted": "🟡 attempted",
        "resolved": "✅ resolved",
        "monitoring": "👀 monitoring",
    }.get(status, status)

    with st.container(border=True):
        c1, c2 = st.columns([4, 1])
        with c1:
            st.markdown(f"### {icon} {inc['title']}")
            st.caption(
                f"`{inc_id}` · {status_badge} · "
                f"created {time_ago(inc.get('created_at'))} · "
                f"updated {time_ago(inc.get('updated_at'))}"
            )
        with c2:
            st.metric("Severity", sev.capitalize())

        if inc.get("root_cause"):
            st.markdown("**Root cause:**")
            st.write(inc["root_cause"])

        evidence = inc.get("evidence") or []
        if evidence:
            with st.expander(f"📋 Evidence ({len(evidence)} item(s))", expanded=False):
                for e in evidence[:20]:
                    if isinstance(e, dict):
                        st.caption(
                            f"`row_id={e.get('row_id')}` · "
                            f"{e.get('channel', '?')} · "
                            f"event {e.get('event_id', '?')} — "
                            f"{e.get('reason', '')}"
                        )

        recommendation = inc.get("recommendation") or []
        if recommendation:
            with st.expander(
                f"🛠️ Recommendations ({len(recommendation)})", expanded=True
            ):
                for a in recommendation:
                    if not isinstance(a, dict):
                        continue
                    risk = (a.get("risk") or "low").lower()
                    risk_icon = {"low": "🟢", "medium": "🟡", "high": "🔴"}.get(risk, "⚪")
                    st.markdown(
                        f"**{a.get('priority', '?')}. {a.get('title', '')}** "
                        f"· {risk_icon} {risk}"
                    )
                    for i, step in enumerate(a.get("steps") or [], start=1):
                        st.write(f"    {i}. {step}")
                    if a.get("why"):
                        st.caption(f"💡 Why: {a['why']}")
                    if a.get("expected_outcome"):
                        st.caption(f"✨ Expected: {a['expected_outcome']}")
                    if a.get("requires_admin"):
                        st.caption("🛡️ Requires administrator privileges")
                    st.markdown("")

        st.divider()
        _render_actions(inc)

        verify_key = f"verify_result_{inc_id}"
        if verify_key in st.session_state:
            _render_verify_result(st.session_state[verify_key])


def _render_actions(inc: dict) -> None:
    inc_id = inc["incident_id"]
    status = inc.get("status") or "open"

    c1, c2, c3, c4 = st.columns(4)

    with c1:
        if status not in ("attempted", "resolved"):
            if st.button(
                "✏️ Mark fix attempted", key=f"attempt_{inc_id}", width="stretch"
            ):
                update_incident_status(inc_id, "attempted")
                st.success("Marked as attempted. You can now verify recurrence.")
                st.rerun()

    with c2:
        if st.button(
            "🔍 Verify recurrence", key=f"verify_{inc_id}", width="stretch"
        ):
            since = (
                inc["updated_at"]
                if status in ("attempted", "resolved", "monitoring")
                else inc["created_at"]
            )
            with st.spinner("Checking for recurrence…"):
                result = verify_incident(inc_id, since=since)
            st.session_state[f"verify_result_{inc_id}"] = result
            st.rerun()

    with c3:
        if status != "resolved":
            if st.button(
                "✅ Mark resolved", key=f"resolve_{inc_id}", width="stretch"
            ):
                update_incident_status(inc_id, "resolved")
                st.success("Marked as resolved.")
                st.rerun()

    with c4:
        if status == "resolved":
            if st.button(
                "↩️ Re-open", key=f"reopen_{inc_id}", width="stretch"
            ):
                update_incident_status(inc_id, "open")
                st.info("Incident re-opened.")
                st.rerun()


def _render_verify_result(result: dict) -> None:
    if "error" in result:
        st.error(f"❌ {result['error']}")
        return

    recurrence = result.get("observed_recurrence", False)
    window = result.get("observation_window_seconds", 0)
    patterns = result.get("patterns_checked", 0)
    matched = result.get("matched_events") or []

    if recurrence:
        st.warning(
            f"⚠️ **Recurrence observed** — {len(matched)} matching event(s) "
            f"found in the last {window // 60} minute(s) "
            f"(across {patterns} pattern(s) checked)."
        )
    else:
        st.success(
            f"✅ **No recurrence observed** in the last {window // 60} minute(s) "
            f"({patterns} pattern(s) checked)."
        )

    if matched:
        with st.expander(f"View {len(matched)} matched event(s)", expanded=False):
            for e in matched:
                st.caption(
                    f"`row_id={e.get('id')}` · "
                    f"[{e.get('channel')}] event {e.get('event_id')} · "
                    f"{e.get('level_name')} · "
                    f"{format_timestamp(e.get('timestamp', ''))}"
                )

    caveats = result.get("caveats")
    if caveats:
        st.info(caveats)