# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
"""What a person approves is what is shown, what a command leaves behind is ended, and what is cached is the exact commit."""
from __future__ import annotations

import json
import sys
import time
import tomllib
from pathlib import Path

import pytest
from hydra_umc_developer_node import plugin_full, repro
from hydra_umc_developer_node.checkouts import CheckoutCache
from hydra_umc_developer_node.procs import run_bounded
from hydra_umc_developer_node.redaction import redact_lines, secret_field
from hydra_umc_developer_node.settings import CheckoutSettings, EcosystemCiFullSettings, ReproSettings, Settings
from support import git, make_repo

ROOT = Path(__file__).resolve().parents[1]
# put together here: the repository holds no text shaped like a key
PEM = [f"{'-' * 5}{edge} PRIVATE KEY{'-' * 5}" for edge in ("BEGIN", "END")]
PEM.insert(1, "MIIEv" + "not-a-real-key")


def test_the_approval_shows_commands_and_folders_escaped() -> None:
    recipe = {"steps": [{"argv": ["run", "a\nb\u202e"], "cwd": "sub\n  2. [\"ls\"]"}]}
    text = repro.approval_text(recipe, "header")
    assert text.count("\n") == 2 and "\u202e" not in text and "\\u202e" in text


@pytest.mark.parametrize("step", [
    {"argv": ["run", "--password=hunter2;rm", "-rf"]},
    {"argv": ["run"], "cwd": "token=abcdef123456"},
])
def test_a_recipe_with_a_secret_cannot_be_approved_half_hidden(step: dict) -> None:
    with pytest.raises(repro.ReproError, match="secret"):
        repro.approval_text({"steps": [step]})


def test_a_step_stopped_by_the_output_limit_is_an_error(tmp_path: Path) -> None:
    settings = ReproSettings(step_timeout_seconds=30, max_output_bytes=2000)
    status, code, evidence = repro._run_step([sys.executable, "-c", "print('x' * 100000)"], tmp_path, settings)  # noqa: SLF001
    assert (status, code) == ("error", None) and "output limit" in evidence


def test_a_child_that_keeps_the_output_open_is_ended(tmp_path: Path) -> None:
    mark = tmp_path / "late"
    child = f"import time, pathlib; time.sleep(25); pathlib.Path({str(mark)!r}).write_text('x')"
    parent = f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {child!r}]); print('done')"
    started = time.monotonic()
    result = run_bounded([sys.executable, "-c", parent], tmp_path, dict(**__import__("os").environ), 60, 100_000)
    assert (result.status, result.returncode) == ("ok", 0) and b"done" in result.output
    assert time.monotonic() - started < 15 and not mark.exists()


def test_a_cached_checkout_is_the_exact_commit_again(tmp_path: Path) -> None:
    remote = tmp_path / "remotes" / "app"
    sha = make_repo(remote, {"a.txt": "one\n", ".gitignore": "*.log\n"})
    cache = CheckoutCache(CheckoutSettings(enabled=True, allowed_remotes=(str(remote.parent),)), tmp_path / "data")
    path, _ = cache.checkout("app", str(remote), sha)
    original = (path / "a.txt").read_bytes()
    for change in ("edit", "new", "ignored", "unwatched"):
        if change == "unwatched":
            git("update-index", "--assume-unchanged", "a.txt", cwd=path)
        if change in ("edit", "unwatched"):
            (path / "a.txt").write_text("changed\n", encoding="utf-8")
        else:
            (path / ("new.txt" if change == "new" else "build.log")).write_text("x", encoding="utf-8")
        again, found = cache.checkout("app", str(remote), sha)
        assert (again, found) == (path, sha) and (path / "a.txt").read_bytes() == original, change
        assert sorted(item.name for item in path.iterdir()) == [".git", ".gitignore", "a.txt"], change


def test_the_contracts_travel_with_the_package() -> None:
    setup = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]
    assert setup["package-dir"]["hydra_umc_developer_node.contracts"] == "contracts"
    assert "hydra_umc_developer_node.contracts" in setup["packages"]
    assert setup["package-data"]["hydra_umc_developer_node.contracts"] == ["*.json"]


def test_a_private_key_over_several_lines_is_masked(tmp_path: Path) -> None:
    assert "MIIEv" not in "".join(redact_lines(["before", *PEM, "after"]))
    script = "print(" + repr("\n".join(PEM)) + ")"
    (tmp_path / "t.py").write_text(script, encoding="utf-8")
    full = EcosystemCiFullSettings(tail_lines=20, max_output_bytes=100_000)
    outcome = plugin_full._execute({"argv": ["python", "t.py"]}, tmp_path, plugin_full.environment((), True), 30, full, None)  # noqa: SLF001
    assert outcome["status"] == "pass" and "MIIEv" not in "".join(outcome["lines"])


@pytest.mark.parametrize(("script", "status"), [
    ("print('BUILD_TEST=SKIPPED locked'); raise SystemExit(2)", "skipped"),
    ("raise SystemExit(2)", "fail"),
    ("print('BUILD_TEST=SKIPPED locked'); raise SystemExit(1)", "fail"),
])
def test_a_skipped_heavy_test_is_not_a_failure(tmp_path: Path, script: str, status: str) -> None:
    (tmp_path / "t.py").write_text(script, encoding="utf-8")
    full = EcosystemCiFullSettings(tail_lines=20, max_output_bytes=100_000)
    outcome = plugin_full._execute({"argv": ["python", "t.py"]}, tmp_path, plugin_full.environment((), True), 30, full, None)  # noqa: SLF001
    assert outcome["status"] == status


def test_the_documents_name_every_switch_and_the_one_way_out() -> None:
    contract = (ROOT / "docs" / "PANEL_CONTRACT.md").read_text(encoding="utf-8")
    assert all(f"`{name}`" in contract for name in Settings().switches())
    for page in ("SECURITY_MODEL.md", "ARCHITECTURE.md"):
        assert "panel push" in (ROOT / "docs" / page).read_text(encoding="utf-8"), page


def test_code_is_not_a_secret_and_a_secret_names_its_field() -> None:
    assert secret_field(json.dumps({"redactedLogExcerpts": ["def f(token: str)", "secret: null"]})) is None
    assert secret_field(json.dumps({"a": ["ok", "password=hunter2x"]})) == "$.a[1]"
    assert secret_field(json.dumps({"password": "hunter2x"})) == "$.password"
