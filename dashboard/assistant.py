"""AI Assistant — chat-style interface to the orchestrator.

- One conversation per Streamlit session (conversation_id in session_state).
- Every turn persisted to ai_conversations.
- Renders the 4-role analysis as chat-friendly cards, not raw JSON.
- Graceful error UX: quota, no key, network failures shown inline.
"""
from __future__ import annotations

import json
import uuid
from config import GEMINI_MODEL
import streamlit as st

from agents.gemini_client import has_api_key
from agents.orchestrator import investigate_question
from config import ACTIVE_MODEL
from database.db import get_conversation_turns, save_conversation


# ---------------------------------------------------------------------------
# Page entry point
# ---------------------------------------------------------------------------

def render() -> None:
    st.header("🤖 AI Assistant")
    st.caption(
        "Ask about your Windows event logs in plain English. "
        "The assistant retrieves real events before answering — it will not invent data."
    )

    if not has_api_key():
        st.warning("⚠️ GEMINI_API_KEY is not configured.")
        st.info(
            "To enable the assistant:\n\n"
            "1. Get a free key from https://aistudio.google.com/apikey\n"
            "2. Add `GEMINI_API_KEY=AIza...` to your `.env` file\n"
            "3. Restart Streamlit (`Ctrl+C` then `streamlit run app.py`)"
        )
        return

    if "conversation_id" not in st.session_state:
        st.session_state.conversation_id = uuid.uuid4().hex[:12]
    conversation_id = st.session_state.conversation_id

    # Header row: metadata + new-conversation button
    col_meta, col_action = st.columns([4, 1])
    with col_meta:
        st.caption(
            f"Conversation `{conversation_id}` · model `{GEMINI_MODEL}`"
        )
    with col_action:
        if st.button("🔄 New chat", width="stretch"):
            st.session_state.conversation_id = uuid.uuid4().hex[:12]
            st.rerun()

    st.divider()

    # Render history from DB
    history = get_conversation_turns(conversation_id, limit=200)
    for turn in history:
        _render_turn(turn)

    if not history:
        st.info(
            "👋 Ask a question to begin. Examples:\n\n"
            "- `Why are there repeated errors?`\n"
            "- `Which applications are crashing?`\n"
            "- `Explain Event ID 1000`\n"
            "- `What should I investigate first?`"
        )

    # Chat input (always at bottom of page)
    user_message = st.chat_input("Ask about your logs…")
    if user_message:
        _handle_user_message(conversation_id, user_message)


# ---------------------------------------------------------------------------
# Turn handling
# ---------------------------------------------------------------------------

def _handle_user_message(conversation_id: str, user_message: str) -> None:
    """Process a new user message: call orchestrator, render, persist."""
    with st.chat_message("user"):
        st.write(user_message)

    with st.chat_message("assistant"):
        with st.spinner("Analyzing your logs…"):
            result = investigate_question(user_message)

        if "error" in result:
            st.error(f"⚠️ {result['error']}")
            st.caption(
                "If this is a quota error, wait ~60 seconds and retry. "
                "Free tier allows ~15 requests per minute."
            )
            save_conversation(
                conversation_id=conversation_id,
                user_message=user_message,
                agent_response=f"[ERROR] {result['error']}",
                tools_used=[],
            )
            return

        analysis = result.get("analysis") or {}
        tools_used = result.get("tools_used") or []

        _render_analysis(analysis, tools_used)

        save_conversation(
            conversation_id=conversation_id,
            user_message=user_message,
            agent_response=json.dumps(analysis, ensure_ascii=False),
            tools_used=tools_used,
        )


def _render_turn(turn: dict) -> None:
    """Render one persisted turn (from DB)."""
    with st.chat_message("user"):
        st.write(turn["user_message"])

    with st.chat_message("assistant"):
        raw = turn.get("agent_response") or ""
        if raw.startswith("[ERROR]"):
            st.error(f"⚠️ {raw[7:].strip()}")
            return
        try:
            analysis = json.loads(raw)
        except Exception:
            st.write(raw)
            return
        _render_analysis(analysis, turn.get("tools_used") or [])


# ---------------------------------------------------------------------------
# Analysis rendering (chat-friendly)
# ---------------------------------------------------------------------------

