# =============================================================================
# HYDRA-UMC-DEVELOPER-NODE - tests/test_redaction.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The secrets the node masks: those it always masked, and the cases of the shared redaction."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hydra_umc_developer_node.log_redaction import redact_secrets
from hydra_umc_developer_node.redaction import contains_secret, redact

VECTORS = json.loads((Path(__file__).parent / "redaction_vectors.json").read_text(encoding="utf-8"))
VALUE = "Zq7mKp2Lw9xRt4"
# the shapes are put together here so that no line of this file looks like a secret
ALWAYS_MASKED = [
    "-----BEGIN " + "RSA PRIVATE KEY-----\n" + VALUE + "\n-----END " + "RSA PRIVATE KEY-----",
    "-----BEGIN " + "PRIVATE KEY-----\n" + VALUE,
    "Authorization: Bearer " + VALUE,
    "proxy-authorization = basic " + VALUE,
    "authorization: token " + VALUE,
    *(f"{name}={VALUE}" for name in ("password", "passwd", "secret", "token", "api_key", "api-key", "apikey", "access_key", "access-key", "accesskey")),
    "password: " + VALUE,
    "password = hunter_password_" + VALUE,
    "token = self.token_" + VALUE,
    *(prefix + "_" + "a1B2c3D4e5F6g7H8i9J0" for prefix in ("ghp", "gho", "ghs", "ghu", "github_pat")),
    "AKIA" + "ABCDEFGH12345678",
    "ASIA" + "ABCDEFGH12345678",
    "https://someone:" + VALUE + "@example.org/repo.git",
]


@pytest.mark.parametrize("text", ALWAYS_MASKED)
def test_what_was_masked_is_still_masked(text: str) -> None:
    masked = redact("before " + text)
    assert VALUE not in masked and "a1B2c3D4e5F6g7H8i9J0" not in masked and "ABCDEFGH12345678" not in masked
    assert contains_secret(text)
    assert contains_secret(json.dumps({"log": [text]}))
    assert redact(masked) == masked
    assert not contains_secret(json.dumps({"log": [masked]}))


@pytest.mark.parametrize("case", VECTORS["text"], ids=lambda case: case["name"])
def test_the_cases_of_the_shared_redaction(case: dict) -> None:
    assert redact_secrets(case["input"]) == case["expected"]


@pytest.mark.parametrize("case", VECTORS["split"], ids=lambda case: case["name"])
def test_token_shapes_given_in_parts(case: dict) -> None:
    secret = "".join(case["parts"])
    assert secret not in redact(case.get("before", "") + secret)


def test_text_without_a_secret_is_left_alone() -> None:
    text = "3 tests passed in 0.2 s\nsee https://example.org/docs"
    assert redact(text) == text
    assert not contains_secret(text)
    assert not contains_secret(json.dumps({"steps": [text], "count": 3}))


def test_a_secret_under_its_name_in_a_document_is_found() -> None:
    assert contains_secret(json.dumps({"password": VALUE}))
    assert contains_secret(json.dumps([{VALUE: "password=" + VALUE}]))
