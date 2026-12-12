"""Root-only entry point. Requests are limited to profile IDs and public data."""
import fcntl
import json
import os
from pathlib import Path
import re
import ssl
import sys
import tempfile

sys.path.insert(0, "/opt/demenzia")
from profiles import ETC, PROFILES, public_ip
import network as net


def save(file, data):
    with tempfile.NamedTemporaryFile(dir=file.parent, mode="w", delete=False) as out:
        out.write(data)
    os.replace(out.name, file)


def pin(path, cert, profile, peer_role):
    if not re.fullmatch(r"-----BEGIN CERTIFICATE-----\n[A-Za-z0-9+/=\n]{100,8192}\n"
                        r"-----END CERTIFICATE-----\n", cert):
        raise ValueError("Некорректный сертификат")
    ssl.PEM_cert_to_DER_cert(cert)
    profile.validate_cert(cert, peer_role)
    file = path / "peer.pem"
    if file.exists() and file.read_text() != cert:
        raise ValueError("Сертификат изменился. Автоматическая замена запрещена")
    save(file, cert)


def enroll(command, request):
    role = "server" if command == "register" else "client"
    result = {}
    for name, item in request.items():
        profile = PROFILES[name]
        path = ETC / role / name
        endpoint = path / "endpoint.json"
        if command == "bind":
            if not (path / "local.pem").is_file():
                raise ValueError("Нет локального сертификата")
            host, dns = public_ip(item["host"]), public_ip(item["dns"])
            pin(path, item["cert"], profile, "server")
            save(endpoint, json.dumps({"host": host, "dns": dns}))
        else:
            if command == "prepare" and endpoint.exists():
                if json.loads(endpoint.read_text())["host"] != public_ip(item):
                    raise ValueError("Профиль уже связан с другим сервером")
            result[name] = profile.identity(path, role)
            if command == "register":
                pin(path, item, profile, "client")
    print(json.dumps(result))


def main(args):
    if os.geteuid() != 0:
        raise PermissionError()
    os.umask(0o077)
    action, *rest = args
    with open("/run/demenzia-admin.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if action in {"prepare", "register", "bind"}:
            enroll(action, json.loads(sys.stdin.buffer.read(65536)))
        elif action == "connect":
            name, = rest
            if name not in PROFILES or not (ETC / "client" / name / "endpoint.json").exists():
                raise ValueError("Профиль не установлен")
            if net.run("nft", "list", "table", "inet", net.GUARD, check=False).returncode == 0:
                raise RuntimeError("Сначала отключите предыдущий сеанс")
            control("start", name)
        elif action == "disconnect":
            for name in PROFILES:
                control("stop", name)
            net.unlock()
        else:
            raise ValueError("Неизвестное действие")


def control(action, name):
    import subprocess
    subprocess.run(["/usr/bin/systemctl", action, f"demenzia-client@{name}.service"],
                   check=True, timeout=100)


if __name__ == "__main__":
    main(sys.argv[1:])
