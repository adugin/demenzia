"""Only the privileged supervisor may call these Linux networking primitives."""

import fcntl
import ipaddress
import json
import os
import re
import secrets
from pathlib import Path
import socket
import struct
import subprocess

from profiles import BASE, GUEST_CHANNELS, PROFILES, SAFE_PATH, public_ip

IFACE = "dmzvpn0"
TABLE = 45671
MARK = 0xD3E1
BYPASS = MARK | 0x10000
GUARD = "demenzia_lock"
SHIELD_IP = "10.247.0.53"
SHIELD_PORT = 5453
RULE = ["not", "priority", "1", "fwmark", f"{MARK}/0xfffeffff", "lookup", str(TABLE), "protocol", "189"]


def run(*cmd, data=None, check=True):
    return subprocess.run(
        cmd,
        input=data,
        capture_output=True,
        text=True,
        timeout=8,
        env={"PATH": SAFE_PATH, "LC_ALL": "C"},
        check=check,
    )


def tunnel(name, local, peer):
    # TUNSETIFF with IFF_TUN | IFF_NO_PI | IFF_TUN_EXCL. Device lifetime
    # is bounded by the inherited file descriptors, even on supervisor crash.
    fd = os.open("/dev/net/tun", os.O_RDWR | os.O_CLOEXEC)
    try:
        fcntl.ioctl(fd, 0x400454CA, struct.pack("16sH22x", name.encode(), 0x9001))
        run("ip", "addr", "add", local, "peer", peer + "/32", "dev", name)
        run("ip", "link", "set", "dev", name, "mtu", "1360", "up")
        return fd
    except BaseException:
        os.close(fd)
        raise


class Firewall:
    """Use a random chain name as an ownership token across supervisor restarts."""

    def __init__(self, table, directory=Path("/run")):
        self.table = table
        self.marker = directory / (table + ".owner")
        self.snapshot = None
        self.targets = {}

    def read(self):
        result = run("nft", "-j", "-n", "list", "table", "inet", self.table, check=False)
        if result.returncode:
            tables = json.loads(run("nft", "-j", "list", "tables").stdout)["nftables"]
            if any(
                t.get("table", {}).get("family") == "inet" and t["table"]["name"] == self.table
                for t in tables
            ):
                raise RuntimeError("Ошибка чтения таблицы nftables")
            return None
        rows = [row for row in json.loads(result.stdout)["nftables"] if "metainfo" not in row]
        for row in rows:
            mapping = row.get("map", {})
            if self.table == GUARD and mapping.get("name") == "targets":
                # Only our exact approved entries may vary across verifications.
                entries = mapping.get("elem", [])
                if len(entries) == len(self.targets) and dict(entries) == self.targets:
                    mapping.pop("elem", None)
                else:
                    mapping["unexpected"] = True
        return rows

    def add_targets(self, pairs):
        from policy import POOL

        if self.table != GUARD or not self.snapshot or not 1 <= len(pairs) <= 64:
            raise ValueError("Неверное обновление адресов")
        additions = {}
        for alias, target in pairs:
            ip = ipaddress.IPv4Address(alias)
            if (
                ip not in POOL
                or ip in (POOL.network_address, POOL.broadcast_address)
                or str(ip) in self.targets
                or str(ip) in additions
            ):
                raise ValueError("Недопустимый адрес маршрутизации")
            additions[str(ip)] = public_ip(target)
        matches = ", ".join(f"{a} : {b}" for a, b in additions.items())
        run("nft", "-f", "-", data=f"add element inet {GUARD} targets {{ {matches} }}\n")
        self.targets.update(additions)

    def owned(self, rows):
        if not self.marker.is_file():
            return False
        token = self.marker.read_text(encoding="ascii")
        return bool(re.fullmatch("dmz_[a-f0-9]{32}", token)) and any(
            r.get("chain", {}).get("name") == token for r in rows
        )

    def remove(self):
        rows = self.read()
        if rows is not None:
            if not self.owned(rows):
                raise RuntimeError("Таблица не принадлежит этому сеансу")
            run("nft", "delete", "table", "inet", self.table)
        self.marker.unlink(missing_ok=True)

    def install(self, rules):
        if self.marker.exists() or self.read() is not None:
            raise RuntimeError("Обнаружена существующая таблица или незавершённый сеанс")
        token = "dmz_" + secrets.token_hex(16)
        with self.marker.open("x", encoding="ascii") as file:
            file.write(token)
        self.rules = rules + f"add chain inet {self.table} {token}\n"
        run("nft", "-f", "-", data=self.rules)
        self.snapshot = self.read()
        if not self.snapshot or not self.owned(self.snapshot):
            raise RuntimeError("Правила nftables не подтверждены")

    def verify(self):
        rows = self.read()
        if self.snapshot is not None and rows == self.snapshot and self.owned(rows):
            return
        # Reapply as one transaction only if the table disappeared or is ours.
        # An unrelated replacement must not be deleted.
        if rows is None:
            run("nft", "-f", "-", data=self.rules)
        elif self.owned(rows):
            run("nft", "-f", "-", data=f"delete table inet {self.table}\n" + self.rules)
        raise RuntimeError("Изменились правила сетевой защиты")


