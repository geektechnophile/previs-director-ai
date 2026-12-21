from __future__ import annotations

import re
from typing import Any

_SENSITIVE_KEYS = re.compile(r"(?i)^(api[_-]?key|token|secret|password|authorization)$")
_SECRET_PATTERNS = [
    re.compile(r"(?i)(api[_-]?key|token|secret|password|authorization)\s*[:=]\s*([^\s,;\"']+)", re.I),
    re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.I),
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
]


def redact_text(value: str) -> str:
    out = value
    for pat in _SECRET_PATTERNS:
        if "Bearer" in pat.pattern:
            out = pat.sub("Bearer [REDACTED]", out)
        elif "@" in pat.pattern:
            out = pat.sub("[REDACTED_EMAIL]", out)
        else:
            out = pat.sub(r"\1=[REDACTED]", out)
    return out


def redact_payload(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, list):
        return [redact_payload(v) for v in obj]
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if isinstance(k, str) and _SENSITIVE_KEYS.match(k.strip()):
                out[k] = "[REDACTED]"
            else:
                out[k] = redact_payload(v)
        return out
    return obj
