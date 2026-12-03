# =============================================================================
# HYDRA-UMC-DEVELOPER-NODE - tests/test_approvals_edges.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""An approval needs a person and the exact digest, expires, is used up once and is never given for a digest that cannot be confirmed."""
from __future__ import annotations

import io
from pathlib import Path

import pytest

from hydra_umc_developer_node import approvals
from hydra_umc_developer_node.approvals import ApprovalError
from hydra_umc_developer_node.store import Store

NOW = 1_700_000_000.0
DIGEST = approvals.digest_of({"cmd": "run"})


@pytest.fixture
def store(tmp_path: Path):
    with Store(tmp_path / "state" / "node.db") as opened:
        yield opened


def typed_right(_text: str) -> str:
    return DIGEST[: approvals.CONFIRM_LENGTH]


def test_the_digest_is_the_same_for_the_same_content_in_any_order_and_keeps_unicode() -> None:
    assert approvals.digest_of({"b": [1, {"y": 2, "x": 1}], "a": "é"}) == approvals.digest_of({"a": "é", "b": [1, {"x": 1, "y": 2}]})
    assert approvals.digest_of({"a": "é"}) != approvals.digest_of({"a": "e"})
    assert approvals.digest_of([1, 2]) != approvals.digest_of([2, 1])
    assert len(DIGEST) == 64 and DIGEST == DIGEST.lower()


def test_the_person_is_the_user_of_the_host_or_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(approvals.getpass, "getuser", lambda: "ana")
    assert approvals.current_person() == "ana"

    def broken() -> str:
        raise OSError("no user")

    monkeypatch.setattr(approvals.getpass, "getuser", broken)
    assert approvals.current_person() == "unknown"


def test_a_right_answer_records_the_approval_and_the_journal_without_the_case_of_a_plan(store: Store) -> None:
    approvals.approve(store, "plan:p1", "run", DIGEST, prompt=typed_right, approver="ana", now=NOW)
    approvals.approve(store, "case-7", "run", DIGEST, prompt=typed_right, approver="ana", now=NOW)
    journal = {row["case_id"]: row["detail"] for row in store.journal(10)}
    assert journal[None] == f"run {DIGEST[:12]} by ana" and journal["case-7"] == f"run {DIGEST[:12]} by ana"
    approvals.require(store, "plan:p1", "run", DIGEST, 10, now=NOW + 1)


def test_the_answer_is_read_without_case_and_spaces_and_the_question_shows_what_is_approved(store: Store) -> None:
    seen: list[str] = []

    def prompt(text: str) -> str:
        seen.append(text)
        return "  " + DIGEST[:8].upper() + " \n"

    approvals.approve(store, "case-1", "run", DIGEST, prompt=prompt, approver="ana", now=NOW, details="Recipe: x\n")
    assert seen[0].startswith("Recipe: x\nrun case-1 sha256=" + DIGEST) and "first 8 characters" in seen[0]
    approvals.require(store, "case-1", "run", DIGEST, 10, now=NOW)


@pytest.mark.parametrize("typed", ["", "   ", DIGEST[:7], DIGEST[1:9], DIGEST[:8] + "0", "0" * 8, "yes", "y"])
def test_a_wrong_or_empty_answer_creates_nothing(store: Store, typed: str) -> None:
    with pytest.raises(ApprovalError, match="does not match"):
        approvals.approve(store, "case-1", "run", DIGEST, prompt=lambda _text: typed, now=NOW)
    with pytest.raises(ApprovalError):
        approvals.require(store, "case-1", "run", DIGEST, 10, now=NOW)
    assert store.journal(10) == []


@pytest.mark.parametrize("digest", ["", "a", "abcdefg"])
def test_a_digest_too_short_to_be_confirmed_is_never_approved(store: Store, digest: str) -> None:
    for answer in ("", digest):
        with pytest.raises(ApprovalError):
            approvals.approve(store, "case-1", "run", digest, prompt=lambda _text, answer=answer: answer, now=NOW)
        with pytest.raises(ApprovalError):
            approvals.require(store, "case-1", "run", digest, 10, now=NOW)
    assert store.journal(10) == []