def lan_config():
    path = BASE / "lan.conf"
    return path.read_text(encoding="ascii").strip() if path.exists() else ""


def direct_lan(cidr):
    if not cidr:
        return None
    subnet = ipaddress.IPv4Network(cidr)
    if not any(
        subnet.subnet_of(ipaddress.IPv4Network(block))
        for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        raise ValueError("Исключение должно быть частной подсетью IPv4")
    routes = json.loads(run("ip", "-j", "-4", "route", "show", "table", "main", "exact", str(subnet)).stdout)
    if len(routes) != 1 or routes[0].get("scope") != "link" or routes[0].get("gateway"):
        raise ValueError("Для исключения нужен прямой маршрут к подсети")
    dev = routes[0].get("dev", "")
    if (
        dev in ("lo", IFACE)
        or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,15}", dev)
        or "linkdown" in routes[0].get("flags", [])
    ):
        raise ValueError("Недоступен интерфейс локальной сети")
    return str(subnet), dev


def app_group(uid):
    if type(uid) is not int or not 1 <= uid < 4294967295:
        raise ValueError("Неверный пользователь сеанса")
    return f"user.slice/user-{uid}.slice/user@{uid}.service/demenzia.slice"


def app_marker(uid, invocation):
    app_group(uid)
    if not re.fullmatch(r"[a-f0-9]{32}", invocation):
        raise ValueError("Неизвестный экземпляр службы")
    return Path(f"/run/demenzia-apps-{uid}-{invocation}.active")


def app_inode(uid):
    group = Path("/sys/fs/cgroup") / app_group(uid)
    if not (group / "cgroup.procs").is_file():
        raise ValueError("Нет пользовательской группы приложений")
    return group.stat().st_ino


