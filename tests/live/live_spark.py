"""Explicit live smoke test of an installed Linux client. Changes host routing."""

import argparse
import errno
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time

sys.path.insert(0, "/opt/demenzia")
import network
from profiles import ETC, PROFILES, SAFE_PATH, client_path, public_ip

MANAGE = ["/usr/bin/python3", "-IB", "/opt/demenzia/manage.py"]
SITES = ("https://api.ipify.org", "https://ipv4.icanhazip.com")
IFACE = network.IFACE


def log(*args):
    print(*args, flush=True)


def command(*args, timeout=12, check=True, desktop=False, data=None):
    kwargs = {}
    env = {"PATH": SAFE_PATH, "LC_ALL": "C"}
    if desktop:
        uid = int(os.environ["PKEXEC_UID"])
        import pwd

        kwargs = dict(user=uid, group=pwd.getpwuid(uid).pw_gid, extra_groups=[])
        env.update(
            XDG_RUNTIME_DIR=f"/run/user/{uid}", DBUS_SESSION_BUS_ADDRESS=f"unix:path=/run/user/{uid}/bus"
        )
    elif args[0] == "/usr/libexec/demenzia-session":
        env["PKEXEC_UID"] = str(int(os.environ["PKEXEC_UID"]))
    result = subprocess.run(
        args, input=data, check=check, capture_output=True, timeout=timeout, env=env, text=True, **kwargs
    )
    return result.stdout.strip()


