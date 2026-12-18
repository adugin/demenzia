"""User-session desktop registry and direct-traffic launcher. Never run as root."""

import os
from pathlib import Path
import re
import subprocess
import sys

# systemd-run starts this module afresh with -I. The installer flattens both directories.
HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[1] / "shared/linux" if HERE.parts[-2:] == ("clients", "ubuntu") else HERE
sys.path.insert(0, str(SHARED))
import network
from profiles import PROFILES

SLICE = "demenzia.slice"


def group():
    return "/" + network.app_group(os.getuid())


def prepare():
    subprocess.run(["/usr/bin/systemctl", "--user", "start", SLICE], check=True, timeout=10)
    network.app_inode(os.getuid())


def active(profile):
    if profile not in PROFILES or not os.getuid():
        return False
    result = network.run(
        "/usr/bin/systemctl",
        "show",
        "--property=InvocationID",
        "--value",
        f"demenzia-client@{profile}.service",
        check=False,
    )
    invocation = result.stdout.strip()
    return bool(
        not result.returncode and invocation and network.app_marker(os.getuid(), invocation).is_file()
    )


def count_sockets():
    output = network.run("/usr/bin/ss", "-H4ntu", "--cgroup").stdout
    token = "cgroup:" + group() + "/"
    return sum(token in line for line in output.splitlines())


def registry():
    from gi.repository import Gio  # pyright: ignore[reportAttributeAccessIssue]  # loaded by GObject Introspection

    for app in Gio.AppInfo.get_all():
        if not isinstance(app, Gio.DesktopAppInfo) or not app.should_show():
            continue
        key, name = app.get_id(), app.get_display_name()
        if (
            not key
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9+_.-]{0,198}\.desktop", key)
            or key.lower() == "demenziavpn.desktop"
            or not name
            or not name.isprintable()
        ):
            continue
        reason = ""
        if app.get_boolean("DBusActivatable"):
            reason = "Запускается через D-Bus"
        if (
            app.get_string("X-Flatpak")
            or app.get_string("X-SnapInstanceName")
            or (app.get_filename() or "").startswith(("/var/lib/snapd/", "/var/lib/flatpak/"))
        ):
            reason = "Внешнее окружение запуска"
        yield app, dict(id=key, name=name[:96], reason=reason)


def catalog():
    return sorted((row for _, row in registry()), key=lambda a: (bool(a["reason"]), a["name"].casefold()))


def launch(key, profile):
    if not active(profile):
        raise ValueError("Для запуска нужен активный VPN с исключением для приложений")
    if not any(a["id"] == key and not a["reason"] for a in catalog()):
        raise ValueError("Эту программу нельзя запустить в отдельной группе")
    subprocess.run(
        [
            "/usr/bin/systemd-run",
            "--user",
            "--scope",
            "--slice=" + SLICE,
            "--collect",
            "--quiet",
            "--",
            "/usr/bin/python3",
            "-IB",
            str(Path(__file__).resolve()),
            key,
        ],
        timeout=15,
        check=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def start(key):
    if not os.getuid() or not Path("/proc/self/cgroup").read_text().startswith("0::" + group() + "/"):
        raise PermissionError("Запуск вне группы приложений запрещён")
    for app, row in registry():
        if row["id"] == key and not row["reason"]:
            if not app.launch([], None):
                raise RuntimeError("Программа не запущена")
            return
    raise ValueError("Приложение не найдено")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(2)
    start(sys.argv[1])