def split_rules(policy, wan, lan, app_uid=None):
    from policy import split, validate, POOL

    policy = validate(policy)
    networks, domains = split(policy)
    if not networks and not domains and app_uid is None:
        return "", ""
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,15}", wan) or wan in (IFACE, "lo"):
        raise ValueError("Недопустимый интерфейс для исключений")
    members = [str(n) for n in networks]
    if domains:
        members.append(str(POOL))
    prefix = f"add rule inet {GUARD}"
    rules = [
        f"add chain inet {GUARD} select_path {{ type route hook output priority mangle; policy accept; }}",
        f'{prefix} select_path oifname != "{IFACE}" return',
        f"{prefix} select_path meta l4proto {{ tcp, udp }} th dport {{ 53, 853 }} return",
    ]
    if lan:
        rules.append(f"{prefix} select_path ip daddr {lan[0]} return")
    if app_uid is not None:
        group = app_group(app_uid)
        level = group.count("/") + 1
        rules.append(
            f"{prefix} select_path meta nfproto ipv4 meta l4proto {{ tcp, udp }} "
            f'meta skuid {app_uid} socket cgroupv2 level {level} "{group}" meta mark set {BYPASS} return'
        )
    if members:
        invert = "!= " if policy["mode"] == "include" else ""
        rules.extend(
            [
                f"add set inet {GUARD} selected {{ type ipv4_addr; flags interval; auto-merge; }}",
                f"add element inet {GUARD} selected {{ {', '.join(members)} }}",
                f"{prefix} select_path ip daddr {invert}@selected meta mark set {BYPASS}",
            ]
        )
    if domains:
        rules.extend(
            [
                f"add map inet {GUARD} targets {{ type ipv4_addr : ipv4_addr; }}",
                # NF_IP_PRI_NAT_DST. Older nft versions reject the name dstnat on the output hook.
                f"add chain inet {GUARD} restore_ip {{ type nat hook output priority -100; policy accept; }}",
                f"{prefix} restore_ip ip daddr {POOL} dnat ip to ip daddr map @targets",
            ]
        )
    # Source selection preceded the mark change. Re-select the address of the
    # physical interface so a direct TCP/UDP connection never sends the TUN IP.
    rules.extend(
        [
            # OUTPUT's hook state can still report the original TUN after a
            # re-route. Check the final egress interface at POSTROUTING.
            f"add chain inet {GUARD} check_direct {{ type filter hook postrouting priority filter; policy accept; }}",
            f'{prefix} check_direct meta mark {BYPASS} oifname != "{wan}" drop',
            f"add chain inet {GUARD} direct_src {{ type nat hook postrouting priority srcnat; policy accept; }}",
            f'{prefix} direct_src oifname "{wan}" meta mark {BYPASS} masquerade',
        ]
    )
    allow = f"{prefix} output ip daddr {POOL} drop\n{prefix} output meta mark {BYPASS} accept\n"
    return "\n".join(rules) + "\n", allow


def guard_rules(host, port, dns, lan=None, *, policy=None, wan="", app_uid=None):
    extra, allow = split_rules(policy, wan, lan, app_uid) if policy else ("", "")
    bypass = ""
    if lan:
        subnet, dev = lan
        bypass = f'add rule inet {GUARD} output oifname "{dev}" ip daddr {subnet} accept\n'
    return f"""create table inet {GUARD}
{extra}add chain inet {GUARD} output {{ type filter hook output priority 100; policy drop; }}
add rule inet {GUARD} output oifname "lo" accept
add rule inet {GUARD} output meta nfproto ipv6 drop
add rule inet {GUARD} output meta mark {MARK} ip daddr {public_ip(host)} tcp dport {int(port)} accept
add rule inet {GUARD} output oifname "{IFACE}" ip daddr {public_ip(dns)} meta l4proto {{ tcp, udp }} th dport 53 accept
add rule inet {GUARD} output meta l4proto {{ tcp, udp }} th dport {{ 53, 853 }} drop
{bypass}{allow}add rule inet {GUARD} output oifname "{IFACE}" accept
add chain inet {GUARD} forward {{ type filter hook forward priority 100; policy drop; }}
"""


def preflight():
    resolver_ready()
    run("resolvectl", "status")
    rules = json.loads(run("ip", "-j", "-4", "rule", "show").stdout)
    if any(r.get("priority") == 1 or str(r.get("table")) == str(TABLE) for r in rules):
        raise ValueError("Конфликт правил маршрутизации")
    routes = json.loads(run("ip", "-j", "-4", "route", "show", "table", "all").stdout)
    if any(str(r.get("table")) == str(TABLE) for r in routes):
        raise ValueError("Таблица маршрутизации занята")


