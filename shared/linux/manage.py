"""Root-only entry point. Requests are limited to profile IDs and public data."""

import fcntl
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profiles import ETC, PROFILES, client_path, public_ip, read_message
import pairing
import network as net


def save(file, data):
    with tempfile.NamedTemporaryFile(dir=file.parent, mode="wb", delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            os.replace(temp, file)
        finally:
            temp.unlink(missing_ok=True)


def commit_files(changes):
    """Rollback already replaced files on ordinary I/O errors under the admin lock."""
    previous = {}
    try:
        for file, data in changes.items():
            old = file.read_bytes() if file.exists() else None
            if old != data:
                save(file, data)
                previous[file] = old
    except BaseException:
        for file, old in reversed(previous.items()):
            if old is None:
                file.unlink(missing_ok=True)
            else:
                save(file, old)
        raise


def check_pin(path, cert, profile, peer_role):
    pairing.certificate_id(cert)
    profile.validate_cert(cert, peer_role)
    file = path / "peer.pem"
    if file.exists() and file.read_text(encoding="ascii") != cert:
        raise ValueError("Сертификат изменился. Автоматическая замена запрещена")
    return cert.encode("ascii")


def enroll(command, request):
    if not isinstance(request, dict) or not request or not request.keys() <= PROFILES.keys():
        raise ValueError("Неверный набор профилей")
    role = "server" if command == "register" else "client"
    result, changes, paths = {}, {}, {}
    for name, item in request.items():
        profile = PROFILES[name]
        if command == "register":
            path = paths[name] = ETC / role / name
            changes[path / "peer.pem"] = check_pin(path, item, profile, "client")
            continue
        if command == "bind":
            if not isinstance(item, dict) or set(item) != {"host", "dns", "cert"}:
                raise ValueError("Неверные данные профиля")
            host = public_ip(item["host"])
        else:
            host = public_ip(item)
        path = paths[name] = client_path(ETC, name, host)
        endpoint = path / "endpoint.json"
        if endpoint.exists() and "channel" in json.loads(endpoint.read_bytes()):
            raise ValueError("Здесь уже установлен гостевой профиль")
        if command == "bind":
            dns = public_ip(item["dns"])
            if not all((path / f).is_file() for f in ("local.pem", "key.pem")):
                raise ValueError("Нет локальной пары ключа и сертификата")
            changes[path / "peer.pem"] = check_pin(path, item["cert"], profile, "server")
            changes[endpoint] = json.dumps({"host": host, "dns": dns}).encode("ascii")
        if endpoint.exists() and json.loads(endpoint.read_bytes())["host"] != host:
            raise ValueError("Профиль уже связан с другим сервером")

    # No pins or endpoint changes until all requested identities are valid.
    for name in request:
        pem = PROFILES[name].identity(paths[name], role)
        if command != "bind":
            result[name] = pem
    commit_files(changes)
    print(json.dumps(result))


def pair_request(data):
    if (
        not isinstance(data, dict)
        or set(data) != {"profile"}
        or not isinstance(data["profile"], str)
        or data["profile"] not in PROFILES
    ):
        raise ValueError("Выберите протокол")
    name = data["profile"]
    pending = ETC / "client/pending" / name
    profile = PROFILES[name]
    try:
        cert = profile.identity(pending, "client")
    except ValueError:
        # Only an expired/invalid unused request may be retired here.
        with tempfile.TemporaryDirectory(dir=pending.parent) as tmp:
            cert = profile.identity(Path(tmp), "client")
            commit_files({pending / key: (Path(tmp) / key).read_bytes() for key in ("local.pem", "key.pem")})
    return {"kind": "request", "profile": name, "cert": cert}


def accept_grant(packet):
    pairing.validate(packet, "grant")
    name, host = packet["profile"], packet["host"]
    profile = PROFILES[name].guest(packet["channel"])
    pending = ETC / "client/pending" / name
    path = client_path(ETC, name, host)
    endpoint = path / "endpoint.json"
    config = {field: packet[field] for field in ("host", "dns", "channel")}
    if endpoint.exists():
        previous = json.loads(endpoint.read_bytes())
        if "channel" not in previous or previous.get("host") != host:
            raise ValueError("Нельзя заменить профиль владельца гостевым")
        local = profile.credential(path / "local.pem").read_text("ascii")
        if pairing.certificate_id(local) == packet["id"]:
            check_pin(path, packet["cert"], profile, "server")
            if config != previous:
                raise ValueError("Изменились параметры выданного доступа")
            profile.check_installed(path, "client")
            return {}
    elif path.exists() and any(path.iterdir()):
        raise ValueError("Незавершённая регистрация сохранена")
    if not pending.exists() or pairing.certificate_id(profile.check_local(pending, "client")) != packet["id"]:
        raise ValueError("Ответ предназначен для другого устройства или запроса")
    # Only a distinct pending identity can replace a prior guest registration.
    peer = check_pin(pending, packet["cert"], profile, "server")
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    commit_files(
        {
            path / "key.pem": (pending / "key.pem").read_bytes(),
            path / "local.pem": (pending / "local.pem").read_bytes(),
            path / "peer.pem": peer,
            endpoint: json.dumps(config).encode("ascii"),
        }
    )
    shutil.rmtree(pending)
    return {}


def connect_options(data):
    import policy

    if (
        not isinstance(data, dict)
        or not set(data) <= {"policy", "dns", "host", "apps"}
        or type(data.get("apps", False)) is not bool
    ):
        raise ValueError("Неверные параметры подключения")
    config: dict[str, dict | str | int] = {"policy": policy.validate(data.get("policy", policy.DEFAULT))}
    if data.get("apps"):
        # pkexec supplies this UID. The request may only opt in for the caller.
        uid = int(os.environ.get("PKEXEC_UID", "0"))
        net.app_group(uid)
        config["app_uid"] = uid
    for key in ("dns", "host"):
        if key in data:
            config[key] = public_ip(data[key])
    return config


def main(args):
    if os.geteuid() != 0:
        raise PermissionError()
    os.umask(0o077)
    action, *rest = args
    with open("/run/demenzia-admin.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if action in {"devices", "register"} and Path("/var/lib/demenzia-upgrade/pending.json").exists():
            raise RuntimeError("Не завершено обновление сервера")
        if action in {"prepare", "register", "bind"}:
            enroll(action, read_message(sys.stdin.buffer))
        elif action == "devices" and not rest:
            import devices

            try:
                print(json.dumps(devices.control(read_message(sys.stdin.buffer))))
            except (ValueError, RuntimeError) as exc:
                print(json.dumps({"error": str(exc)[:160]}))
        elif action in {"pair", "accept"} and not rest:
            if net.Firewall(net.GUARD).marker.exists():
                raise RuntimeError("Сначала отключите VPN")
            handler = pair_request if action == "pair" else accept_grant
            print(json.dumps(handler(read_message(sys.stdin.buffer))))
        elif action == "connect":
            name, *flags = rest
            if flags and flags != ["--options"]:
                raise ValueError("Параметры подключения не распознаны")
            if name not in PROFILES:
                raise ValueError("Профиль не установлен")
            guard = net.Firewall(net.GUARD)
            if guard.marker.exists() or guard.read() is not None:
                raise RuntimeError("Сначала отключите предыдущий сеанс")
            options = Path(f"/run/demenzia-options-{name}.json")
            config = connect_options(read_message(sys.stdin.buffer)) if flags else {}
            path = client_path(ETC, name, config.get("host"))
            if not (path / "endpoint.json").is_file():
                raise ValueError("Профиль не установлен")
            if flags:
                save(options, json.dumps(config).encode())
            else:
                options.unlink(missing_ok=True)
            try:
                control("start", name)
                print("{}")
            finally:
                options.unlink(missing_ok=True)
        elif action == "disconnect":
            for name in PROFILES:
                control("stop", name)
            net.unlock()
        else:
            raise ValueError("Неизвестное действие")


def control(action, name):
    subprocess.run(["/usr/bin/systemctl", action, f"demenzia-client@{name}.service"], check=True, timeout=100)


if __name__ == "__main__":
    main(sys.argv[1:])
