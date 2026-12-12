"""Only the privileged supervisor may call these Linux networking primitives."""
import fcntl
import json
import os
from pathlib import Path
import socket
import struct
import subprocess

from profiles import SAFE_PATH, public_ip

IFACE = "dmzvpn0"
TABLE = 45671
MARK = 0xD3E1
GUARD = "demenzia_lock"
RULE = ["priority", "1", "not", "fwmark", str(MARK), "lookup", str(TABLE),
        "protocol", "189"]


def run(*cmd, data=None, check=True):
    return subprocess.run(cmd, input=data, capture_output=True, text=True, timeout=8,
                          env={"PATH": SAFE_PATH, "LC_ALL": "C"}, check=check)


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


def guard_rules(host, port, dns):
    # Drop even established flows on other interfaces. Only the marked
    # transport socket can bypass policy routing and the output filter.
    return f"""create table inet {GUARD}
add chain inet {GUARD} output {{ type filter hook output priority 100; policy drop; }}
add rule inet {GUARD} output oifname "lo" accept
add rule inet {GUARD} output meta nfproto ipv6 drop
add rule inet {GUARD} output meta mark {MARK} ip daddr {public_ip(host)} tcp dport {int(port)} accept
add rule inet {GUARD} output oifname "{IFACE}" ip daddr {public_ip(dns)} meta l4proto {{ tcp, udp }} th dport 53 accept
add rule inet {GUARD} output meta l4proto {{ tcp, udp }} th dport {{ 53, 853 }} drop
add rule inet {GUARD} output oifname "{IFACE}" accept
add chain inet {GUARD} forward {{ type filter hook forward priority 100; policy drop; }}
"""


def preflight():
    run("systemctl", "is-active", "--quiet", "systemd-resolved.service")
    run("resolvectl", "status")
    if Path("/etc/resolv.conf").resolve() != Path("/run/systemd/resolve/stub-resolv.conf"):
        raise ValueError("Требуется локальный stub systemd-resolved")
    rules = json.loads(run("ip", "-j", "-4", "rule", "show").stdout)
    if any(r.get("priority") == 1 or str(r.get("table")) == str(TABLE) for r in rules):
        raise ValueError("Конфликт правил маршрутизации")
    routes = json.loads(run("ip", "-j", "-4", "route", "show", "table", "all").stdout)
    if any(str(r.get("table")) == str(TABLE) for r in routes):
        raise ValueError("Таблица маршрутизации занята")


def route(dns):
    run("ip", "-4", "route", "add", "default", "dev", IFACE, "table", str(TABLE))
    run("ip", "-4", "rule", "add", *RULE)
    run("resolvectl", "dns", IFACE, public_ip(dns))
    run("resolvectl", "domain", IFACE, "~.")
    run("resolvectl", "default-route", IFACE, "yes")
    run("resolvectl", "flush-caches")
    if dns not in run("resolvectl", "dns", IFACE).stdout.split():
        raise RuntimeError("DNS не подтверждён")
    if "~." not in run("resolvectl", "domain", IFACE).stdout.split():
        raise RuntimeError("Домен маршрутизации DNS не подтверждён")
    if json.loads(run("ip", "-j", "route", "get", dns).stdout)[0]["dev"] != IFACE:
        raise RuntimeError("Адрес DNS вне туннеля")


def unlock():
    # Only invoked on explicit disconnect, never on unexpected worker exit.
    if run("nft", "list", "table", "inet", GUARD, check=False).returncode:
        tables = run("nft", "list", "tables").stdout.splitlines()
        if f"table inet {GUARD}" in tables:
            raise RuntimeError("Не удалось снять блокировку")
        return
    if any(name == IFACE for _, name in socket.if_nameindex()):
        raise RuntimeError("Сначала остановите клиент")
    run("ip", "-4", "rule", "del", *RULE, check=False)
    rules = json.loads(run("ip", "-j", "-4", "rule", "show").stdout)
    if any(str(r.get("table")) == str(TABLE) for r in rules):
        raise RuntimeError("Осталось правило маршрутизации")
    run("nft", "delete", "table", "inet", GUARD)


def server_rules(profile):
    name = f"dmzs{profile.slot}"
    table = f"demenzia_s{profile.slot}"
    ip = profile.client
    # Dedicated Ubuntu endpoint only. Prevent access to host services, LAN,
    # cloud metadata, multicast and other VPN clients.
    return f"""create table inet {table}
add chain inet {table} input {{ type filter hook input priority -10; policy accept; }}
add rule inet {table} input iifname "{name}" drop
add chain inet {table} forward {{ type filter hook forward priority -10; policy accept; }}
add rule inet {table} forward iifname "{name}" ip daddr {{ 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.168.0.0/16, 198.18.0.0/15, 224.0.0.0/3 }} drop
add rule inet {table} forward iifname "{name}" ip saddr {ip} ct state new,established,related accept
add rule inet {table} forward oifname "{name}" ip daddr {ip} ct state established,related accept
add rule inet {table} forward iifname "{name}" drop
add rule inet {table} forward oifname "{name}" drop
add chain inet {table} post {{ type nat hook postrouting priority srcnat; policy accept; }}
add rule inet {table} post iifname "{name}" ip saddr {ip} masquerade
"""