def route(dns, lan=None, *, resolver=None):
    # Install the exception before selecting this table, including for existing SSH flows.
    if lan:
        run("ip", "-4", "route", "add", "throw", lan[0], "table", str(TABLE), "proto", "189")
    run("ip", "-4", "route", "add", "default", "dev", IFACE, "table", str(TABLE))
    run("ip", "-4", "rule", "add", *RULE)
    run("resolvectl", "dns", IFACE, resolver or public_ip(dns))
    run("resolvectl", "domain", IFACE, "~.")
    run("resolvectl", "default-route", IFACE, "yes")
    run("resolvectl", "flush-caches")


def resolver_ready():
    run("systemctl", "is-active", "--quiet", "systemd-resolved.service")
    if Path("/etc/resolv.conf").resolve() != Path("/run/systemd/resolve/stub-resolv.conf"):
        raise ValueError("Требуется локальный stub systemd-resolved")


def route_device(host, marked=False):
    mark = ("mark", str(MARK)) if marked else ()
    routes = json.loads(run("ip", "-j", "-4", "route", "get", public_ip(host), *mark).stdout)
    if len(routes) != 1 or not routes[0].get("dev"):
        raise RuntimeError("Маршрут не подтверждён")
    return routes[0]["dev"]


def verify_route(host, dns, lan=None, *, resolver=None):
    resolver_ready()
    if lan:
        routes = json.loads(
            run(
                "ip", "-j", "-4", "route", "show", "table", str(TABLE), "type", "throw", "exact", lan[0]
            ).stdout
        )
        if len(routes) != 1 or direct_lan(lan[0]) != lan:
            raise RuntimeError("Изменилось исключение для локальной сети")
    for option, expected in (("dns", resolver or dns), ("domain", "~."), ("default-route", "yes")):
        status = run("resolvectl", option, IFACE).stdout
        if status.partition(":")[2].split() != [expected]:
            raise RuntimeError("Параметры DNS не подтверждены")
    if route_device(dns) != IFACE or route_device(host) != IFACE:
        raise RuntimeError("Маршрут вне туннеля")
    if route_device(host, marked=True) in (IFACE, "lo"):
        raise RuntimeError("Неверный внешний маршрут")


