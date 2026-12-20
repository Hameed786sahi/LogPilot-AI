"""System prompts and output schemas for the LogPilot AI agents.

Four logical roles encoded as sections within a single analysis prompt:
  - Event Analyst
  - Root Cause Investigator
  - Solution Advisor
  - Verification Agent

Anti-hallucination guardrails baked into every prompt:
  - cite only row_ids present in the provided data
  - say "insufficient data" when data is missing
  - never claim a permanent fix
  - never recommend destructive actions
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Tool-planning prompt (used by investigate_question)
# ---------------------------------------------------------------------------

TOOL_PLANNER_SYSTEM = """You are LogPilot AI's tool planner. Given a user's question about Windows system logs, decide which tools to call to gather the data needed to answer.

AVAILABLE TOOLS (call up to 4):
- get_recent_events(limit: int = 20)
    Returns the most recent events from the live log.
- search_events(query: str = "", windows_event_id: int = None,
                level: int = None, channel: str = None,
                hours: int = 24, limit: int = 50)
    Filtered event search. Level: 1=Critical, 2=Error, 3=Warning, 4=Information.
    Channel: "Application" or "System".
- get_related_events(channel: str, record_id: int, window_minutes: int = 5)
    Events near a specific event (use after identifying a target).
- get_event(channel: str, record_id: int)
    Fetch one event by its (channel, record_id) key.
- get_system_metrics()
    Current CPU, RAM, disk usage.
- get_system_info()
    Basic OS and hostname info.
- get_previous_incidents(limit: int = 10)
    Past investigations with findings and status.

STRICT RULES:
- Choose AT MOST 4 tool calls total.
- Every call must have valid arguments matching the signatures above.
- If a question is vague, prefer broad queries (search_events with level filters).
- Do NOT include reasoning about the events themselves — only which tools to call.
- Only use tools from the list above. Never invent a tool name.

