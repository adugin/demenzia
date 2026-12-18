"""Exercise the release helper with real, disposable Git repositories."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
GIT = shutil.which("git")
PRIVATE_FILENAME = "do-not-emit-this-name.private"


def git(*args):
    assert GIT
    return subprocess.check_output([GIT, *args], timeout=20).strip().decode()


def commit(name):
    Path(name).write_text("sample\n")
    git("add", "--", name)
    git("commit", "-qm", "sample")
    return git("rev-parse", "HEAD")


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.chdir(tmp_path)
    git("init", "-q", "-b", "dev")
    git("config", "user.name", "Test")
    git("config", "user.email", "qa@example.invalid")
    Path("scripts").mkdir()
    shutil.copy2(ROOT / "scripts/check-release.py", "scripts")
    Path(".gitignore").write_text("dist/\n*.private\n")
    git("add", "scripts", ".gitignore")
    commit("LICENSE")
    git("branch", "main")
    return commit("file with spaces")


def run(sha, proposal="0.1.0", *options, error=None):
    args = [sys.executable, "-IB", "scripts/check-release.py", "--commit", sha, "--version", proposal]
    before = git("show-ref"), git("status", "--porcelain")
    result = subprocess.run([*args, *options], capture_output=True, timeout=35, check=False)
    assert (git("show-ref"), git("status", "--porcelain")) == before
    assert PRIVATE_FILENAME.encode() not in result.stdout + result.stderr
    if error:
        assert result.returncode and error.encode() in result.stderr and not result.stdout, result.stderr
        return None
    assert result.returncode == 0 and not result.stderr, result.stderr
    return json.loads(result.stdout)


def archive(sha):
    Path("dist").mkdir()
    path = Path("dist/source.tar")
    git("archive", "--format=tar", "--prefix=demenzia-" + sha + "/", "--output=" + str(path), sha)
    return path


def test_earlier_candidate_and_exact_tar(candidate):
    path = archive(candidate)
    tip = commit("later")
    result = run(candidate, "0.1.0-rc.1", "--source", str(path))
    assert result["scope"] == "local_checks_only"
    assert (result["commit"], result["dev"], result["main"]) == (candidate, tip, git("rev-parse", "main"))
    assert result["tracked_files"] == 4
    assert result["later_first_parent_commits"] == 1
    assert result["source_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert result["proposed_tag"] == "v0.1.0-rc.1" and result["previous_final"] is None
    with path.open("ab") as stream:
        stream.write(PRIVATE_FILENAME.encode())
    run(candidate, "0.1.0-rc.1", "--source", str(path), error="Source differs")


def test_export_ignore_cannot_silently_omit_tracked_files(candidate):
    Path(".gitattributes").write_text("LICENSE export-ignore\n")
    git("add", ".gitattributes")
    sha = commit("new")
    run(sha, "0.1.0", "--source", str(archive(sha)), error="membership differs")


def test_version_order_and_partial_publication(candidate):
    git("tag", "-a", "v0.9.0", "main", "-m", "previous")
    git("tag", "v0.10.0-rc.1", candidate)
    run(candidate, "0.8.1", error="does not advance")
    run(candidate, "0.10.0-rc.1", error="already exists")
    run(candidate, "0.10.0-rc.3", error="next RC")
    result = run(candidate, "0.10.0-rc.2")
    assert result["previous_final"] == "v0.9.0" and result["source_sha256"] is None
    assert run(candidate, "0.10.0")["proposed_tag"] == "v0.10.0"
    git("tag", "-a", "v0.10.0", candidate, "-m", "partial")
    run(candidate, "0.10.1", error="Check main")


@pytest.mark.parametrize("proposal", ["v0.1.0", "1.0.0-rc.0", "01.1.0", "1.0", "1.0.0+42"])
def test_non_project_versions_are_rejected(candidate, proposal):
    run(candidate, proposal, error="Expected X.Y.Z")


def test_hidden_or_uncommitted_inputs_are_not_reported(candidate):
    Path(PRIVATE_FILENAME).write_text("dummy")
    git("add", "-f", "--", PRIVATE_FILENAME)
    run(candidate, error="not clean")
    git("commit", "-qm", "ignored input")
    run(git("rev-parse", "HEAD"), error="ignored paths")
    Path("loose").write_text("dirty")
    run(candidate, error="not clean")


def test_branch_history_and_pinned_commit(candidate):
    run(candidate[:12], error="full commit ID")
    git("switch", "-q", "-c", "feature/topic")
    topic = commit("topic")
    git("switch", "-q", "dev")
    git("merge", "--no-ff", "-qm", "integration", "feature/topic")
    run(topic, error="first-parent")
    git("switch", "-q", "main")
    commit("diverged")
    run(candidate, error="fast-forward")


def test_cached_origin_refs_are_explicit(candidate):
    git("update-ref", "refs/remotes/origin/dev", candidate)
    git("update-ref", "refs/remotes/origin/main", git("rev-parse", "main"))
    new = commit("not published")
    assert run(candidate, "0.1.0", "--refs", "origin")["dev"] == candidate
    run(new, "0.1.0", "--refs", "origin", error="first-parent")
    assert run(new)["dev"] == new


def test_shallow_history_stops_preparation(candidate):
    Path(".git/shallow").write_text(candidate + "\n")
    run(candidate, error="Full history")
