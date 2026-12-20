"""PII / secret redaction before sending log data to external AI services.

Design:
- Regex-based, ordered most-specific to least-specific to avoid double-redaction.
- Preserves technical identifiers the AI needs (event IDs, timestamps, provider names).
- Returns (redacted_text, redaction_count) so callers can log how much was scrubbed.
- Never raises; on any regex error returns the input unchanged.
"""
from __future__ import annotations

import re

# Order matters: longer, more-specific patterns run first.
_RULES: list[tuple[str, re.Pattern, str]] = [
    # --- Credentials / tokens (most sensitive first) ---
    (
        "api_key_assignment",
        re.compile(
            r"""(?ix)
            \b( api[_-]?key | access[_-]?token | refresh[_-]?token
                | secret | password | passwd | pwd
                | authorization )
            \s*[=:]\s*
            ["']? [A-Za-z0-9._\-+/=]{6,} ["']?
            """,
        ),
        r"\1=[REDACTED]",
    ),
    (
        "bearer",
        re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{10,}"),
        "Bearer [TOKEN]",
    ),
    # --- Identity ---
    (
        "email",
        re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"),
        "[EMAIL]",
    ),
    (
        "windows_sid",
        re.compile(r"\bS-1-\d+(?:-\d+){2,}\b"),
        "[SID]",
    ),
    (
        "domain_user",
        re.compile(
            r"\b[A-Za-z][A-Za-z0-9-]{1,14}\\[A-Za-z0-9._-]{2,}\b"
        ),
        r"[DOMAIN]\[USER]",
    ),
    (
        "windows_user_path",
        re.compile(
            r"(?i)\b[A-Z]:\\Users\\[^\\/:*?\"<>|\r\n]+"
        ),
        r"C:\\Users\\[USER]",
    ),
    # --- Network identifiers ---
    (
        "ipv6_full",
        re.compile(
            r"\b(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}\b"
        ),
        "[IP]",
    ),
    (
        "ipv6_compressed",
        re.compile(
            r"\b(?:[0-9a-fA-F]{1,4}:){1,6}(?::[0-9a-fA-F]{1,4}){1,6}\b"
        ),
        "[IP]",
    ),
    (
        "ipv4",
        re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
        "[IP]",
    ),
    (
        "mac",
        re.compile(r"\b(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}\b"),
        "[MAC]",
    ),
    # --- Misc ---
    (
        "guid",
        re.compile(
            r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
            r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
        ),
        "[GUID]",
    ),
    (
        "phone_intl",
        re.compile(r"\+\d{1,3}[\s\-]?\d{6,14}\b"),
        "[PHONE]",
    ),
]


def redact(text: str) -> tuple[str, int]:
    """Return (redacted_text, count_of_redactions).

    Never raises: on error returns (input_text, 0).
    """
    if not text:
        return text, 0

    result = text
    count = 0
    for _name, pattern, replacement in _RULES:
        try:
            result, n = pattern.subn(replacement, result)
            count += n
        except re.error:
            continue
    return result, count


def redact_with_report(text: str) -> dict:
    """Convenience: returns {text, count, changed} for logging."""
    red, n = redact(text)
    return {"text": red, "count": n, "changed": n > 0}


def truncate(text: str, max_chars: int = 1500) -> str:
    """Hard cap on message length sent to the model."""
    if not text:
        return ""
    t = text.strip()
    if len(t) <= max_chars:
        return t
    return t[:max_chars].rstrip() + "\n…[truncated]"