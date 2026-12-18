"""Real user manager and GIO desktop launch with a harmless, private loopback fixture."""

import os
from pathlib import Path
import socket
import sys
import tempfile
import time
from unittest.mock import patch


def fixture(directory):
    with socket.create_connection(("127.0.0.1", int((directory / "port").read_text())), timeout=5) as conn:
        conn.sendall(Path("/proc/self/cgroup").read_bytes())
        conn.settimeout(8)
        conn.recv(1)


def check(directory):
    path = directory / "applications"
    path.mkdir()
    os.environ["XDG_DATA_HOME"] = str(directory)
    os.environ["XDG_DATA_DIRS"] = str(directory / "empty")
    ROOT = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(ROOT / path) for path in ("shared/linux", "clients/ubuntu")]
    import applications

    program = f'"/usr/bin/python3" -IB "{Path(__file__).resolve()}" --fixture "{directory}"'
    entry = "[Desktop Entry]\nName=Example\nType=Application\nExec=" + program + "\n"
    key = "org.demenzia.Fixture.desktop"
    (path / key).write_text(entry)
    (path / "org.demenzia.DBus.desktop").write_text(entry + "DBusActivatable=true\n")
    (path / "not-shown.desktop").write_text(entry + "NoDisplay=true\n")
    entries = {row["id"]: row for row in applications.catalog()}
    assert not entries[key]["reason"] and entries["org.demenzia.DBus.desktop"]["reason"]
    assert "not-shown.desktop" not in entries
    applications.prepare()
    with socket.socket() as server, patch.object(applications, "active", return_value=True):
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        server.settimeout(8)
        (directory / "port").write_text(str(server.getsockname()[1]))
        before = applications.count_sockets()
        for invalid in ("org.demenzia.DBus.desktop", "../bad", "/bin/false", "--help"):
            try:
                applications.launch(invalid, "kuz")
            except ValueError:
                pass
            else:
                raise AssertionError(invalid)
        applications.launch(key, "kuz")
        with server.accept()[0] as conn:
            conn.settimeout(5)
            cg = conn.recv(2048).decode()
            assert cg.startswith("0::" + applications.group() + "/")
            assert applications.count_sockets() > before
            conn.sendall(b"X")
        time.sleep(0.12)
    print("GIO registry, systemd user scope and real socket attribution OK")


if __name__ == "__main__":
    if not os.geteuid():
        raise SystemExit("Requires an ordinary user session")
    if sys.argv[1:2] == ["--fixture"]:
        fixture(Path(sys.argv[2]))
    else:
        with tempfile.TemporaryDirectory() as base:
            check(Path(base))
