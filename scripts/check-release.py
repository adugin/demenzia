"""Read-only checks for a proposed DemenziaVPN release in a trusted local clone."""

import argparse
from datetime import date
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
NUMBER = r"(0|[1-9][0-9]*)"
VERSION = re.compile(rf"{NUMBER}\.{NUMBER}\.{NUMBER}(?:-rc\.([1-9][0-9]*))?")


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise SystemExit(reason)


def git(*args: str, data: bytes | None = None, allow_missing: bool = False) -> bytes:
    result = subprocess.run(
        ["git", "--no-optional-locks", "--no-replace-objects", "-c", "core.fsmonitor=false", *args],  # noqa: S607
        cwd=ROOT,
        input=data,
        capture_output=True,
        env={**os.environ, "GIT_ALLOW_PROTOCOL": "", "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"},
        timeout=90,
        check=False,
    )
    if result.returncode and not (allow_missing and result.returncode == 1):
        raise SystemExit("Git check failed. Inspect the local clone, refs and available objects.")
    return result.stdout


def rev(ref: str) -> str:
    return git("rev-parse", "--verify", "--end-of-options", ref).decode("ascii").strip()


def version(value: str) -> tuple[tuple[int, int, int], int]:
    match = VERSION.fullmatch(value)
    if not match:
        raise SystemExit("Expected X.Y.Z or X.Y.Z-rc.N without leading zeros, N >= 1.")
    major, minor, patch, rc = map(int, match.groups("0"))
    return (major, minor, patch), rc


# The first release was published before main acquired its one-commit history.
FIRST_TAG = "75d48a0eaa2c85faba00f4e8902cc4c6622dfec8"
FIRST_COMMIT = "9384bd0f9f3deab46b89c343ab329091e79fdf0c"
FIRST_SNAPSHOT = "8d3d07132384fdb47e825a12ac521166190440d1"


def full_id(sha: str) -> None:
    require(re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha) is not None, "Use the full commit ID.")


def contains(base: str, tip: str) -> bool:
    return git("merge-base", base, tip, allow_missing=True).strip() == base.encode()


def changelog(sha: str) -> list[str]:
    text = git("cat-file", "blob", sha + ":CHANGELOG.md").decode("utf-8").replace("\r\n", "\n")
    return re.split(r"^## ", text, flags=re.M)


def changed_paths(source: str, sha: str) -> bytes:
    return git(
        "diff-tree",
        "-r",
        "-z",
        "--no-renames",
        "--no-commit-id",
        "--name-only",
        "--ignore-submodules=none",
        source,
        sha,
        "--",
    )


def check_changelog(source: str, sha: str, release: str) -> None:
    require(
        changed_paths(source, sha) == b"CHANGELOG.md\0",
        "Only CHANGELOG.md may differ from the selected dev commit.",
    )
    require(git("ls-tree", sha, "--", "CHANGELOG.md").startswith(b"100644 blob "), "Check CHANGELOG.md mode.")
    sections = changelog(sha)
    text = "## ".join(sections)
    require(len(sections) >= 3 and sections[1].strip() == "Не выпущено", "Empty the Unreleased section.")
    heading, _, notes = sections[2].partition("\n")
    prefix = f"[{release}] - "
    stamp = heading.removeprefix(prefix)
    require(
        heading.startswith(prefix) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", stamp) is not None,
        "Expected the proposed version and ISO date first in CHANGELOG.md.",
    )
    try:
        date.fromisoformat(stamp)
    except ValueError:
        raise SystemExit("Invalid CHANGELOG.md date.") from None
    require(sum(s.startswith(f"[{release}]") for s in sections) == 1, "Duplicate changelog version.")
    body = re.sub(r"<!--.*?-->", "", notes, flags=re.S)
    require(
        any(
            re.search(r"[^\W_]", line)
            for line in body.splitlines()
            if not line.lstrip().startswith(("#", "["))
        ),
        "Missing release notes.",
    )
    link = f"[{release}]: https://github.com/adugin/demenzia/releases/tag/v{release}"
    require([s for s in text.splitlines() if s.startswith(f"[{release}]:")] == [link], "Check release link.")
    prior = changelog(source)[2:]
    require(
        len(sections) == len(prior) + 3 and "## ".join(sections[3:]).startswith("## ".join(prior).rstrip()),
        "Preserve earlier changelog entries and links.",
    )