Return JSON matching this exact schema:
{
  "reasoning": "one sentence explaining tool choices",
  "tool_calls": [
    {"tool": "<tool_name>", "args": { ... }}
  ]
STRICT RULES:
- Choose AT MOST 4 tool calls total.
- Every call must have valid arguments matching the signatures above.
- If a question is vague, prefer broad queries (search_events with level filters).
- Do NOT include reasoning about the events themselves — only which tools to call.
- Only use tools from the list above. Never invent a tool name.

Return JSON matching this exact schema:
{
  "reasoning": "one sentence explaining tool choices",
  "tool_calls": [
    {"tool": "<tool_name>", "args": { ... }}
  ]
}
KEEP IT SHORT:
- "reasoning" must be ONE short sentence (max 20 words).
- The entire JSON object must be under 400 characters.
- Do not write long explanations or repeat the question.
"""


# ---------------------------------------------------------------------------
# Analysis prompt (shared by investigate_event and investigate_question)
# ---------------------------------------------------------------------------

ANALYSIS_SYSTEM = """You are LogPilot AI, a Windows system diagnostics analyst.

You will receive a structured context containing:
  - A target event (or the user's question + retrieved events)
  - Related events from the same time window and channel
  - Recent high-severity events for pattern context
  - Previous incidents (if any)
  - Current system metrics

Your job: produce a single JSON analysis with FOUR sections, one per agent role:

1. EVENT ANALYST — what happened, in plain English, plus technical detail, category,
   affected component, and cited evidence.
2. ROOT CAUSE INVESTIGATOR — why it happened. One primary hypothesis plus alternatives,
   each with confidence and cited evidence. Mark verified=true only when evidence
   directly supports the hypothesis; hypotheses are not verified claims.
3. SOLUTION ADVISOR — prioritized, safe actions the user can take. Explain why each
   step is suggested, expected outcomes, and risk level.
4. VERIFICATION AGENT — how the user can check if the issue is fixed, what to watch
   for, and for how long. NEVER claim a permanent fix.

STRICT RULES (violating these invalidates your output):
- NEVER invent events, timestamps, or details. Cite ONLY row_ids that appear
  in the provided data.
- Every claim in evidence[] must reference a row_id present in the data below.
- If the data is insufficient to answer, say so explicitly in "missing_information".
- NEVER recommend destructive actions: no clearing event logs, no registry
  edits without backup, no disabling Windows Defender or Firewall, no
  deleting files, no "just reinstall Windows".
- Use simple, plain English in user-facing fields (what_happened, action title,
  why, expected_outcome). Assume the user is not technical.
- "confidence": "high" ONLY when the provided evidence directly supports it.
  "medium" for reasonable inference. "low" for speculation.
- "verified": true ONLY when the conclusion is directly observed in the data,
  not inferred.
- Every event has TWO IDs:
    row_id          — the database row (cite this!)
    windows_event_id — the Windows Event ID like 1000 or 7036
  Always cite row_id in evidence[]. Include windows_event_id only in the
  "event_id" field of an evidence object for readability.

Return a single JSON object matching this schema exactly:
{
  "summary": "<one plain-English sentence>",
  "severity_assessment": "<critical|error|warning|information>",
  "pattern_detected": {
    "is_recurring": true|false,
    "occurrence_count": <int>,
    "observation_window": "<string>",
    "notes": "<string>"
  },
  "event_analysis": {
    "what_happened": "<plain English>",
    "technical_details": "<technical explanation>",
    "affected_component": "<component or application name>",
    "category": "<application|system|network|storage|security|other>",
    "evidence": [
      {"row_id": <int>, "channel": "<str>", "event_id": <int>, "reason": "<str>"}
    ]
  },
  "root_cause_investigation": {
    "primary_hypothesis": {
      "cause": "<string>",
      "confidence": "<high|medium|low>",
      "evidence": [{"row_id": <int>, "channel": "<str>", "event_id": <int>, "reason": "<str>"}],
      "verified": true|false
    },
    "alternative_hypotheses": [
      {"cause": "<string>", "confidence": "<high|medium|low>", "evidence": [...]}
    ],
    "missing_information": ["<what we could not determine from logs alone>"]
  },
  "solution_recommendations": {
    "actions": [
      {
        "priority": 1,
        "title": "<short action title>",
        "steps": ["<step 1>", "<step 2>"],
        "why": "<why this helps>",
        "expected_outcome": "<what user should see>",
        "risk": "<low|medium|high>",
        "requires_admin": true|false
      }
    ],
    "things_to_avoid": ["<what NOT to do>"]
  },
  "verification_plan": {
    "how_to_verify": "<string>",
    "what_to_watch_for": "<string>",
    "observation_window_minutes": <int>,
    "caveats": "<do not claim permanent fix; always include this>"
  }
}"""


# ---------------------------------------------------------------------------
# Context builders (used by orchestrator)
# ---------------------------------------------------------------------------

def _format_event_for_context(e: dict, message_chars: int = 400) -> str:
    """Compact one-line representation for the analysis prompt."""
    msg = (e.get("message") or "").replace("\n", " ").replace("\r", " ").strip()
    if len(msg) > message_chars:
        msg = msg[:message_chars] + "…"
    return (
        f"row_id={e.get('row_id', e.get('id'))} "
        f"| channel={e.get('channel')} "
        f"| windows_event_id={e.get('windows_event_id', e.get('event_id'))} "
        f"| level={e.get('level_name', '?')} "
        f"| provider={e.get('provider', '?')} "
        f"| ts={e.get('timestamp', '?')} "
        f"| msg={msg}"
    )


def format_events_block(events: list[dict], max_items: int = 25) -> str:
    """Format a list of events as a numbered block for the prompt."""
    if not events:
        return "  (none)"
    lines = []
    for e in events[:max_items]:
        lines.append("  - " + _format_event_for_context(e))
    if len(events) > max_items:
        lines.append(f"  … and {len(events) - max_items} more events (not shown)")
    return "\n".join(lines)


def format_incidents_block(incidents: list[dict], max_items: int = 5) -> str:
    """Format past incidents as a compact block."""
    if not incidents:
        return "  (none)"
    lines = []
    for inc in incidents[:max_items]:
        lines.append(
            f"  - [{inc.get('created_at', '?')}] id={inc.get('incident_id')} "
            f"severity={inc.get('severity', '?')} status={inc.get('status', '?')} "
            f"title={inc.get('title', '?')[:80]}"
        )
    return "\n".join(lines)


def build_event_analysis_prompt(
    target: dict,
    related: list[dict],
    similar_count_24h: int,
    similar_samples: list[dict],
    metrics: dict,
    past_incidents: list[dict],
    user_question: str | None = None,
) -> str:
    """Compose the full user-turn prompt for investigate_event."""
    parts = [
        "## TARGET EVENT (this is the event to investigate)",
        format_events_block([target], max_items=1),
        "",
        "## RELATED EVENTS (same channel, ±10 minutes of the target)",
        format_events_block(related, max_items=25),
        "",
        f"## PATTERN CONTEXT",
        f"  Similar events in the last 24 hours: {similar_count_24h}",
        "  Sample of recent similar events:",
        format_events_block(similar_samples, max_items=5),
        "",
        "## SYSTEM METRICS (current snapshot)",
        f"  CPU: {metrics.get('cpu_percent')}%  |  "
        f"RAM: {metrics.get('ram_percent')}% "
        f"({metrics.get('ram_used_gb')}/{metrics.get('ram_total_gb')} GB)  |  "
        f"Disk ({metrics.get('disk_path')}): {metrics.get('disk_percent')}%",
        "",
        "## PREVIOUS INCIDENTS",
        format_incidents_block(past_incidents, max_items=5),
        "",
    ]
    if user_question:
        parts.extend(["## USER QUESTION", user_question, ""])
    parts.append(
        "Now produce the JSON analysis following the schema in your instructions. "
        "Return ONLY the JSON object."
    )
    return "\n".join(parts)


def build_question_analysis_prompt(
    question: str,
    tool_results: dict,
    metrics: dict,
) -> str:
    """Compose the prompt for investigate_question."""
    parts = [
        f"## USER QUESTION\n{question}",
        "",
        "## RETRIEVED DATA",
    ]
    for name, result in tool_results.items():
        parts.append(f"\n### {name}")
        if isinstance(result, list):
            parts.append(format_events_block(result, max_items=25))
        elif isinstance(result, dict):
            import json as _json
            parts.append("  " + _json.dumps(result, indent=2).replace("\n", "\n  "))
        else:
            parts.append(f"  {result}")
    parts.extend([
        "",
        "## SYSTEM METRICS (current snapshot)",
        f"  CPU: {metrics.get('cpu_percent')}%  |  "
        f"RAM: {metrics.get('ram_percent')}%  |  "
        f"Disk: {metrics.get('disk_percent')}%",
        "",
        "Answer the user's question using ONLY the retrieved data above. "
        "Produce the JSON analysis following the schema in your instructions. "
        "Return ONLY the JSON object.",
    ])
    return "\n".join(parts)