"""Central configuration for LogPilot AI."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _secret(name: str, default: str = "") -> str:
    """Read from env vars first, then from Streamlit Secrets.

    On Streamlit Cloud, secrets set in the dashboard reach the app via st.secrets
    and (for string values) via os.environ. Reading both is a safety net for the
    cases where only one of them is populated.
    """
    val = os.getenv(name)
    if val not in (None, ""):
        return val
    try:
        import streamlit as st  # local import: only needed on Cloud
        v = st.secrets.get(name, default)
        return str(v) if v is not None else default
    except Exception:
        return default


DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = Path(_secret("LOGPILOT_DB_PATH", str(DATA_DIR / "logpilot.db")))
SCHEMA_PATH = BASE_DIR / "database" / "schema.sql"

POLL_INTERVAL_SECONDS = int(_secret("LOGPILOT_POLL_INTERVAL", "5"))
COLLECT_CHANNELS = ("Application", "System")
COLLECT_LOOKBACK_MINUTES = int(_secret("LOGPILOT_LOOKBACK_MINUTES", "10"))
COLLECT_MAX_EVENTS_PER_CHANNEL = int(_secret("LOGPILOT_MAX_EVENTS", "200"))
PS_TIMEOUT_SECONDS = int(_secret("LOGPILOT_PS_TIMEOUT", "30"))

MAX_MESSAGE_STORE_CHARS = 8000
MAX_MESSAGE_AI_CHARS = 1500

DEMO_MODE = _secret("LOGPILOT_DEMO_MODE", "0") == "1"

AI_PROVIDER = _secret("AI_PROVIDER", "gemini").strip().lower()

GEMINI_API_KEY = _secret("GEMINI_API_KEY", "")
GEMINI_MODEL = _secret("GEMINI_MODEL", "gemini-3-flash-preview")

ACTIVE_MODEL = GEMINI_MODEL

AI_MAX_TOOL_ITERATIONS = int(_secret("LOGPILOT_AI_MAX_ITERS", "4"))
AI_TIMEOUT_SECONDS = int(_secret("LOGPILOT_AI_TIMEOUT", "45"))

LEVEL_NAMES = {
    0: "LogAlways",
    1: "Critical",
    2: "Error",
    3: "Warning",
    4: "Information",
    5: "Verbose",
}