def unlock():
    # Serialize explicit recovery with the entire client lifecycle, including
    # direct systemd starts. Never infer ownership from a table name alone.
    with open("/run/demenzia-client.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        guard = Firewall(GUARD)
        rows = guard.read()
        if rows is not None and not guard.owned(rows):
            raise RuntimeError("Чужая таблица nftables оставлена без изменений")
        if not guard.marker.exists():
            return
        if any(name == IFACE for _, name in socket.if_nameindex()):
            raise RuntimeError("Сначала остановите клиент")
        run("ip", "-4", "rule", "del", *RULE, check=False)
        rules = json.loads(run("ip", "-j", "-4", "rule", "show").stdout)
        if any(str(r.get("table")) == str(TABLE) for r in rules):
            raise RuntimeError("Осталось правило маршрутизации")
        # The kernel removes the TUN default when the device closes, but not a throw route.
        routes = json.loads(
            run("ip", "-j", "-4", "route", "show", "table", "all", "type", "throw", "proto", "189").stdout
        )
        for route in routes:
            if str(route.get("table")) == str(TABLE):
                run("ip", "-4", "route", "del", "throw", route["dst"], "table", str(TABLE), "proto", "189")
        guard.remove()


FORWARD_FLAG = Path("/proc/sys/net/ipv4/ip_forward")
FORWARD_DIR = Path("/run/demenzia-forward")


def gateway_rules():
    table = "demenzia_gateway"
    rules = [
        f"create table inet {table}",
        f"add chain inet {table} guard {{ type filter hook forward priority 100; policy drop; }}",
    ]
    for slot in [*(p.slot for p in PROFILES.values()), *GUEST_CHANNELS]:
        name, client = f"dmzs{slot}", f"10.247.{slot}.2"
        rules.extend(
            [
                f'add rule inet {table} guard iifname "{name}" ip saddr {client} accept',
                f'add rule inet {table} guard oifname "{name}" ip daddr {client} '
                "ct state established,related accept",
            ]
        )
    return "\n".join(rules) + "\n"


def forwarding(action):
    # systemd owns this directory for the lifetime of the shared oneshot.
    firewall = Firewall("demenzia_gateway", FORWARD_DIR)
    owned = FORWARD_DIR / "forwarding"
    if action == "start":
        if FORWARD_FLAG.read_text().strip() == "1":
            return
        firewall.install(gateway_rules())
        with owned.open("x", encoding="ascii") as state:
            json.dump(firewall.snapshot, state)
        FORWARD_FLAG.write_text("1\n")
    elif action == "stop":
        if owned.exists():
            FORWARD_FLAG.write_text("0\n")
            owned.unlink()
        if firewall.marker.exists():
            firewall.remove()
    else:
        raise ValueError("Неверная операция")


def verify_gateway(profile_firewall):
    profile_firewall.verify()
    if FORWARD_FLAG.read_text().strip() != "1":
        raise RuntimeError("На сервере отключена пересылка IPv4")
    owned = FORWARD_DIR / "forwarding"
    if owned.exists():
        # The shared unit owns the table and its cleanup. Each profile checks
        # the original snapshot, even if it started after a policy change.
        firewall = Firewall("demenzia_gateway", FORWARD_DIR)
        rows = firewall.read()
        if not rows or not firewall.owned(rows) or rows != json.loads(owned.read_bytes()):
            raise RuntimeError("Изменились общие правила пересылки IPv4")


def uplink():
    routes = json.loads(run("ip", "-j", "-4", "route", "show", "default").stdout)
    if not routes:
        raise RuntimeError("Отсутствует внешний маршрут")
    metric = min(row.get("metric", 0) for row in routes)
    devices = {row.get("dev", "") for row in routes if row.get("metric", 0) == metric}
    if len(devices) != 1:
        raise RuntimeError("Неоднозначный внешний маршрут")
    return devices.pop()


def server_rules(profile, wan):
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,15}", wan) or wan in ("lo", IFACE) or wan.startswith("dmzs"):
        raise ValueError("Неподходящий внешний интерфейс")
    name = f"dmzs{profile.link}"
    table = f"demenzia_s{profile.link}"
    ip = profile.client
    # Dedicated Ubuntu endpoint only. Prevent access to host services, LAN,
    # cloud metadata, multicast and other VPN clients.
    return f"""create table inet {table}
add chain inet {table} input {{ type filter hook input priority -10; policy accept; }}
add rule inet {table} input iifname "{name}" ip saddr {ip} ip daddr {SHIELD_IP} meta l4proto {{ tcp, udp }} th dport {SHIELD_PORT} ct status dnat accept
add rule inet {table} input iifname "{name}" drop
add chain inet {table} forward {{ type filter hook forward priority -10; policy accept; }}
add rule inet {table} forward iifname "{name}" ip daddr {{ 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.0.0.0/24, 192.0.2.0/24, 192.168.0.0/16, 198.18.0.0/15, 198.51.100.0/24, 203.0.113.0/24, 224.0.0.0/3 }} drop
add rule inet {table} forward iifname "{name}" oifname "{wan}" ip saddr {ip} ct state new,established,related accept
add rule inet {table} forward iifname "{wan}" oifname "{name}" ip daddr {ip} ct state established,related accept
add rule inet {table} forward iifname "{name}" drop
add rule inet {table} forward oifname "{name}" drop
add chain inet {table} post {{ type nat hook postrouting priority srcnat; policy accept; }}
add rule inet {table} post iifname "{name}" oifname "{wan}" ip saddr {ip} masquerade
"""
