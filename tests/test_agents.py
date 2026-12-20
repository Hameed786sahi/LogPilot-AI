"""Manual acceptance test for the Phase 6 orchestrator.

Usage:
    python -m tests.test_agents --list
    python -m tests.test_agents --latest              # most recent event
    python -m tests.test_agents --latest-error        # most recent error event
    python -m tests.test_agents --event Application:1234
    python -m tests.test_agents --question "why are there errors?"
    python -m tests.test_agents --latest --dry-run    # no Gemini call; prints context
    python -m tests.test_agents --verify <incident_id>
"""
from __future__ import annotations

import argparse
import json
import sys

from agents.gemini_client import has_api_key
from agents.orchestrator import (
    investigate_event,
    investigate_question,
    verify_incident,
)
from tools.event_tools import get_recent_events, search_events
from tools.incident_tools import get_previous_incidents


def _list_events() -> None:
    recent = get_recent_events(limit=10)
    errors = search_events(level=2, hours=48, limit=10)
    print(f"\n--- Recent events ({len(recent)}) ---")
    for e in recent:
        print(
            f"  row_id={e['row_id']} | {e['channel']}:{e['record_id']} "
            f"| id={e['windows_event_id']} | {e['level_name']} | {e['provider']}"
        )
    print(f"\n--- Recent errors ({len(errors)}) ---")
    for e in errors:
        print(
            f"  row_id={e['row_id']} | {e['channel']}:{e['record_id']} "
            f"| id={e['windows_event_id']} | {e['level_name']} | {e['provider']}"
        )
    incidents = get_previous_incidents(limit=10)
    print(f"\n--- Previous incidents ({len(incidents)}) ---")
    for inc in incidents:
        print(
            f"  {inc['incident_id']} | {inc['severity']} | "
            f"{inc['status']} | {inc['title'][:60]}"
        )


def _pick_target(mode: str) -> tuple[str, int] | None:
    if mode == "latest":
        rows = get_recent_events(limit=1)
        if not rows:
            print("ERROR: No events in DB. Run the collector first.")
            return None
        e = rows[0]
        return e["channel"], e["record_id"]
    if mode == "latest-error":
        rows = search_events(level=2, hours=48, limit=1)
        if not rows:
            print("WARNING: No error-level events found in last 48h.")
            print("Falling back to latest event.")
            return _pick_target("latest")
        e = rows[0]
        return e["channel"], e["record_id"]
    return None


def _pretty(result: dict) -> None:
    print(json.dumps(result, indent=2, ensure_ascii=False))


def _run_event_mode(channel: str, record_id: int, dry_run: bool, save: bool) -> int:
    if dry_run:
        # Build the prompt without calling Gemini
        from agents.prompts import ANALYSIS_SYSTEM, build_event_analysis_prompt
        from tools.event_tools import get_event, get_related_events
        from tools.system_tools import get_system_metrics

        target = get_event(channel, record_id)
        if not target:
            print(f"ERROR: event {channel}:{record_id} not found")
            return 1
        related = get_related_events(channel=channel, record_id=record_id,
                                     window_minutes=10, limit=30)
        similar = search_events(windows_event_id=target["windows_event_id"],
                                channel=channel, hours=24, limit=1000)
        metrics = get_system_metrics()
        past = get_previous_incidents(limit=5)
        prompt = build_event_analysis_prompt(
            target, related, len(similar),
            [s for s in similar if s["row_id"] != target["row_id"]][:10],
            metrics, past,
        )
        print("=" * 70)
        print("SYSTEM PROMPT")
        print("=" * 70)
        print(ANALYSIS_SYSTEM[:1500] + "\n...[truncated]")
        print("=" * 70)
        print("USER PROMPT")
        print("=" * 70)
        print(prompt[:3000] + "\n...[truncated]")
        return 0

    print(f"[LogPilot] Investigating {channel}:{record_id}…")
    result = investigate_event(channel, record_id, save=save)
    if "error" in result:
        print(f"\n❌ ERROR: {result['error']}")
        return 1
    print("\n✅ Analysis complete")
    if result.get("incident_id"):
        print(f"   Saved as incident: {result['incident_id']}")
    print(f"   Meta: {result.get('meta')}")
    print("\n--- ANALYSIS JSON ---")
    _pretty(result.get("analysis", {}))
    return 0


def _run_question_mode(question: str) -> int:
    print(f"[LogPilot] Question: {question}")
    result = investigate_question(question)
    if "error" in result:
        print(f"\n❌ ERROR: {result['error']}")
        return 1
    print(f"\nPlanner reasoning: {result.get('reasoning')}")
    print(f"Tools used: {result.get('tools_used')}")
    print("\n--- ANALYSIS JSON ---")
    _pretty(result.get("analysis", {}))
    return 0


def _run_verify(incident_id: str) -> int:
    print(f"[LogPilot] Verifying incident {incident_id}…")
    result = verify_incident(incident_id)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if "error" not in result else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase 6 orchestrator acceptance test")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--list", action="store_true", help="List recent events & incidents")
    grp.add_argument("--latest", action="store_true", help="Investigate most recent event")
    grp.add_argument("--latest-error", action="store_true", help="Investigate most recent error")
    grp.add_argument("--event", help="Investigate specific event: Channel:RecordId")
    grp.add_argument("--question", help="Ask the agent a natural language question")
    grp.add_argument("--verify", metavar="INCIDENT_ID", help="Verify an incident")
    ap.add_argument("--dry-run", action="store_true", help="Print prompt without calling AI")
    ap.add_argument("--no-save", action="store_true", help="Do not save incident")
    args = ap.parse_args()

    if args.list:
        _list_events()
        return 0

    if args.verify:
        return _run_verify(args.verify)

    if not has_api_key() and not args.dry_run:
        print("ERROR: GEMINI_API_KEY not set. Configure .env or use --dry-run.")
        return 1

    if args.question:
        return _run_question_mode(args.question)

    if args.event:
        try:
            ch, rid = args.event.split(":", 1)
            rid = int(rid)
        except ValueError:
            print("ERROR: --event must be Channel:RecordId (e.g. Application:1234)")
            return 1
        return _run_event_mode(ch, rid, args.dry_run, not args.no_save)

    if args.latest or args.latest_error:
        mode = "latest" if args.latest else "latest-error"
        target = _pick_target(mode)
        if not target:
            return 1
        ch, rid = target
        return _run_event_mode(ch, rid, args.dry_run, not args.no_save)

    return 0


if __name__ == "__main__":
    sys.exit(main())