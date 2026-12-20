"""Thin wrapper around google-genai for LogPilot AI.

Handles:
- Both API key formats: legacy 'AIza...' and new 'AQ.Ab...' (since May 2026)
- 401 ACCESS_TOKEN_TYPE_UNSUPPORTED workaround via x-goog-api-key header
- Gemini 3 thinking tokens: thinking_level=LOW so JSON output is not truncated
- Structured JSON output (response_mime_type='application/json')
- On-disk cache keyed by model + prompt hash (24h TTL)
- Auto-retry once with 2x token budget if response is truncated (MAX_TOKENS)
- Graceful failure: returns None on error, never raises
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from config import (
    AI_TIMEOUT_SECONDS,
    GEMINI_API_KEY,
    GEMINI_MODEL,
)

log = logging.getLogger("logpilot.gemini")

# --- Cache configuration ---------------------------------------------------

CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "ai_cache"
CACHE_TTL_SECONDS = 24 * 3600  # 24 hours

# Auto-retry hard cap (Gemini 3 Flash output limit is 65,536 tokens)
MAX_RETRY_BUDGET = 8192


# --- Key validation --------------------------------------------------------

def has_api_key() -> bool:
    """Accept both legacy 'AIza...' and new 'AQ.Ab...' key formats."""
    key = (GEMINI_API_KEY or "").strip()
    if not key:
        return False
    # AI Studio issues two shapes:
    #   legacy: AIza...
    #   new:    AQ.Ab... (since May 2026)
    if not (key.startswith("AIza") or key.startswith("AQ.")):
        return False
    if "XXXXXXXXXX" in key:  # .env.example placeholder
        return False
    return True


# --- Cache helpers ---------------------------------------------------------

def _cache_key(prompt: str, model: str, temperature: float, max_tokens: int) -> str:
    h = hashlib.sha256()
    for part in (model, str(round(temperature, 3)), str(int(max_tokens)), prompt):
        h.update(part.encode("utf-8"))
        h.update(b"|")
    return h.hexdigest()


def _cache_read(key: str) -> Optional[dict]:
    path = CACHE_DIR / f"{key}.json"
    if not path.exists():
        return None
    try:
        if time.time() - path.stat().st_mtime > CACHE_TTL_SECONDS:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _cache_write(key: str, payload: dict) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_DIR / f"{key}.json.tmp"
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, CACHE_DIR / f"{key}.json")
    except Exception as exc:  # noqa: BLE001
        log.warning("Cache write failed: %s", exc)


# --- Client construction ---------------------------------------------------

def _get_client(use_header_auth: bool = False):
    """Create a Gemini client.

    use_header_auth=True forces the key into the x-goog-api-key header.
    This is the workaround for SDK versions that reject new AQ. keys with
    401 ACCESS_TOKEN_TYPE_UNSUPPORTED.
    """
    if not has_api_key():
        log.warning("GEMINI_API_KEY missing or has an unsupported format.")
        return None
    try:
        from google import genai  # type: ignore
    except ImportError:
        log.error(
            "google-genai SDK is not installed. Run: pip install -U google-genai"
        )
        return None

    key = GEMINI_API_KEY.strip()
    try:
        if use_header_auth:
            # Route auth via x-goog-api-key header instead of the SDK's
            # default Authorization: Bearer path.
            return genai.Client(
                api_key="not-used",
                http_options={"headers": {"x-goog-api-key": key}},
            )
        return genai.Client(api_key=key)
    except Exception as exc:  # noqa: BLE001
        log.error("Failed to create Gemini client: %s", exc)
        return None


def _get_finish_reason(response) -> str:
    """Best-effort extraction of finish_reason as an upper-case string."""
    try:
        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            return ""
        fr = getattr(candidates[0], "finish_reason", None)
        return str(fr).upper() if fr is not None else ""
    except Exception:
        return ""


def _build_config(budget: int, temperature: float):
    """Build GenerateContentConfig with thinking_level=LOW for Gemini 3."""
    from google.genai import types  # type: ignore

    kwargs: dict = dict(
        response_mime_type="application/json",
        temperature=temperature,
        max_output_tokens=budget,
    )
    # Gemini 3 thinking tokens count against max_output_tokens.
    # LOW keeps JSON output from being truncated by hidden reasoning.
    try:
        kwargs["thinking_config"] = types.ThinkingConfig(
            thinking_level=types.ThinkingLevel.LOW
        )
    except Exception:
        pass  # older SDK may not have ThinkingConfig
    return types.GenerateContentConfig(**kwargs)


# --- Public API ------------------------------------------------------------

def generate_json(
    prompt: str,
    *,
    model: Optional[str] = None,
    temperature: float = 0.2,
    max_tokens: int = 2048,
    use_cache: bool = True,
    retry_on_truncation: bool = True,
) -> Optional[dict]:
    """Generate a structured JSON response from Gemini.

    Returns the parsed dict on success, None on any failure. Never raises.
    """
    if not prompt or not prompt.strip():
        log.warning("generate_json called with empty prompt.")
        return None

    model = model or GEMINI_MODEL
    budget = int(max_tokens)
    max_attempts = 2 if retry_on_truncation else 1

    for attempt in range(max_attempts):
        key = _cache_key(prompt, model, temperature, budget)

        if attempt == 0 and use_cache:
            cached = _cache_read(key)
            if cached is not None:
                log.debug("Cache hit: %s…", key[:12])
                return cached

        client = _get_client(use_header_auth=False)
        if client is None:
            return None

        text = None
        finish = ""
        try:
            config = _build_config(budget, temperature)
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=config,
            )
            text = getattr(response, "text", None)
            finish = _get_finish_reason(response)
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            # New AQ. keys can be rejected by some SDK versions with 401.
            if "ACCESS_TOKEN_TYPE_UNSUPPORTED" in msg or "401" in msg:
                log.warning(
                    "SDK rejected the AQ. key (%s). Retrying with "
                    "x-goog-api-key header.", msg[:120],
                )
                hdr_client = _get_client(use_header_auth=True)
                if hdr_client is None:
                    return None
                try:
                    config = _build_config(budget, temperature)
                    response = hdr_client.models.generate_content(
                        model=model,
                        contents=prompt,
                        config=config,
                    )
                    text = getattr(response, "text", None)
                    finish = _get_finish_reason(response)
                except Exception as exc2:  # noqa: BLE001
                    log.error("Gemini header-auth retry also failed: %s", exc2)
                    return None
            else:
                log.error("Gemini call failed: %s", exc)
                return None

        if not text:
            log.error(
                "Gemini returned empty response (finish_reason=%s).",
                finish or "unknown",
            )
            return None

        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            truncated = "MAX_TOKENS" in finish
            can_retry = (
                truncated
                and attempt == 0
                and retry_on_truncation
                and budget < MAX_RETRY_BUDGET
            )
            if can_retry:
                new_budget = min(budget * 2, MAX_RETRY_BUDGET)
                log.warning(
                    "Gemini response truncated (finish_reason=%s, budget=%s). "
                    "Retrying with max_output_tokens=%s.",
                    finish, budget, new_budget,
                )
                budget = new_budget
                continue
            log.error(
                "Gemini returned invalid JSON (finish_reason=%s, attempt=%s): "
                "%s · raw=%s",
                finish or "unknown", attempt + 1, exc, text[:300],
            )
            return None

        if not isinstance(parsed, dict):
            log.error("Gemini JSON is not an object: %s", type(parsed).__name__)
            return None

        payload = {
            "result": parsed,
            "model": model,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        _cache_write(key, payload)
        return parsed

    return None


def ping() -> tuple[bool, str]:
    """Quick connectivity check. Returns (ok, message)."""
    if not has_api_key():
        return False, "No valid GEMINI_API_KEY configured in .env"
    result = generate_json(
        'Respond with JSON: {"status": "ok"}',
        max_tokens=256,
        use_cache=False,
    )
    if result is None:
        return False, "Gemini call failed (check key, quota, network)"
    if result.get("status") == "ok":
        return True, f"Connected to {GEMINI_MODEL}"
    return False, f"Unexpected response: {result}"