"""Logging setup that never writes prompts or credentials.

A redaction filter scrubs anything that looks like an API key or bearer token from log
records, as a second line of defence. Application code must still avoid logging prompt
text: log lengths/counts instead.
"""
from __future__ import annotations

import logging
import re

_SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),           # Google API keys
    re.compile(r"gsk_[0-9A-Za-z]{20,}"),               # Groq API keys
    re.compile(r"(?i)bearer\s+[0-9A-Za-z._\-]{10,}"),  # Authorization headers
    re.compile(r"(?i)(api[_-]?key|x-goog-api-key)[\"'=:\s]+[0-9A-Za-z._\-]{8,}"),
]


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # pragma: no cover - malformed record
            return True
        redacted = msg
        for pat in _SECRET_PATTERNS:
            redacted = pat.sub("[REDACTED]", redacted)
        if redacted != msg:
            record.msg = redacted
            record.args = ()
        return True


def redact(text: str) -> str:
    for pat in _SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    return text


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
    handler.addFilter(RedactingFilter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
    # httpx logs full URLs at INFO; keep it quiet.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