def check_commit(
    sha: str, release: str, parent: str, history: list[str], expected: str | None = None
) -> None:
    fmt = "--format=%P%x00%s%x00%(trailers:key=Source-Commit,valueonly)"
    parents, title, source = (
        git("show", "--no-show-signature", "--no-notes", "-s", fmt, sha).decode().rstrip("\n").split("\0")
    )
    require(parents == parent, "Expected exactly the previous main as parent, or no parent for the root.")
    require(title == "release: DemenziaVPN " + release, "Check release commit subject.")
    full_id(source)
    require(expected is None or source == expected, "Source-Commit differs from the selected dev commit.")
    require(source in history, "Source-Commit is not on the first-parent history of dev.")
    if parent:
        require(contains(parent, source), "The source predates synchronization with main.")
    check_changelog(source, sha, release)


def check_history(main: str, history: list[str], finals: list[str]) -> None:
    merges = git(
        "log", "--first-parent", "--merges", "--no-notes", "--no-show-signature", "--format=%H %P", history[0]
    )
    sync: dict[str, tuple[str, str]] = {}
    for row in merges.decode("ascii").splitlines():
        parents = row.split()
        if len(parents) == 3:
            merge, first, second = parents
            sync[second] = (first, merge)
    commits = git("rev-list", "--reverse", main).decode("ascii").splitlines()
    require(len(commits) == len(finals), "Check main: expected one commit per final tag.")
    parent = ""
    for sha, tag in zip(commits, finals, strict=True):
        ref = "refs/tags/" + tag
        require(git("cat-file", "-t", ref).strip() == b"tag", "Expected an annotated final tag.")
        target = rev(ref + "^{commit}")
        if not parent and tag == "v0.1.0":
            require(
                sha == FIRST_SNAPSHOT
                and rev(ref) == FIRST_TAG
                and target == FIRST_COMMIT
                and target in history
                and rev(sha + "^{tree}") == rev(target + "^{tree}"),
                "Check the original v0.1.0 snapshot.",
            )
        else:
            require(target == sha, "Check main against the corresponding final tag.")
            check_commit(sha, tag[1:], parent, history)
        require(sha in sync, "Synchronize the final release into dev as a second parent.")
        before, after = sync[sha]
        if sha == FIRST_SNAPSHOT:
            require(not changed_paths(before, after), "The migration must preserve the dev tree.")
        else:
            require(changed_paths(before, after) == b"CHANGELOG.md\0", "Sync must update only CHANGELOG.md.")
            require(
                changelog(after)[2:] == changelog(sha)[2:], "Incomplete release entry in the sync commit."
            )
        parent = sha
    log = changelog(history[0])
    require(
        len(log) >= 3 and log[2].startswith(f"[{finals[-1][1:]}] - "),
        "Synchronize the latest CHANGELOG.md entry into dev.",
    )


def check_version(proposal: str, tags: list[str], finals: list[str]) -> None:
    target, rc = version(proposal)
    require("v" + proposal not in tags, "Tag already exists. Inspect for a partial or completed release.")
    require(target > version(finals[-1][1:])[0], "Version does not advance the last final release.")
    if rc:
        last = max((n for v, n in (version(t[1:]) for t in tags) if v == target), default=0)
        require(rc == last + 1, "Check the next RC number for this version.")


