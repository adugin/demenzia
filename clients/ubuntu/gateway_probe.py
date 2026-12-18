"""Read-only bootstrap probe sent over an already verified SSH session."""

import json
import os
from pathlib import Path
import platform
import subprocess


def state():
    if os.geteuid():
        raise PermissionError("Administrative access required")
    subprocess.run(["/usr/sbin/sshd", "-t"], check=True, timeout=10)
    base = Path("/opt/demenzia")
    registry = Path("/etc/demenzia/server")
    needed = [
        base / path
        for path in (
            "manage.py",
            "profiles.py",
            "network.py",
            "daemon.py",
            "bin/demenzia-transport",
            "bin/demenzia-certcheck",
            "bin/openssl",
            "lib/libssl.so.3",
            "lib/libcrypto.so.3",
        )
    ]
    needed += [
        Path("/etc/systemd/system", unit) for unit in ("demenzia-server@.service", "demenzia-forward.service")
    ]
    installed = all(f.is_file() for f in needed) and registry.is_dir()
    partial = not installed and (registry.exists() or base.exists())
    shield = (base / "shield.py").is_file() and (base / "bin/AdGuardHome").is_file()
    services = {}
    for name in ("kuz", "magma", "p1024", "x768", "shield"):
        unit = "demenzia-shield" if name == "shield" else "demenzia-server@" + name
        proc = subprocess.run(
            ["/usr/bin/systemctl", "is-active", unit + ".service"], capture_output=True, timeout=8, text=True
        )
        ready = (
            shield
            if name == "shield"
            else all((registry / name / f).is_file() for f in ("key.pem", "local.pem", "peer.pem"))
        )
        services[name] = {"registered": ready, "active": proc.stdout.strip() == "active"}
    release = platform.freedesktop_os_release()
    return {
        "installed": installed,
        "partial": partial,
        "services": services,
        "devices": installed and (base / "devices.py").is_file(),
        "os": release.get("ID", ""),
        "version": release.get("VERSION_ID", ""),
        "arch": platform.machine(),
        "tun": Path("/dev/net/tun").is_char_device(),
        "systemd": Path("/run/systemd/system").is_dir(),
    }


if __name__ == "__main__":
    print(json.dumps(state()))
