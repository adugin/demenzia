"""One migration for the supported supervisor layouts, invoked only over administrative SSH."""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path("/opt/demenzia")
SOURCE = Path(__file__).resolve().parents[2]
DATA = Path("/var/lib/demenzia-upgrade")
UNITS = Path("/etc/systemd/system")
OWNER = ("kuz", "magma", "p1024", "x768")
FILES = ("daemon.py", "profiles.py", "network.py", "manage.py", "pairing.py", "devices.py")
PREVIOUS = (
    (
        "5f3df6f95a32f9611e8d8187231ebb6888fab29c4cc4f36ffbde0dfd5ad55351",
        "eda838427f526ea31aa257f6a2fce0e1781bedb06dfd0661dbb520c6fccab1b2",
        "a777ad240a08a021ba94a5c10bfa1816a1bc129b40965d142f506dc88a4e5754",
        "483b1d8b6c407c63ad31c1f6719e3352bd57042057d9fb47e001a4b292be260f",
    ),
    (
        "5e037987511706417ebeadc661c48ea3329b66c027d1f84e10fa60fd91097158",
        "b746482d036a1c5a9ba3707ec9472a74a43525a92682b769be927e91e40571cc",
        "816b084a21ceacb9d31b920cda3fe860616dc1973cb4ea981fb149570de868ac",
        "1f02a55639a2cd24d9dedfcb0ce6c3d05be5c58aa7f2dcccb83085475bf1f9e7",
    ),
)
SERVICES = {
    "demenzia-server@.service": "7c75948db2e5ffc76aa2fac78a4a4c5fa01299b14a5de8296d61e96d62ede04b",
    "demenzia-forward.service": "6023c21cd88a9d15a03769b48c466f7f29e48319bf57e6afdb14d2f6eca65770",
}


def digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Unexpected installation layout")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replace(path, data, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            os.fchmod(stream.fileno(), mode)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def call(*args):
    return subprocess.run(
        args, check=True, timeout=110, stdin=subprocess.DEVNULL, text=True, stdout=subprocess.PIPE
    ).stdout


def service(name):
    if name not in OWNER:
        raise ValueError("Unsupported profile")
    return f"demenzia-server@{name}.service"


def state(unit):
    return call("/usr/bin/systemctl", "show", "-p", "ActiveState", "--value", unit).strip()


def running():
    current = []
    for name in OWNER:
        status = state(service(name))
        if status == "active":
            current.append(name)
        elif status not in ("inactive", "failed"):
            raise RuntimeError("Busy service")
    return current


def switch(operation, names):
    if names:
        call("/usr/bin/systemctl", operation, *(service(n) for n in names))


def idle():
    for p in (46401, 46403, 46404, 46405):
        if call("/usr/bin/ss", "-Hnt", "state", "established", "sport", "=", ":" + str(p)).strip():
            raise RuntimeError("Active VPN connection")


def stop_services(names):
    switch("stop", names)
    # Wait for the previous shared forwarding policy to be removed before reusing its name.
    if names:
        call("/usr/bin/systemctl", "stop", "demenzia-forward.service")
    if running() or state("demenzia-forward.service") != "inactive":
        raise RuntimeError("Previous gateway still active")


def validate_installation():
    if ROOT.is_symlink() or any(digest(UNITS / name) != ref for name, ref in SERVICES.items()):
        raise ValueError("Unsupported gateway units")
    sources = {}
    for f in FILES:
        folder = "server/ubuntu" if f == "devices.py" else "shared/linux"
        data = (SOURCE / folder / f).read_bytes()
        compile(data, f, "exec")
        sources[f] = data
    if all(
        (ROOT / f).is_file() and digest(ROOT / f) == hashlib.sha256(data).hexdigest()
        for f, data in sources.items()
    ):
        return {}
    if (
        any((ROOT / f).exists() or (ROOT / f).is_symlink() for f in FILES[4:])
        or tuple(digest(ROOT / f) for f in FILES[:4]) not in PREVIOUS
    ):
        raise ValueError("Unsupported or modified gateway")
    return sources


def check(record):
    call("/usr/sbin/sshd", "-t")
    if running() != record["profiles"] or any(digest(ROOT / k) != v for k, v in record["target"].items()):
        raise RuntimeError("Updated components failed verification")


def restore(record):
    stop_services(record["profiles"])
    for f in FILES[:4]:
        replace(ROOT / f, (DATA / f).read_bytes(), 0o644)
    for f in FILES[4:]:
        (ROOT / f).unlink(missing_ok=True)
    switch("start", record["profiles"])
    if running() != record["profiles"]:
        raise RuntimeError("Recovery incomplete")
    (DATA / "pending.json").replace(DATA / "rolled-back.json")


def migrate(token):
    pending = DATA / "pending.json"
    if pending.exists():
        raise RuntimeError("Unconfirmed update exists")
    call("/usr/sbin/sshd", "-t")
    sources = validate_installation()
    if not sources:
        return
    record = dict(
        token=token, profiles=running(), target={f: hashlib.sha256(b).hexdigest() for f, b in sources.items()}
    )
    idle()
    for f in FILES[:4]:
        replace(DATA / f, (ROOT / f).read_bytes())
    script = DATA / "upgrade.py"
    replace(script, Path(__file__).read_bytes())
    name = "demenzia-upgrade-" + token
    call(
        "/usr/bin/systemd-run",
        "--on-active=5min",
        "--timer-property=AccuracySec=1s",
        "--unit=" + name,
        "/usr/bin/python3",
        "-IB",
        str(script),
        "rollback",
        token,
    )
    if state(name + ".timer") != "active":
        raise RuntimeError("Recovery timer unavailable")
    idle()
    replace(pending, json.dumps(record).encode())
    try:
        stop_services(record["profiles"])
        for f, data in sources.items():
            replace(ROOT / f, data, 0o644)
        switch("start", record["profiles"])
        check(record)
    except BaseException:
        restore(record)
        raise


def finish(operation, token):
    pending = DATA / "pending.json"
    record = json.loads(pending.read_bytes()) if pending.exists() else {}
    if not record or record["token"] != token:
        if operation == "rollback":
            return
        raise RuntimeError("No matching update")
    if operation == "rollback":
        restore(record)
        return
    if operation != "commit":
        raise ValueError("Bad operation")
    check(record)
    name = "demenzia-upgrade-" + token + ".timer"
    if state(name) != "active":
        raise RuntimeError("Rollback has already started")
    # Both paths hold the same flock. A queued rollback must observe the commit.
    pending.replace(DATA / "committed.json")
    call("/usr/bin/systemctl", "stop", name)


if __name__ == "__main__":
    action, ticket = sys.argv[1:]
    if os.geteuid() or not re.fullmatch("[a-f0-9]{32}", ticket):
        raise PermissionError()
    os.umask(0o077)
    DATA.mkdir(mode=0o700, exist_ok=True)
    if DATA.is_symlink() or DATA.stat().st_uid or DATA.stat().st_mode & 0o077:
        raise PermissionError()
    with open("/run/demenzia-admin.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if action == "apply":
            migrate(ticket)
        else:
            finish(action, ticket)
