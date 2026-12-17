"""Private AdGuard Home for the VPN gateway. The control API stays on loopback."""

import base64
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import sys
import time
from urllib.request import Request, build_opener, ProxyHandler

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profiles import ETC, read_message
from network import Firewall, run, SHIELD_IP as ADDRESS, SHIELD_PORT as PORT

CONTROL = "127.0.0.1:31539"
LINK = "dmzdns0"
ROOT = Path("/var/lib/demenzia-shield")
SECRET = ETC / "shield.pass"
LISTS = {
    1: "AdGuard DNS filter",
    5: "OISD Small",
    27: "OISD Big",
    34: "HaGeZi Normal",
    48: "HaGeZi Pro",
    44: "HaGeZi Threat Intelligence",
    18: "Phishing Army",
    53: "AWAvenue Mobile Ads",
    61: "HaGeZi Samsung",
    67: "HaGeZi Apple",
    60: "HaGeZi Xiaomi",
}
REGISTRY = "https://adguardteam.github.io/HostlistsRegistry/assets/filter_{}.txt"


def entries(enabled):
    if not isinstance(enabled, list) or not all(type(i) is int and i in LISTS for i in enabled):
        raise ValueError("Неизвестный список фильтрации")
    return [dict(id=i, name=name, enabled=i in enabled, url=REGISTRY.format(i)) for i, name in LISTS.items()]


def domains(values):
    if not isinstance(values, list) or len(values) > 500:
        raise ValueError("Допускается до 500 доменов")
    result = set()
    for domain in values:
        if not isinstance(domain, str):
            raise ValueError("Неверное имя домена")
        name = domain.strip().lower().rstrip(".").encode("idna").decode("ascii")
        if (
            not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}", name)
            or len(name) > 253
        ):
            raise ValueError("Введите домен без схемы и пути")
        result.add(name)
    return sorted(result)


def configuration(secret, bind=ADDRESS, port=PORT, api=CONTROL):
    import bcrypt

    return {
        "schema_version": 35,
        "log": {"enabled": True, "verbose": False},
        "http": {"address": api},
        "users": [
            {
                "name": "demenzia",
                "password": bcrypt.hashpw(secret.encode("ascii"), bcrypt.gensalt()).decode("ascii"),
            }
        ],
        "dns": {
            "bind_hosts": [bind],
            "port": port,
            "allowed_clients": ["10.247.0.0/16", "127.0.0.1"],
            "upstream_dns": ["https://1.1.1.1/dns-query", "https://1.0.0.1/dns-query"],
            "bootstrap_dns": ["1.1.1.1", "1.0.0.1"],
            "ratelimit": 100,
            "use_private_ptr_resolvers": False,
            "enable_dnssec": True,
            "hostsfile_enabled": False,
            "handle_ddr": False,
        },
        "querylog": {"enabled": False, "file_enabled": False},
        "statistics": {"enabled": True, "interval": "24h"},
        "filters": entries([34]),
        "filtering": {
            "filtering_enabled": True,
            "protection_enabled": True,
            "filters_update_interval": 24,
            "blocking_mode": "nxdomain",
        },
        "user_rules": [],
    }


def initialize():
    import yaml

    account = pwd.getpwnam("demenzia-dns")
    path = ROOT / "AdGuardHome.yaml"
    if SECRET.is_file() and path.is_file():
        return
    if SECRET.exists() or path.exists():
        raise RuntimeError("Проверьте существующие файлы фильтра")
    token = secrets.token_urlsafe(36)
    config = configuration(token)
    with SECRET.open("x", encoding="ascii") as file:
        file.write(token)
    with path.open("x", encoding="utf-8") as file:
        yaml.safe_dump(config, file, sort_keys=False)
        os.fchown(file.fileno(), account.pw_uid, account.pw_gid)


def dns_rules():
    # DNAT before per-tunnel input rules. No resolver is bound to the public NIC.
    return f"""create table inet demenzia_dns
add chain inet demenzia_dns ingress {{ type filter hook input priority -20; policy accept; }}
add rule inet demenzia_dns ingress iifname "lo" accept
add rule inet demenzia_dns ingress iifname "dmzs*" ip saddr 10.247.0.0/16 ip daddr {ADDRESS} meta l4proto {{ tcp, udp }} th dport {PORT} accept
add rule inet demenzia_dns ingress ip daddr {ADDRESS} drop
add chain inet demenzia_dns resolve {{ type nat hook prerouting priority -105; policy accept; }}
add rule inet demenzia_dns resolve iifname "dmzs*" ip saddr 10.247.0.0/16 meta l4proto {{ tcp, udp }} th dport 53 dnat ip to {ADDRESS}:{PORT}
"""


