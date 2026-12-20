"""LogPilot AI orchestrator — the "agentic brain".

Public entry points:
  - investigate_event(channel, record_id)       → structured analysis of one event
  - investigate_question(question)              → tool-planned analysis for a Q
  - verify_incident(incident_id, since=None)    → recurrence check (no AI)

Bounded design:
  - investigate_event:    1 Gemini call (deterministic retrieval first)
  - investigate_question: 2 Gemini calls (planner + analyst)
  - All tool calls validated against a whitelist — no arbitrary execution.
  - Graceful failure: returns dict with "error" key on any failure, never raises.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional

from agents.gemini_client import generate_json
from agents.prompts import (
    ANALYSIS_SYSTEM,
    TOOL_PLANNER_SYSTEM,
    build_event_analysis_prompt,
    build_question_analysis_prompt,
)
from tools.event_tools import (
    get_event,
    get_recent_events,
    get_related_events,
    search_events,
)
from tools.incident_tools import (
    get_previous_incidents,
    save_incident,
    verify_incident as _verify_incident,
)
from tools.system_tools import get_system_info, get_system_metrics

log = logging.getLogger("logpilot.orchestrator")


# ---------------------------------------------------------------------------
# Tool dispatch (whitelist — the ONLY tools the agent may invoke)
# ---------------------------------------------------------------------------

_TOOL_DISPATCH: dict[str, Any] = {
    "get_recent_events": get_recent_events,
    "search_events": search_events,
    "get_related_events": get_related_events,
    "get_event": get_event,
    "get_system_metrics": get_system_metrics,
    "get_system_info": get_system_info,
    "get_previous_incidents": get_previous_incidents,
}


def _execute_tool(tool: str, args: dict) -> Any:
    """Execute a whitelisted tool. Returns result or {'error': '...'}."""
    fn = _TOOL_DISPATCH.get(tool)
    if fn is None:
        return {"error": f"Unknown tool: {tool}"}
    if not isinstance(args, dict):
        args = {}
    try:
        return fn(**args)
    except TypeError as exc:
        return {"error": f"Invalid arguments for {tool}: {exc}"}
    except Exception as exc:  # noqa: BLE001
        log.exception("Tool %s failed", tool)
        return {"error": f"Tool {tool} failed: {exc}"}


# ---------------------------------------------------------------------------
# Public: investigate a specific event
# ---------------------------------------------------------------------------

def investigate_event(
    channel: str,
    record_id: int,
    *,
    save: bool = True,
    user_question: Optional[str] = None,
) -> dict:
    """Full 4-role investigation of a specific Windows event.

    Retrieval is deterministic (Python decides what to fetch), then ONE Gemini
    call produces all 4 role outputs. Incident is saved by default.

    Returns a dict containing:
      - incident_id  (if saved)
      - analysis     (the 4-role JSON from Gemini)
      - target       (the event that was investigated)
      - meta         (retrieval stats)
    or {"error": "..."} on failure.
    """
    target = get_event(channel, record_id)
    if not target:
        return {"error": f"Event not found: channel={channel}, record_id={record_id}"}

    try:
        related = get_related_events(
            channel=channel, record_id=record_id, window_minutes=10, limit=30
        )
        similar = search_events(
            windows_event_id=target["windows_event_id"],
            channel=channel,
            hours=24,
            limit=1000,
        )
        # Similar to the target may include the target itself — fine for count,
        # but the samples should exclude it.
        similar_samples = [
            s for s in similar if s["row_id"] != target["row_id"]
        ][:10]
        metrics = get_system_metrics()
        past_incidents = get_previous_incidents(limit=5)

        prompt = build_event_analysis_prompt(
            target=target,
            related=related,
            similar_count_24h=len(similar),
            similar_samples=similar_samples,
            metrics=metrics,
            past_incidents=past_incidents,
            user_question=user_question,
        )
        full_prompt = ANALYSIS_SYSTEM + "\n\n---\n\n" + prompt

        analysis = generate_json(full_prompt, temperature=0.15, max_tokens=1500)
        if analysis is None:
            return {"error": "AI analysis failed (see server logs for details)"}

        incident_id = None
        if save:
            try:
                incident_id = _save_from_analysis(target, analysis)
            except Exception as exc:  # noqa: BLE001
                log.exception("Failed to save incident")
                return {
                    "error": f"Analysis succeeded but saving failed: {exc}",
                    "analysis": analysis,
                }

        return {
            "incident_id": incident_id,
            "target": target,
            "analysis": analysis,
            "meta": {
                "related_count": len(related),
                "similar_count_24h": len(similar),
                "saved": incident_id is not None,
            },
        }
    except Exception as exc:  # noqa: BLE001
        log.exception("investigate_event failed")
        return {"error": str(exc)}


# ---------------------------------------------------------------------------
# Public: investigate a natural language question (agentic tool selection)
# ---------------------------------------------------------------------------

def investigate_question(question: str, *, max_tool_calls: int = 4) -> dict:
    """Answer a user question by (1) planning tools, (2) executing, (3) analyzing.

    2 Gemini calls (planner + analyst). Use for chatbot UX (Phase 7).
    """
    if not question or not question.strip():
        return {"error": "Empty question"}

    # --- Stage 1: planner ---
    planner_prompt = (
        TOOL_PLANNER_SYSTEM
        + "\n\n---\n\n## USER QUESTION\n"
        + question
    )
    plan = generate_json(planner_prompt, temperature=0.1, max_tokens=600)
    # AFTER:
    if not plan or "tool_calls" not in plan:
        return {
            "error": (
                "Tool planner failed — the AI did not return valid JSON. "
                "Truncation is auto-retried; check server logs if this persists."
            )
        }

    tool_calls = plan.get("tool_calls") or []
    if not isinstance(tool_calls, list):
        return {"error": "Planner returned malformed tool_calls"}
    if len(tool_calls) > max_tool_calls:
        tool_calls = tool_calls[:max_tool_calls]

    # --- Stage 2: execute tools in Python (whitelisted) ---
    tool_results: dict[str, Any] = {}
    for i, tc in enumerate(tool_calls):
        if not isinstance(tc, dict):
            continue
        name = tc.get("tool")
        args = tc.get("args") or {}
        if not isinstance(name, str):
            continue
        result = _execute_tool(name, args if isinstance(args, dict) else {})
        key = f"{name}_{i}" if name in tool_results else name
        tool_results[key] = result

    # --- Stage 3: analysis ---
    metrics = get_system_metrics()
    analysis_prompt = build_question_analysis_prompt(
        question=question,
        tool_results=tool_results,
        metrics=metrics,
    )
    full_prompt = ANALYSIS_SYSTEM + "\n\n---\n\n" + analysis_prompt

    analysis = generate_json(full_prompt, temperature=0.2, max_tokens=3000)
    if analysis is None:
        return {"error": "AI analysis failed"}

    return {
        "question": question,
        "reasoning": plan.get("reasoning"),
        "tools_used": [tc.get("tool") for tc in tool_calls if isinstance(tc, dict)],
        "tool_results_summary": {
            k: (len(v) if isinstance(v, list) else "dict")
            for k, v in tool_results.items()
        },
        "analysis": analysis,
    }


# ---------------------------------------------------------------------------
# Public: verify an incident (no AI — pure Python)
# ---------------------------------------------------------------------------

def verify_incident(incident_id: str, since: Optional[str] = None) -> dict:
    """Check if the incident's events have recurred. No AI involved.

    Delegates to tools.incident_tools.verify_incident for the actual DB search.
    """
    return _verify_incident(incident_id=incident_id, since=since)


# ---------------------------------------------------------------------------
# Internal: convert analysis → incident record
# ---------------------------------------------------------------------------

def _save_from_analysis(target: dict, analysis: dict) -> str:
    """Persist an analysis as an incident. Returns incident_id."""
    title = (
        analysis.get("summary")
        or f"{target.get('provider', 'Unknown')} event {target.get('windows_event_id')}"
    )
    severity = (
        analysis.get("severity_assessment")
        or (target.get("level_name") or "unknown").lower()
    )

    rc = (analysis.get("root_cause_investigation") or {}).get("primary_hypothesis") or {}
    root_cause_text = rc.get("cause") or "Unknown"
    confidence = rc.get("confidence") or "unknown"
    root_cause = f"{root_cause_text} (confidence: {confidence})"

    # Flatten + dedupe evidence from event_analysis and primary_hypothesis
    seen_ids: set = set()
    evidence: list[dict] = []

    def _add_evidence(items: list) -> None:
        for e in (items or []):
            if not isinstance(e, dict):
                continue
            rid = e.get("row_id")
            if rid is None or rid in seen_ids:
                continue
            seen_ids.add(rid)
            evidence.append(
                {
                    "row_id": rid,
                    "channel": e.get("channel"),
                    "event_id": e.get("event_id"),
                    "reason": e.get("reason"),
                }
            )

    _add_evidence((analysis.get("event_analysis") or {}).get("evidence", []))
    _add_evidence(rc.get("evidence", []))

    recommendations = (
        (analysis.get("solution_recommendations") or {}).get("actions", []) or []
    )

    return save_incident(
        title=title,
        severity=severity,
        root_cause=root_cause,
        evidence=evidence,
        recommendation=recommendations,
        status="open",
        source=target.get("source", "live"),
    )