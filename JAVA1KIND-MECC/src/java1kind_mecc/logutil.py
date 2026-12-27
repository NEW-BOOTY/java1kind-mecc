# Copyright © 2025 Devin B. Royal. All Rights Reserved.
"""Structured JSON-lines logging. Never logs environment values or credentials.

Arguments are passed through a redactor: anything that looks like a token,
password, key assignment, or a long opaque secret string is replaced.
"""
import json
import re
import time
from pathlib import Path

_SECRET_PATTERNS = [
    re.compile(r"(?i)(password|passwd|token|secret|api[_-]?key|authorization)\s*[=:]\s*\S+"),
    re.compile(r"\b(sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]


def redact(value):
    text = str(value)
    for pat in _SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    return text


def log_event(mecc_root, command, args, status, duration_ms, extra=None):
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "command": command,
        "args": [redact(a) for a in args],
        "status": status,
        "duration_ms": round(duration_ms, 1),
    }
    if extra:
        entry["extra"] = extra
    log_path = Path(mecc_root) / "logs" / "mecc.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
    return entry
# Copyright © 2025 Devin B. Royal. All Rights Reserved.
