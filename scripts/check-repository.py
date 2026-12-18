"""Check Git paths and optionally scan staged changes or history for secrets."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]


def git(*args, data=None):
    return subprocess.run(
        ["git", *args],  # noqa: S607 - developer Git on PATH
        cwd=root,
        input=data,
        stdout=subprocess.PIPE,
        check=True,
    ).stdout


tracked = git("ls-files", "--cached", "--ignored", "--exclude-from=.gitignore", "-z")
if tracked:
    raise SystemExit("Tracked files match private or generated file patterns")
if not git("ls-files", "--stage", "--", ".githooks/pre-commit").startswith(b"100755 "):
    raise SystemExit("Keep the hook executable with git add --chmod=+x -- .githooks/pre-commit")

private = {
    ".env",
    ".npmrc",
    ".temp/local.txt",
    "deploy/.env",
    ".env.prod",
    ".ssh/config",
    "id_ed25519",
    "backup/server.conf",
    "endpoint.json",
    "credentials.json",
    "vpn/peer.pem",
    "secrets/key",
    "server.key",
    "local.pfx",
    "capture.pcapng",
    "session.log",
    "config.ovpn",
    "session.har",
    "bundle.tar.gz",
    "demenzia-0.1.0-b1-source.tar",
    "SHA256SUMS",
    "SHA256SUMS.asc",
    "project.bundle",
    "build/runtime/bin/openssl",
    "clients/ubuntu/__pycache__/client.pyc",
    "guest.dmz-access",
    "settings.dmz",
    "session.env",
    ".netrc",
    "settings.json",
    "server.json",
    "etc/demenzia/shield.pass",
    "dns/AdGuardHome.yaml",
    "run/demenzia-options-kuz.json",
    "run/demenzia_guard.owner",
    ".config/demenzia/known_hosts-node",
    "key.ppk",
    "tools/node_modules/package/index.js",
    "clients/ios/dev.mobileprovision",
    "clients/android/local.properties",
    "clients/android/signing.jks",
    "clients/windows/App.pfx",
    "clients/windows/App.pdb",
    "clients/qt/ui.rcc",
    ".venv/Scripts/python.exe",
}
public = {
    ".env.example",
    "shared/native/gost.cnf",
    "shared/native/pq.cnf",
    "pyproject.toml",
    "scripts/compile.sh",
    "tests/native/certificates.py",
    "docs/SECURITY.md",
    "contracts/settings-v1.schema.json",
    "tools/package-lock.json",
    "clients/ubuntu/router.lock",
    "clients/ubuntu/qtlib.lock",
    ".codex/hooks.json",
    ".githooks/pre-commit",
}
samples = "\0".join(sorted(private | public)) + "\0"
ignored = (
    git("-c", "core.excludesFile=", "check-ignore", "--no-index", "--stdin", "-z", data=samples.encode())
    .decode()
    .split("\0")
)
if set(filter(None, ignored)) != private:
    raise SystemExit("Review .gitignore: sample paths did not match the expected set")
print("Repository path checks passed")


def scan(mode: str, *options: str, target: Path = root) -> None:
    local = root / (".venv/Scripts/gitleaks.exe" if os.name == "nt" else ".venv/bin/gitleaks")
    binary = str(local) if local.is_file() else shutil.which("gitleaks")
    if not binary or subprocess.check_output([binary, "version"], text=True).strip() != "8.30.1":
        raise SystemExit("Install Gitleaks 8.30.1 as described in docs/QUALITY.md")
    result = subprocess.run(
        [binary, mode, "--redact=100", "--ignore-gitleaks-allow", "--no-banner", *options, str(target)],
        cwd=root,
        check=False,
    )
    if result.returncode:
        raise SystemExit("Gitleaks failed. Resolve findings locally. Never post the raw report.")


parser = argparse.ArgumentParser(description=__doc__)
choice = parser.add_mutually_exclusive_group()
choice.add_argument("--staged", action="store_true", help="scan the Git index delta before committing")
choice.add_argument("--history", action="store_true", help="scan all local refs and the complete index")
args = parser.parse_args()

if args.staged:
    scan("git", "--pre-commit", "--staged")
    try:
        git("diff", "--cached", "--check")
    except subprocess.CalledProcessError:
        raise SystemExit("Review git diff --cached --check locally") from None
elif args.history:
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise SystemExit("History scan requires a non-shallow clone")
    scan("git", "--log-opts=--all --full-history --diff-merges=separate --no-ext-diff --no-textconv")
    # Restrict the snapshot to the index. Never recursively scan a developer's working directory.
    with tempfile.TemporaryDirectory() as directory:
        git("checkout-index", "--all", "--prefix=" + Path(directory).as_posix() + "/")
        scan("dir", target=Path(directory))