def network(action):
    guard = Firewall("demenzia_dns")
    marker = Path("/run/demenzia-dns-ifindex")
    if action == "up":
        if json.loads(run("ip", "-j", "addr", "show", "to", ADDRESS + "/32").stdout):
            raise RuntimeError("Служебный адрес DNS занят")
        guard.install(dns_rules())
        run("ip", "link", "add", LINK, "type", "dummy")
        marker.write_text(Path("/sys/class/net", LINK, "ifindex").read_text())
        run("ip", "address", "add", ADDRESS + "/32", "dev", LINK)
        run("ip", "link", "set", LINK, "up")
    elif action == "down":
        index = Path("/sys/class/net", LINK, "ifindex")
        if marker.exists():
            if index.exists():
                if index.read_text() != marker.read_text():
                    raise RuntimeError("Интерфейс DNS был заменён")
                run("ip", "link", "del", LINK)
            marker.unlink()
        if guard.marker.exists():
            guard.remove()


def api(path, data=None, timeout=15):
    auth = base64.b64encode(("demenzia:" + SECRET.read_text(encoding="ascii")).encode()).decode()
    request = Request(
        "http://" + CONTROL + "/control/" + path,
        data=None if data is None else json.dumps(data).encode(),
        headers={"Authorization": "Basic " + auth, "Content-Type": "application/json"},
    )
    with build_opener(ProxyHandler({})).open(request, timeout=timeout) as response:
        raw = response.read(2**20 + 1)
    if len(raw) > 2**20:
        raise ValueError("Превышен размер ответа фильтра")
    return json.loads(raw) if raw.strip().startswith((b"{", b"[")) else {}


def status():
    data = api("filtering/status")
    rules = data.get("user_rules", [])
    stats = api("stats")
    return dict(
        enabled=data["enabled"],
        interval=data.get("interval", 24),
        sources=[
            dict(
                id=f["id"],
                enabled=f["enabled"],
                name=LISTS.get(f["id"], f["name"]),
                count=f.get("rules_count", 0),
                updated=f.get("last_updated", ""),
            )
            for f in data["filters"]
            if f["id"] in LISTS
        ],
        allow=[r[4:-1] for r in rules if r.startswith("@@||") and r.endswith("^")],
        block=[r[2:-1] for r in rules if r.startswith("||") and r.endswith("^")],
        queries=stats.get("num_dns_queries", 0),
        blocked=stats.get("num_blocked_filtering", 0),
    )


def set_policy(settings):
    enabled = settings["enabled"]
    active = settings["sources"]
    allow, block = domains(settings["allow"]), domains(settings["block"])
    if type(enabled) is not bool or set(allow).intersection(block):
        raise ValueError("Проверьте исключения фильтра")
    desired = entries(active)
    if enabled and not active and not block:
        raise ValueError("Выберите хотя бы один источник")
    rules = ["@@||" + d + "^" for d in allow] + ["||" + d + "^" for d in block]
    before = api("filtering/status")
    current = {row["url"]: row for row in before["filters"]}
    changes = []
    try:
        # Start replacement sources before dropping any of the existing lists.
        for item in sorted(desired, key=lambda row: not row["enabled"]):
            url = item["url"]
            old = current[url]
            if old["enabled"] == item["enabled"]:
                continue
            api("filtering/set_url", {"url": url, "data": item}, 60)
            changes.append({"url": url, "data": {k: old[k] for k in ("url", "name", "enabled")}})
        api("filtering/set_rules", {"rules": rules})
        api("filtering/config", {"enabled": enabled, "interval": 24})
    except Exception:
        for change in reversed(changes):
            api("filtering/set_url", change, 60)
        api("filtering/set_rules", {"rules": before.get("user_rules", [])})
        api("filtering/config", {"enabled": before["enabled"], "interval": before["interval"]})
        raise


def control(request):
    action = request["action"]
    if action == "update":
        api("filtering/refresh", {"whitelist": False}, 90)
    elif action == "set":
        set_policy(request)
    elif action == "check":
        (name,) = domains([request["name"]])
        from urllib.parse import urlencode

        result = api("filtering/check_host?" + urlencode({"name": name}))
        return {
            "name": name,
            "reason": result.get("reason", ""),
            "rules": [r.get("text", "")[:200] for r in result.get("rules", [])[:4]],
        }
    elif action != "status":
        raise ValueError("Неизвестное действие")
    return status()


def main():
    os.umask(0o077)
    if os.geteuid() != 0:
        raise PermissionError()
    (action,) = sys.argv[1:]
    if action == "init":
        initialize()
    elif action in ("up", "down"):
        network(action)
    elif action == "ready":
        for _ in range(65):
            try:
                data = status()
                if not data["enabled"] or any(s["count"] for s in data["sources"] if s["enabled"]):
                    return
            except OSError:
                pass
            time.sleep(1)
        raise RuntimeError("Фильтры DNS не готовы")
    elif action == "control":
        import fcntl

        with open("/run/demenzia-shield.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            print(json.dumps(control(read_message(sys.stdin.buffer))))
    else:
        raise ValueError("Неизвестное действие")


if __name__ == "__main__":
    main()
