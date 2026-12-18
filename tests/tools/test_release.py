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


CHANGELOG = Path("CHANGELOG.md")


def notes(proposal):
    old = CHANGELOG.read_text(encoding="utf-8")
    heading = "## Не выпущено"
    previous = old[old.find("\n## [") :] if "\n## [" in old else "\n"
    return (
        f"# История изменений\n\n{heading}\n\n## [{proposal}] - 2026-12-18\n\n"
        f"### Исправления\n\n- Исправлен запуск.{previous}"
        f"\n[{proposal}]: https://github.com/adugin/demenzia/releases/tag/v{proposal}\n"
    )


def record(source, proposal, edit=None):
    content = notes(proposal)
    CHANGELOG.write_bytes((edit(content) if edit else content).encode("utf-8"))
    git("add", "CHANGELOG.md")
    git("commit", "-qm", f"release: DemenziaVPN {proposal}", "-m", f"Source-Commit: {source}")
    return git("rev-parse", "HEAD")


def prepare(source, proposal="0.1.0", edit=None):
    git("switch", "-qc", f"release/{proposal}", "main")
    git("merge", "--squash", source)
    assert git("write-tree") == git("rev-parse", source + "^{tree}")
    return record(source, proposal, edit)


def synchronize(sha, *, pending=""):
    git("switch", "-q", "dev")
    git("merge", "--no-ff", "--no-commit", "-s", "ours", sha)
    git("restore", "--source=" + sha, "--staged", "--worktree", "--", "CHANGELOG.md")
    if pending:
        text = CHANGELOG.read_text(encoding="utf-8").replace(
            "## Не выпущено", f"## Не выпущено\n\n- {pending}"
        )
        CHANGELOG.write_text(text, encoding="utf-8")
        git("add", "CHANGELOG.md")
    git("diff", "--cached", "--exit-code", "HEAD", "--", ".", ":(exclude)CHANGELOG.md")
    git("commit", "-qm", "sync release")


def isolate(monkeypatch, directory):
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.chdir(directory)


@pytest.fixture(scope="module")
def seed(tmp_path_factory):
    directory = tmp_path_factory.mktemp("seed")
    with pytest.MonkeyPatch.context() as patch:
        isolate(patch, directory)
        git("init", "-q", "-b", "dev")
        git("config", "user.name", "Test")
        git("config", "user.email", "qa@example.invalid")
        Path("scripts").mkdir()
        shutil.copy2(ROOT / "scripts/check-release.py", "scripts")
        Path(".gitignore").write_text("dist/\n*.private\n")
        CHANGELOG.write_text("# История изменений\n\n## Не выпущено\n", encoding="utf-8")
        git("add", "scripts", ".gitignore", "CHANGELOG.md")
        source = commit("LICENSE")
        git("switch", "-q", "--orphan", "main")
        git("restore", "--source=" + source, "--staged", "--worktree", "--", ":/")
        record(source, "0.0.1")
        git("tag", "-a", "v0.0.1", "-m", "first release")
        git("switch", "-q", "dev")
        git("merge", "--allow-unrelated-histories", "--no-ff", "--no-commit", "-s", "ours", "main")
        git("restore", "--source=main", "--staged", "--worktree", "--", "CHANGELOG.md")
        git("commit", "-qm", "sync initial release")
        commit("file with spaces")
    return directory


@pytest.fixture
def candidate(seed, tmp_path, monkeypatch):
    shutil.copytree(seed, tmp_path, dirs_exist_ok=True)
    isolate(monkeypatch, tmp_path)
    return git("rev-parse", "dev")


def check(*options, error=None):
    args = [sys.executable, "-IB", "scripts/check-release.py"]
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
    Path("dist").mkdir(exist_ok=True)
    path = Path("dist/source.tar")
    git("archive", "--format=tar", "--prefix=demenzia-" + sha + "/", "--output=" + str(path), sha)
    return path


