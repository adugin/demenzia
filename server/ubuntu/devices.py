"""Manage a bounded set of public client pins behind the administrative SSH session."""

import errno
import json
from pathlib import Path
import socket
import subprocess
import tempfile
from typing import TypedDict

import pairing
from profiles import ETC, GUEST_CHANNELS, PROFILES, guest_name


def unit(channel):
    return f"demenzia-server@{guest_name(channel)}.service"


def timer(device):
    return "demenzia-guest-" + pairing.device_id(device)


def call(*args, check=True):
    return subprocess.run(
        args,
        check=check,
        timeout=100,
        stdin=subprocess.DEVNULL,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def active(name):
    proc = call("/usr/bin/systemctl", "is-active", name, check=False)
    if proc.returncode not in (0, 3, 4):
        raise RuntimeError("Не удалось проверить службу")
    return proc.stdout.strip() == "active"


def ssh_ports(port):
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Проверьте порт SSH")
    config = call("/usr/sbin/sshd", "-T").stdout
    ports = {int(line.split()[1]) for line in config.splitlines() if line.startswith("port ")}
    if not ports:
        raise RuntimeError("Не удалось проверить порты SSH")
    return ports | {port}


def available(port):
    with socket.socket() as sock:
        try:
            sock.bind(("0.0.0.0", port))  # noqa: S104 - test availability on all gateway interfaces
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
            return False
    return True


class Device(TypedDict):
    id: str
    profile: str
    channel: int
    name: str


def records(root) -> dict[str, Device]:
    rows: dict[str, Device] = {}
    for channel in GUEST_CHANNELS:
        path = root / guest_name(channel)
        if path.exists():
            link = json.loads((path / "link.json").read_bytes())
            device = pairing.device_id(link["id"])
            if device in rows or link["profile"] not in PROFILES:
                raise ValueError("Повреждён реестр устройств")
            rows[device] = Device(
                id=device, profile=link["profile"], channel=channel, name=pairing.label(link["name"])
            )
    return rows


def issue(root, packet, name, port) -> Device:
    pairing.validate(packet, "request")
    device = pairing.certificate_id(packet["cert"])
    if (root / "revoked" / device).exists():
        raise ValueError("Доступ отозван. Создайте новый запрос на устройстве")
    existing = records(root)
    if device in existing:
        if existing[device]["profile"] != packet["profile"]:
            raise ValueError("Этот сертификат уже привязан к другому профилю")
        return existing[device]
    profile = PROFILES[packet["profile"]]
    profile.validate_cert(packet["cert"], "client")
    link = dict(id=device, name=pairing.label(name), profile=packet["profile"])
    excluded = ssh_ports(port)
    for channel in GUEST_CHANNELS:
        path = root / guest_name(channel)
        listen = profile.guest(channel).port
        if path.exists() or listen in excluded or not available(listen):
            continue
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            stage = Path(tmp) / "device"
            profile.identity(stage, "server")
            (stage / "peer.pem").write_text(packet["cert"], encoding="ascii")
            (stage / "link.json").write_text(json.dumps(link), encoding="ascii")
            profile.check_installed(stage, "server")
            stage.rename(path)
        return Device(id=device, profile=packet["profile"], channel=channel, name=link["name"])
    raise ValueError("Все гостевые каналы заняты. Отзовите ненужный доступ")


def stop(row):
    # Never act on a stale channel number supplied by the GUI.
    service = unit(row["channel"])
    call("/usr/bin/systemctl", "stop", service)
    if active(service):
        raise RuntimeError("Служба устройства не остановлена")
    rollback = timer(row["id"]) + ".timer"
    if active(rollback):
        call("/usr/bin/systemctl", "stop", rollback)


def start(row, port):
    service, rollback = unit(row["channel"]), timer(row["id"])
    listen = PROFILES[row["profile"]].guest(row["channel"]).port
    if listen in ssh_ports(port):
        raise ValueError("Порт устройства совпадает с портом SSH")
    if active(rollback + ".timer"):
        raise ValueError("Предыдущая проверка ещё выполняется. Дождитесь отката")
    if active(service):
        return False
    call(
        "/usr/bin/systemd-run",
        "--on-active=5min",
        "--collect",
        "--unit=" + rollback,
        "/usr/bin/systemctl",
        "stop",
        service,
    )
    try:
        call("/usr/bin/systemctl", "start", service)
    except Exception:
        stop(row)
        raise
    return True


def control(data):
    root = ETC / "server"
    if not root.is_dir() or not isinstance(data, dict):
        raise ValueError("Ожидается установленный сервер")
    action = data.get("action")
    if action == "list" and len(data) == 1:
        return {"devices": [dict(row, active=active(unit(row["channel"]))) for row in records(root).values()]}
    if action == "issue" and set(data) == {"action", "request", "name", "port"}:
        row = issue(root, data["request"], data["name"], data["port"])
    else:
        fields = {"action", "id", "port"} if action == "start" else {"action", "id"}
        if action not in ("start", "code", "confirm", "stop", "revoke") or set(data) != fields:
            raise ValueError("Неизвестная операция с устройством")
        row = records(root).get(pairing.device_id(data["id"]))
        if not row:
            raise ValueError("Устройство больше не зарегистрировано")
    path = root / guest_name(row["channel"])
    if action in ("stop", "revoke"):
        stop(row)
        if action == "revoke":
            # Atomic retirement prevents replay and releases the channel. Keep only the ID.
            retired = root / "revoked" / row["id"]
            retired.parent.mkdir(exist_ok=True, mode=0o700)
            path.rename(retired)
            for file in ("key.pem", "local.pem", "peer.pem", "link.json"):
                (retired / file).unlink(missing_ok=True)
        return {}
    if action == "confirm":
        rollback = timer(row["id"]) + ".timer"
        if not active(rollback) or not active(unit(row["channel"])):
            raise RuntimeError("Служба не запущена или истёк таймер восстановления")
        call("/usr/bin/systemctl", "stop", rollback)
        if not active(unit(row["channel"])):
            raise RuntimeError("Служба устройства остановилась")
        return {}
    profile = PROFILES[row["profile"]]
    profile.check_installed(path, "server")
    if pairing.certificate_id((path / "peer.pem").read_text("ascii")) != row["id"]:
        raise ValueError("Сертификат устройства изменился")
    cert = (path / "local.pem").read_text("ascii")
    pending = start(row, data["port"]) if action in ("start", "issue") else False
    return dict(row, cert=cert, pending=pending)
