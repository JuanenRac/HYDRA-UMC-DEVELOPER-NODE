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


def redact_lines(lines: list[str]) -> list[str]:
    """`redact` over the joined text, so that a secret that spans several lines (a private key) is seen as one."""
    return redact("\n".join(lines)).split("\n") if lines else []


# The second shape of `_ALSO` masks whatever follows `token:` or `password=`, code or not: right for the output of a command, too wide
# to refuse a document by. The shared redaction already knows a real value from `token: str` or `secret: null`.
_REFUSED = tuple(item for index, item in enumerate(_ALSO) if index != 1)


def _is_secret(text: str) -> bool:
    found = redact_secrets(text)
    for pattern, replacement in _REFUSED:
        found = pattern.sub(replacement, found)
    return found != text


def _find(value: object, path: str) -> str | None:
    """The path of the first part of a document that carries a secret; a name that is itself the secret is not repeated."""
    if isinstance(value, str):
        return path if _is_secret(value) else None
    if isinstance(value, dict):
        for key, item in value.items():
            if _is_secret(key):
                return f"{path} (a name)"
            found = _find(item, f"{path}.{key}")
            if found is not None:
                return found
            if redact_json({key: item}) != {key: item} and redact_json(item) == item and isinstance(item, (str, int, float)):
                return f"{path}.{key}"
        return None
    if isinstance(value, list):
        for index, item in enumerate(value):
            found = _find(item, f"{path}[{index}]")
            if found is not None:
                return found
    return None


def secret_field(text: str) -> str | None:
    """Where the text, or any name or value of the JSON document it holds, has a secret that is not masked yet (`$` is the whole);
    None when it has none."""
    try:
        document = json.loads(text)
    except ValueError:
        return "$" if _is_secret(text) else None
    return _find(document, "$")


def contains_secret(text: str) -> bool:
    return secret_field(text) is not None