def run(sha, proposal="0.1.0", *options, prepared=None, error=None):
    mode = ["--plan"] if prepared is None else ["--commit", prepared]
    return check("--version", proposal, "--from-dev", sha, *mode, *options, error=error)


def test_earlier_candidate_and_exact_tar(candidate):
    main = git("rev-parse", "main")
    tip = commit("later")
    rc = "0.1.0-rc.1"
    plan = run(candidate, rc)
    assert plan["stage"] == "selection" and plan["commit"] is None
    run(candidate, rc, "--source", str(archive(candidate)), error="prepared release")
    sha = prepare(candidate, rc)
    run(candidate, rc, "--source", str(archive(candidate)), prepared=sha, error="Source differs")
    path = archive(sha)
    result = run(candidate, rc, "--source", str(path), prepared=sha)
    assert result["scope"] == "local_checks_only" and result["stage"] == "candidate"
    assert (result["commit"], result["from_dev"], result["dev"], result["main"]) == (
        sha,
        candidate,
        tip,
        main,
    )
    assert result["tracked_files"] == 5
    assert result["later_first_parent_commits"] == 1
    assert result["source_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert result["proposed_tag"] == "v0.1.0-rc.1" and result["previous_final"] == "v0.0.1"
    with path.open("ab") as stream:
        stream.write(PRIVATE_FILENAME.encode())
    run(candidate, rc, "--source", str(path), prepared=sha, error="Source differs")
    git("tag", "-a", "v" + rc, sha, "-m", "RC")
    assert check("--audit")["main"] == main
    run(candidate, prepared=sha, error="subject")


def test_export_ignore_cannot_silently_omit_tracked_files(candidate):
    Path(".gitattributes").write_text("LICENSE export-ignore\n")
    git("add", ".gitattributes")
    selected = commit("new")
    sha = prepare(selected)
    run(selected, "0.1.0", "--source", str(archive(sha)), prepared=sha, error="membership differs")


def test_version_order_and_partial_publication(candidate):
    git("tag", "-a", "v0.10.0-rc.1", candidate, "-m", "RC")
    run(candidate, "0.0.0", error="does not advance")
    run(candidate, "0.10.0-rc.1", error="already exists")
    run(candidate, "0.10.0-rc.3", error="next RC")
    result = run(candidate, "0.10.0-rc.2")
    assert result["previous_final"] == "v0.0.1" and result["source_sha256"] is None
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
    run(candidate, error="Check main")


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


def test_two_finals_keep_development_out_of_main(candidate):
    initial = git("rev-parse", "main")
    pending = "Ещё не опубликовано"
    text = CHANGELOG.read_text(encoding="utf-8").replace("## Не выпущено", f"## Не выпущено\n\n- {pending}")
    CHANGELOG.write_text(text, encoding="utf-8")
    git("add", "CHANGELOG.md")
    tip = commit("later")
    first = prepare(candidate)
    run(candidate, prepared=first)
    git("tag", "-a", "v0.1.0", first, "-m", "first")
    git("switch", "-q", "main")
    git("merge", "--ff-only", first)
    check("--audit", error="Synchronize")
    synchronize(first, pending=pending)
    assert pending not in git("show", "main:CHANGELOG.md")
    assert pending in git("show", "dev:CHANGELOG.md")
    synced = git("rev-parse", "dev")
    assert Path("later").is_file()
    assert git("rev-parse", "dev^1") == tip
    assert git("merge-base", "dev", "main") == first
    run(tip, "0.1.1", error="predates synchronization")
    patch = commit("fix")
    second = prepare(patch, "0.1.1")
    run(patch, "0.1.1", prepared=second)
    git("tag", "-a", "v0.1.1", second, "-m", "patch")
    git("switch", "-q", "main")
    git("merge", "--ff-only", second)
    synchronize(second)
    assert git("rev-list", "main").splitlines() == [second, first, initial]
    assert git("rev-list", "--first-parent", "dev").splitlines()[1:4] == [patch, synced, tip]
    assert git("diff", "--name-only", patch, second) == "CHANGELOG.md"
    assert git("show", "main:CHANGELOG.md").count("## [") == 3
    assert check("--audit")["finals"] == 3


@pytest.mark.parametrize(
    ("before", "after", "reason"),
    [
        ("## Не выпущено", "## Не выпущено\n\n- Новое", "Unreleased"),
        ("## [0.1.0]", "## [0.1.1]", "proposed version"),
        ("2026-12-18", "2026-02-30", "Invalid CHANGELOG"),
        ("- Исправлен запуск.", "<!-- пусто -->", "Missing release notes"),
        ("## [0.0.1]", "## [0.1.0]", "Duplicate changelog"),
        ("tag/v0.1.0", "tag/v0.0.1", "Check release link"),
        ("tag/v0.0.1", "tag/v0.1.0", "Preserve earlier"),
    ],
)
def test_changelog_is_checked_in_the_release_tree(candidate, before, after, reason):
    sha = prepare(candidate, edit=lambda text: text.replace(before, after, 1))
    git("switch", "-q", "dev")
    run(candidate, prepared=sha, error=reason)


def test_candidate_identity_and_provenance(candidate):
    run(candidate, prepared=candidate, error="parent")
    tip = commit("later")
    sha = prepare(candidate)
    run(tip, prepared=sha, error="Source-Commit")
    git("commit", "--amend", "-qm", "release: DemenziaVPN 0.1.0")
    run(candidate, prepared=git("rev-parse", "HEAD"), error="full commit ID")
    git("commit", "--amend", "-qm", "fix: intermediate", "-m", f"Source-Commit: {candidate}")
    run(candidate, prepared=git("rev-parse", "HEAD"), error="subject")


def test_candidate_cannot_change_code_or_import_dev_history(candidate):
    sha = prepare(candidate)
    Path("LICENSE").write_text("different\n")
    git("commit", "-qa", "--amend", "--no-edit")
    run(candidate, prepared=git("rev-parse", "HEAD"), error="Only CHANGELOG.md")
    git("switch", "-qc", "merge", "main")
    git("merge", "--no-ff", "--no-commit", candidate)
    merged = record(candidate, "0.1.0")
    assert git("rev-parse", merged + "^{tree}") == git("rev-parse", sha + "^{tree}")
    run(candidate, prepared=merged, error="parent")


def test_tag_identity_and_incomplete_history(candidate):
    sha = prepare(candidate)
    git("switch", "-q", "main")
    git("merge", "--ff-only", sha)
    git("tag", "v0.1.0", sha)
    check("--audit", error="annotated")
    git("tag", "-d", "v0.1.0")
    git("tag", "-a", "v0.1.0", candidate, "-m", "wrong tag target")
    check("--audit", error="corresponding final tag")


def test_crlf_changelog_in_a_git_blob(candidate):
    sha = prepare(candidate, edit=lambda text: text.replace("\n", "\r\n"))
    run(candidate, prepared=sha)


def test_development_must_keep_the_published_entry(candidate):
    CHANGELOG.write_text("# История изменений\n\n## Не выпущено\n", encoding="utf-8")
    git("commit", "-qam", "drop entry")
    check("--audit", error="Synchronize the latest CHANGELOG.md")


@pytest.mark.parametrize(
    ("path", "error"), [("LICENSE", "Sync must update only"), ("CHANGELOG.md", "Incomplete release entry")]
)
def test_audit_rejects_sync_that_changed_code_or_lost_notes(candidate, path, error):
    release = prepare(candidate)
    git("tag", "-a", "v0.1.0", release, "-m", "final")
    git("switch", "-q", "main")
    git("merge", "--ff-only", release)
    synchronize(release)
    Path(path).write_text("unapproved changes\n")
    git("commit", "--amend", "-qa", "--no-edit")
    check("--audit", error=error)
