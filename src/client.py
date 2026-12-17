"""Self-hosted gateway provisioning. No tunnel is opened by setup."""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import selectors
import shlex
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

UNPACK = """set -eu
umask 077
dir=$(mktemp -d /var/tmp/demenzia.XXXXXXXX)
trap 'rm -rf -- "$dir"' EXIT
cd "$dir"
tar --no-same-owner -xf -
umask 022
"""


# Keep the transmitted archive independent of stale files or local backups.
SERVER_FILES = (
    "LICENSE", "src/daemon.py", "src/network.py", "src/profiles.py", "src/manage.py", "src/pairing.py",
    "src/gost.cnf", "src/pq.cnf", "src/transport.c", "src/certcheck.c", "src/cert_policy.h",
    "scripts/bootstrap.sh", "scripts/build.sh", "scripts/compile.sh",
    "scripts/install.sh", "units/demenzia-server@.service", "units/demenzia-forward.service",
    "src/shield.py", "scripts/install-shield.sh", "units/demenzia-shield.service",
    "units/demenzia-shield-net.service", "src/devices.py", "scripts/upgrade.py",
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


def check_egress():
    """One explicit HTTPS test. No curlrc, inherited proxy, redirects, cookies or client IDs."""
    from network import run
    try:
        response = run("/usr/bin/curl", "--disable", "--ipv4", "--silent", "--fail",
                       "--noproxy", "*", "--proto", "=https", "--user-agent", "",
                       "--max-time", "6", "--connect-timeout", "4", "--max-filesize", "64",
                       "--write-out", "\n%{response_code}", "https://api.ipify.org")
        address, _, code = response.stdout.rpartition("\n")
        if code != "200" or len(address) > 64:
            raise ValueError()
        return public_ip(address.strip())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise ValueError("Не удалось проверить IPv4. Проверьте сеть и доступность ipify") from exc


def admin(action, *args, data=None):
    if action in {"connect", "disconnect"}:
        cmd = ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/libexec/demenzia-session", action, *args]
    else:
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
        if action == "status":
            return inspect_gateway(run)
        if action == "start":
            ensure_started(run, args, inspect_gateway(run))
        elif action == "restart":
            services(run, "stop", names)
            start_checked(run, args)
        elif action == "upgrade":
            return upgrade_gateway(run, args)
        elif action == "install-shield":
            state = inspect_gateway(run)
            if not state["installed"]:
                raise ValueError("Сначала установите сервер")
            ensure_runtime(run, state, True, lambda text: None)
            with session(*args) as fresh:
                return inspect_gateway(fresh)
        else:
            services(run, action, names)


def upgrade_gateway(run, args):
    state = inspect_gateway(run)
    if not state["installed"]:
        raise ValueError("Сначала установите сервер")
    if state.get("devices"):
        return state
    ticket = secrets.token_hex(16)
    cmd = "/usr/bin/python3 -IB /var/lib/demenzia-upgrade/upgrade.py "
    run("/bin/bash -c " + shlex.quote(UNPACK + "python3 -IB scripts/upgrade.py apply " + ticket),
        data=bundle(), timeout=350)
    try:
        with session(*args) as fresh:
            updated = inspect_gateway(fresh)
            if not updated.get("devices") or updated["services"] != state["services"]:
                raise RuntimeError("После обновления изменился набор служб")
            fresh(cmd + "commit " + ticket, timeout=80)
            return updated
    except Exception as exc:
        try:
            run(cmd + "rollback " + ticket, timeout=300)
        except Exception:
            raise RuntimeError("Нет подтверждения обновления. Проверьте SSH и состояние служб через 5 минут") from exc
        raise RuntimeError("Проверка по SSH не завершилась. Повторно проверьте состояние сервера") from exc


def inspect_gateway(run):
    probe = Path(__file__).resolve().with_name("gateway_probe.py").read_text(encoding="utf-8")
    state = run("/usr/bin/python3 -IB -c " + shlex.quote(probe), data={}, reply=True, timeout=65)
    if (not isinstance(state, dict) or state.get("os") != "ubuntu" or state.get("arch") != "x86_64"
            or not state.get("tun") or not state.get("systemd")):
        raise ValueError("Требуется Ubuntu x86-64 с systemd и /dev/net/tun")
    if state.get("partial"):
        raise ValueError("На VPS неполная установка. Существующие ключи и файлы сохранены")
    if type(state.get("installed")) is not bool or set(state.get("services", {})) != {*PROFILES, "shield"}:
        raise ValueError("Не удалось проверить установленную версию")
    for service in state["services"].values():
        if any(type(service.get(key)) is not bool for key in ("active", "registered")):
            raise ValueError("Сервер вернул неверный статус служб")
    return state


def ensure_runtime(run, state, shield, progress):
    setup = []
    if not state["installed"]:
        progress("Сборка и установка сервисов на VPS")
        setup.append("bash scripts/bootstrap.sh")
    else:
        progress("Сервер уже установлен. Сохраняем работающие службы")
    if shield and not state["services"]["shield"]["registered"]:
        progress("Установка DNS-фильтра на сервере")
        setup.append("bash scripts/install-shield.sh")
    if setup:
        run("/bin/bash -c " + shlex.quote(UNPACK + "\n".join(setup)), data=bundle(), timeout=3600)
    elif shield and not state["services"]["shield"]["active"]:
        run("systemctl start demenzia-shield.service", timeout=120)
    if shield:
        run("/usr/bin/python3 -IB /opt/demenzia/shield.py ready", timeout=100)


def ensure_started(run, args, state):
    # A failed check must never tear down an unrelated, previously active service.
    idle = [name for name in args[3] if not state["services"][name]["active"]]
    if idle:
        start_checked(run, (*args[:3], idle, *args[4:]))
    else:
        with session(*args) as fresh:
            fresh("/usr/sbin/sshd -t")
            for name in args[3]:
                fresh(f"systemctl is-active --quiet demenzia-server@{name}.service")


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


def device_request(host, user, ssh_port, names, request, dns, password="", confirm=None):
    import pairing
    from profiles import guest_name
    args = host, user, ssh_port, names, password, confirm
    action = request["action"]
    expected = ""
    if action == "issue":
        packet = pairing.validate(request["request"], "request")
        if packet["profile"] not in names:
            raise ValueError("Установите запрошенный протокол на сервере")
        expected = pairing.certificate_id(packet["cert"])
        PROFILES[packet["profile"]].validate_cert(packet["cert"], "client")
        payload = dict(action=action, request=packet, name=pairing.label(request["name"]), port=int(ssh_port))
    elif action in ("revoke", "stop", "start", "code"):
        expected = pairing.device_id(request["id"])
        payload = dict(action=action, id=expected)
        if action == "start":
            payload["port"] = int(ssh_port)
    elif action == "list":
        payload = {"action": action}
    else:
        raise ValueError("Неверная операция с устройством")

    def execute(run, data):
        reply = run("/usr/bin/python3 -IB /opt/demenzia/manage.py devices",
                    data=data, reply=True, timeout=165)
        if not isinstance(reply, dict):
            raise ValueError("Не удалось прочитать ответ сервера")
        if "error" in reply:
            detail = reply["error"]
            if isinstance(detail, str) and detail.isprintable() and len(detail) <= 160:
                raise ValueError("VPS · " + detail)
            raise ValueError("Сервер отклонил запрос")
        return reply

    def devices(run):
        records = execute(run, {"action": "list"}).get("devices")
        if not isinstance(records, list) or len(records) > 16:
            raise ValueError("Не удалось проверить список устройств")
        for row in records:
            if (not isinstance(row, dict) or set(row) != {"profile", "channel", "id", "name", "active"}
                    or row["profile"] not in PROFILES or type(row["active"]) is not bool):
                raise ValueError("Не удалось проверить сведения об устройстве")
            pairing.device_id(row["id"])
            pairing.label(row["name"])
            guest_name(row["channel"])
        return {"devices": records}

    with session(*args) as run:
        if not inspect_gateway(run).get("devices"):
            raise ValueError("Обновите компоненты на VPS в разделе «Сервер»")
        if action == "list":
            return devices(run)
        reply = execute(run, payload)
        if action in ("stop", "revoke"):
            return devices(run)
        if (reply.get("id") != expected or type(reply.get("pending")) is not bool
                or (action == "issue" and reply.get("profile") != packet["profile"])):
            raise ValueError("Ответ не совпадает с запросом устройства")
        grant = pairing.validate(dict(kind="grant", id=expected, cert=reply["cert"],
                                      profile=reply["profile"], channel=reply["channel"],
                                      host=host, dns=dns))
        profile = PROFILES[grant["profile"]].guest(grant["channel"])
        if profile.port == int(ssh_port):
            raise ValueError("Порт устройства совпадает с портом SSH")
        profile.validate_cert(grant["cert"], "server")
        if reply["pending"]:
            try:
                with session(*args) as fresh:
                    fresh("/usr/sbin/sshd -t")
                    execute(fresh, {"action": "confirm", "id": expected})
            except Exception as exc:
                try:
                    execute(run, {"action": "stop", "id": expected})
                except Exception:
                    raise RuntimeError("Не удалось проверить SSH. Проверьте состояние устройства через 5 минут") from exc
                raise RuntimeError("Ошибка повторного входа по SSH. Гостевой канал остановлен") from exc
        return dict(devices(run), grant=grant)


def shield_request(host, user, ssh_port, names, request, password="", confirm=None):
    with session(host, user, ssh_port, names, password, confirm) as run:
        return run("/usr/bin/python3 -IB /opt/demenzia/shield.py control",
                   data=request, reply=True, timeout=300)


def provision(host, user, ssh_port, dns, names, progress=print, *,
              password="", confirm=None, start=False, shield=False):
    host, dns = public_ip(host), public_ip(dns)
    args = host, user, ssh_port, names, password, confirm
    progress("Проверка ключа SSH и прав на сервере")
    with session(*args) as run:
        state = inspect_gateway(run)
        progress("Создание локальных ключей")
        certs = admin("prepare", data=dict.fromkeys(names, host))
        ensure_runtime(run, state, shield, progress)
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
            ensure_started(run, args, state)
    progress("Профили установлены. SSH проверен")


def main():
    parser = argparse.ArgumentParser(prog="demenzia")
    parser.add_argument("--autostart", action="store_true", help="Запуск при входе в рабочий стол")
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
        show(autostart=args.autostart)


if __name__ == "__main__":
    main()
