"""Self-hosted gateway provisioning. No tunnel is opened by setup."""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import selectors
import secrets
import time
import re
import subprocess
import tempfile
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from network import Firewall, GUARD
from profiles import BASE, PROFILES, public_ip, read_message

SETUP = """set -eu
umask 077
dir=$(mktemp -d /var/tmp/demenzia.XXXXXXXX)
trap 'rm -rf -- "$dir"' EXIT
cd "$dir"
tar --no-same-owner -xf -
umask 022
bash scripts/bootstrap.sh
"""


# Keep the transmitted archive independent of stale files or local backups.
SERVER_FILES = (
    "LICENSE", "src/daemon.py", "src/network.py", "src/profiles.py", "src/manage.py",
    "src/gost.cnf", "src/pq.cnf", "src/transport.c", "src/certcheck.c", "src/cert_policy.h",
    "scripts/bootstrap.sh", "scripts/build.sh", "scripts/compile.sh",
    "scripts/install.sh", "units/demenzia-server@.service", "units/demenzia-forward.service",
    "src/shield.py", "scripts/install-shield.sh", "units/demenzia-shield.service",
    "units/demenzia-shield-net.service",
)


def bundle():
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as archive:
        for name in SERVER_FILES:
            file = BASE / name
            if not file.is_file() or file.resolve() != file:
                raise ValueError(f"Неверный файл установки: {name}")
            archive.add(file, arcname=name, recursive=False)
    return data.getvalue()


def session_status(states, locked):
    names = tuple(PROFILES)
    if len(states) != len(names) or states.count("active") > 1:
        return "Статус неизвестен"
    if "activating" in states:
        return "Подключение…"
    if "deactivating" in states:
        return "Отключение…"
    if "active" in states:
        if not locked:
            return "Защита не подтверждена"
        return "Подключено · " + names[states.index("active")]
    if locked:
        return "Блокировка · нажмите «Отключить»"
    if "failed" in states:
        return "Сбой подключения"
    return "Нет подключения" if set(states) == {"inactive"} else "Статус неизвестен"


def local_status():
    try:
        states = subprocess.run(["/usr/bin/systemctl", "is-active",
                                 *[f"demenzia-client@{n}.service" for n in PROFILES]],
                                text=True, capture_output=True, timeout=2).stdout.splitlines()
        return session_status(states, Firewall(GUARD).marker.exists())
    except (OSError, subprocess.TimeoutExpired):
        return "Статус неизвестен"


def admin(action, *args, data=None):
    cmd = ["/usr/bin/pkexec", "/usr/bin/python3", "-IB", str(BASE / "manage.py"), action, *args]
    response = subprocess.run(cmd, check=True, timeout=180, capture_output=True,
                              input=json.dumps(data).encode())
    if data is not None:
        return json.loads(response.stdout)


def gateway(host, user, ssh_port, names):
    host = public_ip(host)
    if not re.fullmatch("[a-z_][a-z0-9_-]{0,30}", user) or not 1 <= int(ssh_port) <= 65535:
        raise ValueError("Проверьте имя пользователя и порт SSH")
    if not names or len(names) != len(set(names)) or not set(names) <= PROFILES.keys():
        raise ValueError("Выберите профили")
    if any(PROFILES[n].port == int(ssh_port) for n in names):
        raise ValueError("Порт VPN совпадает с портом SSH")
    ssh = ["/usr/bin/ssh", "-F", "/dev/null", "-T", "-oBatchMode=yes",
           "-oStrictHostKeyChecking=yes", "-oClearAllForwardings=yes",
           "-oUpdateHostKeys=no", "-oForwardAgent=no", "-oConnectTimeout=10",
           "-oServerAliveInterval=20", "-p", str(int(ssh_port)), f"{user}@{host}"]
    root = "" if user == "root" else "sudo -n "
    return ssh, root


@contextlib.contextmanager
def session(host, user, ssh_port, names, password, confirm):
    ssh, root = gateway(host, user, ssh_port, names)
    if password:
        from password_ssh import login, execute
        with login(host, user, int(ssh_port), password, confirm) as connection:
            def run(command, **kwargs):
                return execute(connection, root + command, **kwargs)
            yield run
    else:
        def run(command, data=None, timeout=30, reply=False):
            cmd = ssh + [root + command]
            if reply:
                return registration_reply(cmd, data, timeout)
            subprocess.run(cmd, input=data, stdin=subprocess.DEVNULL if data is None else None,
                           check=True, timeout=timeout)
        yield run


def services(run, action, names):
    if action not in ("start", "stop"):
        raise ValueError("Неверное действие")
    units = " ".join(f"demenzia-server@{name}.service" for name in names)
    run(f"systemctl {action} {units}", timeout=150)


def start_checked(run, args):
    # An independent systemd timer survives loss of BOTH SSH connections.
    names = args[3]
    rollback = "demenzia-recovery-" + secrets.token_hex(8)
    units = " ".join(f"demenzia-server@{name}.service" for name in names)
    run(f"systemd-run --on-active=5min --unit={rollback} /usr/bin/systemctl stop {units}")
    try:
        services(run, "start", names)
        with session(*args) as fresh:
            fresh("/usr/sbin/sshd -t")
            for name in names:
                fresh(f"systemctl is-active --quiet demenzia-server@{name}.service")
            fresh(f"systemctl stop {rollback}.timer")
    except Exception as exc:
        try:
            services(run, "stop", names)
            run(f"systemctl stop {rollback}.timer")
        except Exception:
            raise RuntimeError("Ошибка запуска или SSH. Запланирована остановка VPN через 5 минут") from exc
        raise RuntimeError("Ошибка запуска или проверки SSH. Серверный VPN остановлен") from exc