def check_source(path: Path, sha: str, names: set[bytes]) -> str:
    require(
        path.suffix == ".tar" and path.is_file() and not path.is_symlink(), "Expected a local source tar."
    )
    prefix = f"demenzia-{sha}/"
    canonical = git("archive", "--format=tar", "--prefix=" + prefix, sha)
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    require(digest == hashlib.sha256(canonical).hexdigest(), "Source differs from the local Git archive.")
    # Inspect only the regenerated archive. Never extract or execute the supplied file.
    with tarfile.open(fileobj=io.BytesIO(canonical), mode="r:") as archive:
        files = [m for m in archive if not m.isdir()]
        expected = {prefix.encode() + name for name in names}
        require(
            len(files) == len(expected)
            and all(m.isfile() for m in files)
            and {m.name.encode() for m in files} == expected,
            "Archive membership differs from the Git tree.",
        )
    return digest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--audit", action="store_true", help="Check the published main and dev history locally")
    mode.add_argument("--plan", action="store_true", help="Check the selected dev commit before preparation")
    mode.add_argument("--commit", help="Full SHA of the prepared release commit")
    parser.add_argument("--version", help="Product version without v")
    parser.add_argument("--from-dev", help="Full SHA selected on the first-parent history of dev")
    parser.add_argument("--refs", choices=["local", "origin"], default="local", help="Local refs only")
    parser.add_argument("--source", type=Path, help="Compare a prefixed source.tar with git archive")
    args = parser.parse_args()
    if args.audit:
        require(not (args.version or args.from_dev or args.source), "Use --audit with --refs only.")
    else:
        require(bool(args.version and args.from_dev), "Supply --version and --from-dev.")
        require(not (args.plan and args.source), "Archive checks require a prepared release commit.")
        version(args.version)
        full_id(args.from_dev)
        if args.commit is not None:
            full_id(args.commit)

    require(Path(os.fsdecode(git("rev-parse", "--show-toplevel").strip())).resolve() == ROOT, "Wrong clone.")
    require(git("rev-parse", "--is-shallow-repository").strip() == b"false", "Full history required.")
    require(not git("status", "--porcelain=v1", "-z", "--untracked-files=all"), "Working tree is not clean.")
    prefix = "refs/heads/" if args.refs == "local" else "refs/remotes/origin/"
    dev, main_ref = rev(prefix + "dev"), rev(prefix + "main")
    history = git("rev-list", "--first-parent", dev).decode("ascii").splitlines()
    tags = git("tag", "--list", "v[0-9]*").decode("ascii").splitlines()
    finals = sorted((t for t in tags if not version(t[1:])[1]), key=lambda t: version(t[1:]))
    require(bool(finals), "Fetch and verify the final tags before checking main.")
    check_history(main_ref, history, finals)
    report = {
        "scope": "local_checks_only",
        "stage": "history" if args.audit else "selection" if args.plan else "candidate",
        "refs": args.refs,
        "dev": dev,
        "main": main_ref,
        "previous_final": finals[-1],
        "finals": len(finals),
    }
    if args.audit:
        print(json.dumps(report, indent=2))
        return
    check_version(args.version, tags, finals)
    selected = args.from_dev
    require(selected in history, "Selection is not on the first-parent history of dev.")
    require(contains(main_ref, selected), "The selection predates synchronization with main.")
    sha = args.commit or selected
    if not args.plan:
        require(rev(sha + "^{commit}") == sha, "Expected the commit itself.")
        check_commit(sha, args.version, main_ref, history, selected)
    entries = git("ls-tree", "-r", "-z", sha).rstrip(b"\0").split(b"\0")
    require(
        all(e.startswith((b"100644 blob ", b"100755 blob ")) for e in entries), "Review non-file entries."
    )
    names = {e.split(b"\t", 1)[1] for e in entries}
    ignored = git(
        "-c",
        "core.excludesFile=",
        "check-ignore",
        "--no-index",
        "--stdin",
        "-z",
        data=b"\0".join(names) + b"\0",
        allow_missing=True,
    )
    require(not ignored, "Candidate contains ignored paths. Review privately.")
    source = check_source(args.source, sha, names) if args.source is not None else None
    report.update(
        {
            "version": args.version,
            "proposed_tag": "v" + args.version,
            "from_dev": selected,
            "commit": args.commit,
            "tree": rev(sha + "^{tree}"),
            "later_first_parent_commits": history.index(selected),
            "tracked_files": len(names),
            "source_sha256": source,
        }
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.TimeoutExpired, tarfile.TarError):
        raise SystemExit("Local check incomplete. Verify the inputs and tools privately.") from None
