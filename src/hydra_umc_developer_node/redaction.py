# =============================================================================
# HYDRA-UMC-DEVELOPER-NODE - src/hydra_umc_developer_node/redaction.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Secret shapes: redact the output of the commands the node runs, and refuse a document that already carries one.

The shapes are those of the shared redaction of the SDK (`log_redaction.py`, a copy kept identical by the SDK) plus the few this node also masks: they are wider
(a value that looks like source code is masked too, and a GitHub token may be shorter), because what is read here is the output of a command and not a program.
"""
from __future__ import annotations

import json
import re

from .log_redaction import redact_json, redact_secrets

MASK = "[REDACTED]"
_NOT_MASKED = r"(?!\[REDACTED\])"

# (pattern, replacement), applied to what the shared redaction left.
_ALSO: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\b((?:proxy-)?authorization\s*[:=]\s*(?:bearer|basic|token)\s+)" + _NOT_MASKED + r"\S+"), r"\g<1>" + MASK),
    (re.compile(r"(?i)\b((?:password|passwd|secret|token|api[_-]?key|access[_-]?key)\b\s*[:=]\s*)" + _NOT_MASKED + r"\S+"), r"\g<1>" + MASK),
    (re.compile(r"\b(?:ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]{20,}"), MASK),
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://[^\s/:@]+:)" + _NOT_MASKED + r"[^\s/@]+@"), r"\g<1>" + MASK + "@"),
)


def redact(text: str) -> str:
    """The text with every secret shape replaced by a mask; text without one comes back unchanged."""
    text = redact_secrets(text)
    for pattern, replacement in _ALSO:
        text = pattern.sub(replacement, text)
    return text


def _carries(value: object) -> bool:
    if isinstance(value, str):
        return redact(value) != value
    if isinstance(value, dict):
        return redact_json(value) != value or any(_carries(key) or _carries(item) for key, item in value.items())
    if isinstance(value, list):
        return any(_carries(item) for item in value)
    return False


def contains_secret(text: str) -> bool:
    """True when the text, or any name or value of the JSON document it holds, has a secret that is not masked yet."""
    try:
        document = json.loads(text)
    except ValueError:
        return redact(text) != text
    return _carries(document)