def remote(action, host, user, ssh_port, names, password="", confirm=None):
    args = host, user, ssh_port, names, password, confirm
    with session(*args) as run:
        if action == "start":
            start_checked(run, args)
        else:
            services(run, action, names)


def registration_reply(cmd, certs, timeout=120):
    """Bound SSH output while it is received, including a peer that never closes stdout."""
    deadline = time.monotonic() + timeout
    with tempfile.TemporaryFile() as request, selectors.DefaultSelector() as events:
        request.write(json.dumps(certs).encode())
        request.seek(0)
        with subprocess.Popen(cmd, stdin=request, stdout=subprocess.PIPE) as proc:
            try:
                events.register(proc.stdout, selectors.EVENT_READ)
                data = bytearray()
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not events.select(remaining):
                        raise subprocess.TimeoutExpired(cmd, timeout)
                    part = os.read(proc.stdout.fileno(), 65537 - len(data))
                    if not part:
                        break
                    data.extend(part)
                    if len(data) > 65536:
                        raise ValueError("Слишком большой ответ сервера")
                code = proc.wait(timeout=max(0, deadline - time.monotonic()))
                if code:
                    raise subprocess.CalledProcessError(code, cmd)
                return read_message(io.BytesIO(data))
            finally:
                if proc.poll() is None:
                    proc.kill()


def shield_request(host, user, ssh_port, names, request, password="", confirm=None):
    with session(host, user, ssh_port, names, password, confirm) as run:
        return run("/usr/bin/python3 -IB /opt/demenzia/shield.py control",
                   data=request, reply=True, timeout=300)


def provision(host, user, ssh_port, dns, names, progress=print, *,
              password="", confirm=None, start=False, shield=False):
    import shlex
    host, dns = public_ip(host), public_ip(dns)
    args = host, user, ssh_port, names, password, confirm
    progress("Проверка ключа SSH и прав на сервере")
    with session(*args) as run:
        run("/usr/sbin/sshd -t")
        run("""/bin/sh -ec 'test "$(uname -m)" = x86_64 && grep -qx ID=ubuntu /etc/os-release &&
            test -c /dev/net/tun && test -d /run/systemd/system'""")
        progress("Создание локальных ключей")
        certs = admin("prepare", data=dict.fromkeys(names, host))
        progress("Сборка сервера и установка зависимостей")
        setup = SETUP + ("bash scripts/install-shield.sh\n" if shield else "")
        run("/bin/bash -c " + shlex.quote(setup), data=bundle(), timeout=3600)
        progress("Повторный вход по SSH и закрепление сертификатов")
        with session(*args) as fresh:
            fresh("/usr/sbin/sshd -t")
            peers = fresh("/usr/bin/python3 -IB /opt/demenzia/manage.py register",
                          data=certs, reply=True, timeout=120)
        if not isinstance(peers, dict) or set(peers) != set(names):
            raise ValueError("Сервер вернул другой список профилей")
        admin("bind", data={n: {"host": host, "dns": dns, "cert": peers[n]} for n in names})
        if start:
            progress("Запуск VPN на VPS и проверка нового входа по SSH")
            start_checked(run, args)
    progress("Профили установлены. SSH проверен")


def main():
    parser = argparse.ArgumentParser(prog="demenzia")
    actions = parser.add_subparsers(dest="action")
    install = actions.add_parser("install")
    install.add_argument("host", type=public_ip)
    install.add_argument("--user", required=True)
    install.add_argument("--ssh-port", type=int, default=22)
    install.add_argument("--dns", type=public_ip, required=True)
    install.add_argument("profiles", choices=PROFILES, nargs="+")
    start = actions.add_parser("connect")
    start.add_argument("profile", choices=PROFILES)
    start.add_argument("--host", type=public_ip)
    start.add_argument("--confirm-full-tunnel", required=True, action="store_true")
    manage = actions.add_parser("gateway")
    manage.add_argument("operation", choices=["start", "stop"])
    manage.add_argument("host", type=public_ip)
    manage.add_argument("--user", required=True)
    manage.add_argument("--ssh-port", type=int, default=22)
    manage.add_argument("profiles", choices=PROFILES, nargs="+")
    actions.add_parser("disconnect")
    args = parser.parse_args()
    if args.action == "install":
        provision(args.host, args.user, args.ssh_port, args.dns, args.profiles)
    elif args.action == "gateway":
        remote(args.operation, args.host, args.user, args.ssh_port, args.profiles)
    elif args.action == "connect":
        if args.host:
            admin("connect", args.profile, "--options", data={"host": args.host})
        else:
            admin("connect", args.profile)
    elif args.action == "disconnect":
        admin("disconnect")
    else:
        from gui import show
        show()


if __name__ == "__main__":
    main()
