"""Central configuration for LogPilot AI.

All tunables live here so collector, database, agents and UI read one source of truth.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# --- Paths -----------------------------------------------------------------
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = Path(os.getenv("LOGPILOT_DB_PATH", str(DATA_DIR / "logpilot.db")))
SCHEMA_PATH = BASE_DIR / "database" / "schema.sql"

# --- Collector -------------------------------------------------------------
POLL_INTERVAL_SECONDS = int(os.getenv("LOGPILOT_POLL_INTERVAL", "5"))
COLLECT_CHANNELS = ("Application", "System")
COLLECT_LOOKBACK_MINUTES = int(os.getenv("LOGPILOT_LOOKBACK_MINUTES", "10"))
COLLECT_MAX_EVENTS_PER_CHANNEL = int(os.getenv("LOGPILOT_MAX_EVENTS", "200"))
PS_TIMEOUT_SECONDS = int(os.getenv("LOGPILOT_PS_TIMEOUT", "30"))
AI_TIMEOUT_SECONDS = int(os.getenv("AI_TIMEOUT_SECONDS", "60"))

# Store up to 8 KB per message in SQLite; send at most 1.5 KB to the model.
MAX_MESSAGE_STORE_CHARS = 8000
MAX_MESSAGE_AI_CHARS = 1500

# --- Demo mode -------------------------------------------------------------
DEMO_MODE = os.getenv("LOGPILOT_DEMO_MODE", "0") == "1"

# --- AI --------------------------------------------------------------------

AI_PROVIDER = os.getenv("AI_PROVIDER", "gemini").strip().lower()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3-flash-preview")

# Jo provider active hai uska model (UI caption ke liye)
ACTIVE_MODEL = GEMINI_MODEL

# --- Domain constants ------------------------------------------------------
# Windows event Level is numeric and locale-independent; LevelDisplayName is localized.
LEVEL_NAMES = {
    0: "LogAlways",
    1: "Critical",
    2: "Error",
    3: "Warning",
    4: "Information",
    5: "Verbose",
}