def require(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def route(addr):
    return json.loads(command("ip", "-j", "-4", "route", "get", addr))[0]["dev"]


def outside(application=False):
    prefix = (
        ["/usr/bin/systemd-run", "--user", "--quiet", "--scope", "--slice=demenzia.slice", "--collect", "--"]
        if application
        else []
    )
    result = []
    for url in SITES:
        try:
            ip = command(
                *prefix,
                "/usr/bin/curl",
                "--disable",
                "--noproxy",
                "*",
                "-4fsS",
                "--connect-timeout",
                "4",
                "--max-time",
                "8",
                url,
                desktop=True,
            )
            result.append(public_ip(ip))
        except (ValueError, subprocess.SubprocessError) as exc:
            log("HTTPS", url, "failed", str(exc)[:160])
            result.append(None)
    log("HTTPS hashes", *[hashlib.sha256(ip.encode()).hexdigest()[:12] if ip else "-" for ip in result])
    return result


def counters():
    return [
        int(Path(f"/sys/class/net/{IFACE}/statistics/{direction}_bytes").read_text())
        for direction in ("rx", "tx")
    ]


def clean():
    require(not Path("/sys/class/net", IFACE).exists(), "TUN still exists")
    require(not network.Firewall(network.GUARD).marker.exists(), "lock remains")
    require(network.Firewall(network.GUARD).read() is None, "firewall remains")
    network.preflight()


def snapshot():
    def resolver(option):
        return sorted(line for line in command("resolvectl", option).splitlines() if "(veth" not in line)

    return (command("ip", "-4", "rule"), resolver("dns"), resolver("domain"), resolver("default-route"))


def check_filter(dns):
    for transport in ("+tcp", "+notcp"):
        for query, expected in (
            ("googleads.g.doubleclick.net", "NXDOMAIN"),
            ("pagead2.googlesyndication.com", "NXDOMAIN"),
            ("www.youtube.com", "NOERROR"),
            ("example.org", "NOERROR"),
        ):
            raw = command(
                "dig",
                "@" + dns,
                transport,
                "+tries=1",
                "+time=5",
                "+comments",
                "+noall",
                "+comments",
                query,
                "A",
                desktop=True,
            )
            require("status: " + expected + "," in raw, f"{transport} {query} expected {expected}")
    log("SHIELD", "DNS over UDP/TCP blocked ads, allowed YouTube and example.org")


def interrupt(name, peer, dev):
    # Simulate the supervisor disappearing before the explicit unlock step.
    # Do not run the public DNS or HTTPS tests after the transport has gone.
    guard = network.Firewall(network.GUARD)
    owner = guard.marker.read_bytes()
    command("systemctl", "stop", f"demenzia-client@{name}.service", timeout=32)
    require(not Path("/sys/class/net", IFACE).exists(), "TUN remained after service stopped")
    require(guard.marker.read_bytes() == owner and guard.owned(guard.read()), "guard lost on interruption")
    require(route(peer) == dev, "LAN route lost on interruption")
    # The documentation-only address cannot be a live user or a remote test service.
    with socket.socket(type=socket.SOCK_DGRAM) as probe:
        probe.settimeout(2)
        try:
            probe.sendto(b"DemenziaVPN", ("192.0.2.42", 443))
        except OSError as exc:
            require(exc.errno in (errno.EACCES, errno.EPERM), "unexpected packet failure")
        else:
            raise RuntimeError("unguarded packet after loss of TUN")
    log("RECOVERY", name, "TUN gone, output denied, management route intact")


def trial(
    name,
    host,
    dns,
    peer,
    dev,
    direct,
    baseline,
    original,
    shield=False,
    mode=None,
    apps=False,
    recovery=False,
):
    log("BEGIN", name)
    timer = "demenzia-smoke-" + secrets.token_hex(6)
    command("systemd-run", "--on-active=150s", "--unit=" + timer, *MANAGE, "disconnect")
    ok = False
    try:
        resolver = None
        settings = {
            "host": host,
            "dns": dns,
            "policy": {"mode": mode or "all", "rules": ["*.ipify.org", "geosite:youtube"] if mode else []},
        }
        if apps:
            command("/usr/bin/systemctl", "--user", "start", "demenzia.slice", desktop=True)
            settings["apps"] = True
        command(
            "/usr/libexec/demenzia-session",
            "connect",
            name,
            "--options",
            data=json.dumps(settings),
            timeout=105,
        )
        if mode:
            resolver = command("resolvectl", "dns", IFACE).partition(":")[2].strip()
            require(resolver.startswith(PROFILES[name].client + ":"), "missing DNS worker")
        log("CONNECTED", name, "LAN", route(peer), "internet", route("1.0.0.1"))
        require(route(peer) == dev, "LAN route changed")
        require(route("1.0.0.1") == IFACE, "public route missed TUN")
        network.verify_route(host, dns, (network.lan_config(), dev), resolver=resolver)
        require(command("systemctl", "is-active", f"demenzia-client@{name}") == "active", "not active")
        before = counters()
        answer = command(
            "dig", "+time=4", "+tries=1", "+short", "example.org", "A", desktop=True, check=False
        )
        direct_dns = command(
            "dig", "@" + dns, "+time=4", "+tries=1", "+short", "example.org", "A", desktop=True, check=False
        )

        def valid_dns(raw):
            return any(
                line and line[0].isdigit() and ipaddress.ip_address(line).version == 4
                for line in raw.splitlines()
            )

        log("DNS", name, "stub", valid_dns(answer), "tunnel", valid_dns(direct_dns))
        if shield:
            check_filter(dns)
        if mode:
            for proto in ("+tcp", "+notcp"):
                for site in ("www.youtube.com", "api.ipify.org"):
                    chosen = command("dig", "+time=5", "+tries=1", proto, "+short", site, "A", desktop=True)
                    log("SPLIT", mode, proto, site, "aliases", len(chosen.splitlines()))
                    require(
                        chosen
                        and all(
                            ipaddress.ip_address(item) in ipaddress.ip_network("198.18.0.0/15")
                            for item in chosen.splitlines()
                        ),
                        "alias missing",
                    )
                ads = command(
                    "dig",
                    proto,
                    "+tries=1",
                    "+time=5",
                    "+noall",
                    "+comments",
                    "pagead2.googlesyndication.com",
                    "A",
                    desktop=True,
                )
                require("status: NXDOMAIN," in ads, "shield bypassed by split DNS")
        observed = outside()
        if apps:
            invocation = command(
                "systemctl", "show", "--property=InvocationID", "--value", f"demenzia-client@{name}.service"
            )
            marker = network.app_marker(int(os.environ["PKEXEC_UID"]), invocation)
            require(marker.is_file(), "missing session-specific app marker")
            require(outside(application=True) == baseline, "application egress mismatch")
            require(outside() == [host] * len(SITES), "other applications escaped")
            log("APPS", "user scope direct, ordinary processes still on VPN")
        after = counters()
        delta = [b - a for a, b in zip(before, after, strict=True)]
        log("TRAFFIC", name, "rx/tx", *delta, "VPS matches", observed.count(host))
        time.sleep(7)
        require(command("systemctl", "is-active", f"demenzia-client@{name}") == "active", "session lost")
        require(route(peer) == dev, "LAN route drift")
        require(valid_dns(answer) and valid_dns(direct_dns), "DNS failed")
        expected = {"exclude": [baseline[0], host], "include": [host, baseline[1]]}.get(
            mode, [host] * len(SITES)
        )
        require(observed == expected and min(delta) > 0, "egress mismatch")
        if recovery:
            interrupt(name, peer, dev)
        ok = True
    except Exception as exc:
        log("FAIL", name, str(exc)[:250])
        if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
            log("Command error", exc.stderr[-550:].replace(host, "[VPS]"))
        log(
            command(
                "journalctl",
                "-u",
                f"demenzia-client@{name}",
                "-n",
                "18",
                "--no-pager",
                "-o",
                "cat",
                check=False,
            )[-1800:]
        )
    finally:
        command("/usr/libexec/demenzia-session", "disconnect", timeout=60)
        if apps and "marker" in locals():
            require(not marker.exists(), "application marker remains")
        clean()
        state = command(
            "systemctl", "show", f"demenzia-client@{name}.service", "-p", "ActiveState", "-p", "Result"
        ).splitlines()
        if set(state) != {"ActiveState=inactive", "Result=success"}:
            log("FAIL", name, state)
            ok = False
        else:
            log("STOP", name, "inactive success")
        require(route(peer) == dev and route("1.0.0.1") == direct, "routes not restored")
        require(snapshot() == original, "DNS or policy not restored")
        command("systemctl", "stop", timer + ".timer")
        require(outside() == baseline, "direct egress not restored")
        log("DISCONNECTED", name, "LAN, DNS, routes, firewall and IP restored")
    return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", required=True, action="store_true")
    parser.add_argument("--lan-peer", required=True)
    parser.add_argument("--shield", action="store_true")
    parser.add_argument("--apps", action="store_true", help="Test the user scope using the first profile")
    parser.add_argument(
        "--recovery", action="store_true", help="Stop the first test service before explicit unlock"
    )
    parser.add_argument("--split", action="store_true", help="Also test both modes using the first profile")
    parser.add_argument("names", nargs="+", choices=PROFILES)
    args = parser.parse_args()
    require(os.geteuid() == 0 and int(os.environ["PKEXEC_UID"]) > 0, "Use pkexec")
    peer = str(ipaddress.IPv4Address(args.lan_peer))
    cidr, dev = network.direct_lan(network.lan_config())
    require(
        ipaddress.ip_address(peer) in ipaddress.ip_network(cidr) and route(peer) == dev,
        "LAN management peer outside exclusion",
    )
    clean()
    require(
        not command(
            "systemctl",
            "list-units",
            "--no-legend",
            "--state=activating,active,deactivating",
            "demenzia-client@*.service",
        ),
        "client already active",
    )
    direct = route("1.0.0.1")
    original = snapshot()
    baseline = outside()
    require(None not in baseline and len(set(baseline)) == 1, "unreliable baseline")
    results = {}
    for name in args.names:
        endpoint = json.loads((client_path(ETC, name) / "endpoint.json").read_bytes())
        host, dns = public_ip(endpoint["host"]), public_ip(endpoint["dns"])
        require(host not in baseline, "already using gateway")
        results[name] = trial(
            name,
            host,
            dns,
            peer,
            dev,
            direct,
            baseline,
            original,
            args.shield,
            apps=args.apps and name == args.names[0],
            recovery=args.recovery and name == args.names[0],
        )
        if name == args.names[0] and args.split and results[name]:
            for mode in ("exclude", "include"):
                results[mode] = trial(name, host, dns, peer, dev, direct, baseline, original, True, mode)
                if not results[mode]:
                    break
    log("RESULT", json.dumps(results))
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
