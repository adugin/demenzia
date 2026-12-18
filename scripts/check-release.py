"""Read-only checks for a proposed DemenziaVPN release in a trusted local clone."""

import argparse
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


def check_tags(proposal: str, main: str) -> str | None:
    target, rc = version(proposal)
    tags = git("tag", "--list", "v[0-9]*").decode("ascii").splitlines()
    require("v" + proposal not in tags, "Tag already exists. Inspect for a partial or completed release.")
    published = {version(tag[1:]): tag for tag in tags}
    finals = [v for v, n in published if n == 0]
    previous = None
    if finals:
        latest = max(finals)
        previous = published[(latest, 0)]
        require(target > latest, "Version does not advance the last final release.")
        require(rev(f"refs/tags/{previous}^{{commit}}") == main, "Check main against the last final tag.")
    if rc:
        last = max((n for v, n in published if v == target), default=0)
        require(rc == last + 1, "Check the next RC number for this version.")
    return previous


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
    parser.add_argument("--version", required=True, help="Product version without v")
    parser.add_argument("--commit", required=True, help="Full tested commit ID")
    parser.add_argument("--refs", choices=["local", "origin"], default="local", help="Local refs only")
    parser.add_argument("--source", type=Path, help="Compare a prefixed source.tar with git archive")
    args = parser.parse_args()
    sha = args.commit
    require(re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha) is not None, "Use the full commit ID.")
    require(Path(os.fsdecode(git("rev-parse", "--show-toplevel").strip())).resolve() == ROOT, "Wrong clone.")
    require(git("rev-parse", "--is-shallow-repository").strip() == b"false", "Full history required.")
    require(not git("status", "--porcelain=v1", "-z", "--untracked-files=all"), "Working tree is not clean.")
    require(rev(sha + "^{commit}") == sha, "Expected the commit itself.")
    prefix = "refs/heads/" if args.refs == "local" else "refs/remotes/origin/"
    dev, main_ref = rev(prefix + "dev"), rev(prefix + "main")
    history = git("rev-list", "--first-parent", dev).splitlines()
    require(sha.encode() in history, "Candidate is not on the first-parent history of dev.")
    require(git("merge-base", main_ref, sha).strip() == main_ref.encode(), "Cannot fast-forward main.")
    previous = check_tags(args.version, main_ref)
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
    report = {
        "scope": "local_checks_only",
        "version": args.version,
        "proposed_tag": "v" + args.version,
        "previous_final": previous,
        "commit": sha,
        "tree": rev(sha + "^{tree}"),
        "refs": args.refs,
        "dev": dev,
        "main": main_ref,
        "later_first_parent_commits": history.index(sha.encode()),
        "tracked_files": len(names),
        "source_sha256": source,
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.TimeoutExpired, tarfile.TarError):
        raise SystemExit("Local check incomplete. Verify the inputs and tools privately.") from None
