"""Run the actual Git hook and scanner only in disposable repositories."""

import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
GIT = shutil.which("git")
CHECK = [sys.executable, "-IB", "scripts/check-repository.py"]
TOKEN = "ghp_" + hashlib.sha256(b"nonfunctional fixture").hexdigest()[:36]


def run(*args, success=True, payload=b""):
    result = subprocess.run(args, input=payload, capture_output=True, timeout=30, check=False)
    output = result.stdout + result.stderr
    assert TOKEN.encode() not in output, "Synthetic value escaped redaction"
    assert (result.returncode == 0) == success, output
    return output


@pytest.fixture(autouse=True)
def repository(tmp_path, monkeypatch):
    assert GIT
    for key in list(os.environ):
        if key.startswith(("GIT_", "GITLEAKS_")):
            monkeypatch.delenv(key)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("PATH", os.pathsep.join([str(Path(sys.executable).parent), os.environ["PATH"]]))
    monkeypatch.chdir(tmp_path)
    for name in (".gitattributes", ".gitignore", ".githooks/pre-commit", "scripts/check-repository.py"):
        Path(name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, name)
    run(GIT, "init", "-q", "-b", "dev")
    run(GIT, "config", "user.name", "Test")
    run(GIT, "config", "user.email", "qa@example.invalid")
    run(GIT, "add", ".")
    run(GIT, "add", "--chmod=+x", "--", ".githooks/pre-commit")
    run(GIT, "commit", "-qm", "clean")
    run(GIT, "config", "core.hooksPath", ".githooks")


def test_repository_requires_an_executable_hook_in_the_index():
    run(GIT, "update-index", "--chmod=-x", ".githooks/pre-commit")
    assert b"Keep the hook executable" in run(*CHECK, success=False)


@pytest.mark.parametrize(
    "name",
    [
        ".env",
        "shield.pass",
        "AdGuardHome.yaml",
        "SHA256SUMS",
        "SHA256SUMS.asc",
        "demenzia-0.1.0-b1-source.tar",
    ],
)
def test_hook_rejects_a_forced_private_or_generated_path(name):
    Path(name).write_text("unimportant\n")
    run(GIT, "add", "-f", "--", name)
    assert b"Tracked files match" in run(GIT, "hook", "run", "pre-commit", success=False)


def test_commit_scans_the_index_and_redacts_findings():
    path = Path("example.txt")
    path.write_text(f'token = "{TOKEN}"\n')
    run(GIT, "add", str(path))
    path.write_text("safe\n")
    assert b"leaks found: 1" in run(GIT, "commit", "-qm", "rejected", success=False)
    run(GIT, "add", str(path))
    path.write_text(f'token = "{TOKEN}"\n')
    run(GIT, "commit", "-qm", "clean index")
    run(*CHECK, "--history")


def test_history_scan_includes_removed_merge_only_secret():
    run(GIT, "switch", "-qc", "topic")
    run(GIT, "commit", "--allow-empty", "-qm", "side")
    run(GIT, "switch", "-q", "dev")
    run(GIT, "merge", "--no-ff", "--no-commit", "topic")
    path = Path("notes.txt")
    path.write_text(f'token = "{TOKEN}"\n')
    run(GIT, "add", str(path))
    # Simulate pre-existing history in the test repository.
    run(GIT, "-c", "core.hooksPath=unused", "commit", "-qm", "merge")
    path.write_text("safe\n")
    run(GIT, "add", str(path))
    run(GIT, "commit", "-qm", "clean up")
    assert b"leaks found:" in run(*CHECK, "--history", success=False)


def test_codex_stop_from_subdirectory_is_advisory_and_silent_on_success(monkeypatch):
    Path(".codex").mkdir()
    for name in ("hooks.json", "review.sh"):
        shutil.copy2(ROOT / ".codex" / name, ".codex")
    hook = json.loads(Path(".codex/hooks.json").read_text())["hooks"]["Stop"][0]["hooks"][0]
    command = shlex.split(hook["commandWindows"]) if os.name == "nt" else ["/bin/sh", "-c", hook["command"]]
    monkeypatch.chdir("scripts")
    payload = json.dumps({"last_assistant_message": TOKEN}).encode()
    assert run(*command, payload=payload) == b""
    Path("notes.txt").write_text("trailing spaces  \n")
    run(GIT, "add", "notes.txt")
    warning = json.loads(run(*command, payload=payload))
    assert set(warning) == {"systemMessage"}
