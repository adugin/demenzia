"""Check tracked paths and ignore patterns without reading local credentials."""

from pathlib import Path
import subprocess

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

private = {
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
    "project.bundle",
    "build/runtime/bin/openssl",
    "clients/ubuntu/__pycache__/client.pyc",
    "guest.dmz-access",
    "settings.dmz",
}
public = {
    "shared/native/gost.cnf",
    "shared/native/pq.cnf",
    "pyproject.toml",
    "scripts/compile.sh",
    "tests/native/certificates.py",
    "docs/SECURITY.md",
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