def _render_analysis(analysis: dict, tools_used: list[str]) -> None:
    """Render a 4-role analysis as chat cards + expanders."""
    if not analysis:
        st.info("No analysis returned.")
        return

    # --- 1. Summary line ---
    summary = (analysis.get("summary") or "").strip()
    severity = (analysis.get("severity_assessment") or "unknown").lower()
    severity_icon = {
        "critical": "🔴", "error": "🟠",
        "warning": "🟡", "information": "🔵",
    }.get(severity, "⚪")
    if summary:
        st.markdown(f"{severity_icon} **{summary}**")

    # --- 2. Tools used ---
    if tools_used:
        st.caption("🔍 Retrieved via: " + ", ".join(f"`{t}`" for t in tools_used))

    # --- 3. Pattern note ---
    pattern = analysis.get("pattern_detected") or {}
    if pattern.get("is_recurring"):
        st.caption(
            f"🔁 Recurring: {pattern.get('occurrence_count')} occurrences "
            f"in {pattern.get('observation_window', 'observation window')}"
        )

    # --- 4. Event Analysis expander ---
    ea = analysis.get("event_analysis") or {}
    if ea:
        with st.expander("📋 Event Analysis", expanded=False):
            if ea.get("what_happened"):
                st.markdown("**What happened:**")
                st.write(ea["what_happened"])
            if ea.get("technical_details"):
                st.markdown("**Technical details:**")
                st.write(ea["technical_details"])
            c1, c2 = st.columns(2)
            c1.metric("Component", ea.get("affected_component", "—") or "—")
            c2.metric("Category", ea.get("category", "—") or "—")
            ev = ea.get("evidence") or []
            if ev:
                st.markdown(f"**Evidence ({len(ev)} event(s) cited):**")
                for e in ev[:10]:
                    st.caption(
                        f"`row_id={e.get('row_id')}` · "
                        f"{e.get('channel', '?')} · "
                        f"event {e.get('event_id', '?')} — "
                        f"{e.get('reason', '')}"
                    )

    # --- 5. Root Cause expander ---
    rc = analysis.get("root_cause_investigation") or {}
    if rc:
        with st.expander("🔬 Root Cause Investigation", expanded=False):
            primary = rc.get("primary_hypothesis") or {}
            if primary.get("cause"):
                conf = primary.get("confidence", "unknown")
                verified = bool(primary.get("verified"))
                badge = "✅ verified" if verified else f"🎯 {conf} confidence"
                st.markdown(f"**Primary hypothesis** · _{badge}_")
                st.write(primary["cause"])
                pev = primary.get("evidence") or []
                if pev:
                    for e in pev[:5]:
                        st.caption(
                            f"  ↳ cites `row_id={e.get('row_id')}` "
                            f"({e.get('channel', '?')}:{e.get('event_id', '?')}) — "
                            f"{e.get('reason', '')}"
                        )
            alts = rc.get("alternative_hypotheses") or []
            if alts:
                st.markdown("**Alternative hypotheses:**")
                for alt in alts:
                    st.caption(
                        f"• {alt.get('cause', '?')} "
                        f"(confidence: {alt.get('confidence', '?')})"
                    )
            missing = rc.get("missing_information") or []
            if missing:
                st.markdown("**Could not determine from logs:**")
                for m in missing:
                    st.caption(f"• {m}")

    # --- 6. Solutions expander (expanded by default) ---
    sol = analysis.get("solution_recommendations") or {}
    actions = sol.get("actions") or []
    if actions:
        with st.expander(
            f"🛠️ Recommended Actions ({len(actions)})",
            expanded=True,
        ):
            for a in actions:
                risk = (a.get("risk") or "low").lower()
                risk_icon = {"low": "🟢", "medium": "🟡", "high": "🔴"}.get(risk, "⚪")
                st.markdown(
                    f"**{a.get('priority', '?')}. {a.get('title', '')}** "
                    f"· {risk_icon} risk: {risk}"
                )
                for i, step in enumerate(a.get("steps") or [], start=1):
                    st.write(f"    {i}. {step}")
                if a.get("why"):
                    st.caption(f"💡 Why: {a['why']}")
                if a.get("expected_outcome"):
                    st.caption(f"✨ Expected: {a['expected_outcome']}")
                if a.get("requires_admin"):
                    st.caption("🛡️ Requires administrator privileges")
                st.markdown("")  # spacer between actions
            avoid = sol.get("things_to_avoid") or []
            if avoid:
                st.markdown("**⚠️ Things to avoid:**")
                for x in avoid:
                    st.caption(f"• {x}")

    # --- 7. Verification plan expander ---
    vp = analysis.get("verification_plan") or {}
    if vp.get("how_to_verify") or vp.get("what_to_watch_for"):
        with st.expander("✅ How to Verify", expanded=False):
            if vp.get("how_to_verify"):
                st.markdown("**How:**")
                st.write(vp["how_to_verify"])
            if vp.get("what_to_watch_for"):
                st.markdown("**Watch for:**")
                st.write(vp["what_to_watch_for"])
            if vp.get("observation_window_minutes"):
                st.caption(
                    f"Suggested window: {vp['observation_window_minutes']} minutes"
                )
            if vp.get("caveats"):
                st.info(vp["caveats"])