def test_without_a_terminal_nothing_is_asked_and_nothing_is_approved(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []
    monkeypatch.setattr("builtins.input", lambda text="": asked.append(text) or "")
    with pytest.raises(ApprovalError, match="terminal"):
        approvals.approve(store, "case-1", "run", DIGEST, stream=io.StringIO(DIGEST[:8] + "\n"))
    assert asked == []

    class Terminal(io.StringIO):
        def isatty(self) -> bool:
            return True

    monkeypatch.setattr("builtins.input", lambda text="": DIGEST[:8])
    approvals.approve(store, "case-1", "run", DIGEST, stream=Terminal(), approver="ana", now=NOW)
    approvals.require(store, "case-1", "run", DIGEST, 10, now=NOW)


def test_an_approval_is_used_up_by_the_first_run_and_is_for_exactly_that_subject_action_and_digest(store: Store) -> None:
    approvals.approve(store, "case-1", "run", DIGEST, prompt=typed_right, approver="ana", now=NOW)
    for subject, action, digest in (("case-2", "run", DIGEST), ("case-1", "deploy", DIGEST), ("case-1", "run", DIGEST[:-1] + "0")):
        with pytest.raises(ApprovalError, match="no valid approval"):
            approvals.require(store, subject, action, digest, 10, now=NOW)
    approvals.require(store, "case-1", "run", DIGEST, 10, now=NOW)
    with pytest.raises(ApprovalError):
        approvals.require(store, "case-1", "run", DIGEST, 10, now=NOW)  # used up


def test_two_approvals_allow_two_runs_and_no_more(store: Store) -> None:
    for _ in range(2):
        approvals.approve(store, "case-1", "run", DIGEST, prompt=typed_right, approver="ana", now=NOW)
    approvals.require(store, "case-1", "run", DIGEST, 10, now=NOW)
    approvals.require(store, "case-1", "run", DIGEST, 10, now=NOW)
    with pytest.raises(ApprovalError):
        approvals.require(store, "case-1", "run", DIGEST, 10, now=NOW)


def test_an_approval_expires_after_the_minutes_of_the_configuration(store: Store) -> None:
    approvals.approve(store, "case-1", "run", DIGEST, prompt=typed_right, approver="ana", now=NOW)
    with pytest.raises(ApprovalError):
        approvals.require(store, "case-1", "run", DIGEST, 10, now=NOW + 601)
    approvals.require(store, "case-1", "run", DIGEST, 10, now=NOW + 599)  # the refused try did not use it up
    approvals.approve(store, "case-1", "run", DIGEST, prompt=typed_right, approver="ana", now=NOW)
    with pytest.raises(ApprovalError):
        approvals.require(store, "case-1", "run", DIGEST, 0, now=NOW + 1)  # a window of zero minutes accepts nothing that was approved before
    with pytest.raises(ApprovalError):
        approvals.require(store, "case-1", "run", DIGEST, -5, now=NOW)  # nor does a negative one


def test_an_integer_too_large_for_a_float_is_a_refusal_in_the_settings_and_in_a_signed_message(store: Store) -> None:
    from hydra_umc_developer_node import evidence
    from hydra_umc_developer_node.settings import IngestSettings, SettingsError, parse_settings

    with pytest.raises(SettingsError, match="too large"):
        parse_settings({"checkouts": {"maxCacheGb": 10**400}})
    secret = "s" * 40
    message = {"contract_version": evidence.CONTRACT_VERSION, "kind": "incident", "to_node": "developer-node", "sent_at": 10**400, "nonce": "n1", "payload": {}}
    message["mac"] = evidence.sign_message(message, secret)
    with pytest.raises(evidence.EvidenceError, match="too old or too new"):
        evidence.verify_message(message, IngestSettings(), secret, store, now=NOW)
