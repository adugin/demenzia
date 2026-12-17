"""Root-only entry point. Requests are limited to profile IDs and public data."""
import fcntl
import json
import os
from pathlib import Path
import re
import ssl
import sys
import tempfile
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profiles import ETC, PROFILES, client_path, public_ip, read_message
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
    if not isinstance(cert, str) or not re.fullmatch(
            r"-----BEGIN CERTIFICATE-----\n[A-Za-z0-9+/=\n]{100,8192}\n"
            r"-----END CERTIFICATE-----\n", cert):
        raise ValueError("Некорректный сертификат")
    if ssl.DER_cert_to_PEM_cert(ssl.PEM_cert_to_DER_cert(cert)) != cert:
        raise ValueError("Нестандартный формат PEM")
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
            host, dns = public_ip(item["host"]), public_ip(item["dns"])
        else:
            host = public_ip(item)
        path = paths[name] = client_path(ETC, name, host)
        endpoint = path / "endpoint.json"
        if command == "bind":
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


def main(args):
    if os.geteuid() != 0:
        raise PermissionError()
    os.umask(0o077)
    action, *rest = args
    with open("/run/demenzia-admin.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if action in {"prepare", "register", "bind"}:
            enroll(action, read_message(sys.stdin.buffer))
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
            config = {}
            if flags:
                from policy import validate
                data = read_message(sys.stdin.buffer)
                if not isinstance(data, dict) or not set(data) <= {"policy", "dns", "host"}:
                    raise ValueError("Неверные параметры подключения")
                config["policy"] = validate(data.get("policy", policy.DEFAULT))
                for key in ("dns", "host"):
                    if key in data:
                        config[key] = public_ip(data[key])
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
    subprocess.run(["/usr/bin/systemctl", action, f"demenzia-client@{name}.service"],
                   check=True, timeout=100)


if __name__ == "__main__":
    main(sys.argv[1:])
