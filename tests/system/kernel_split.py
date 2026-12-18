"""Run only in an isolated test namespace, never on an active network."""

from pathlib import Path
from contextlib import ExitStack
import select
import errno
import os
import socket
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / path) for path in ("shared/linux", "clients/ubuntu")]
import network as net
from profiles import GUEST_CHANNELS, PROFILES

LAN_PEER = "192.168.2.20"


def check_gateway_links():
    with ExitStack() as stack:

        def install(name, rules):
            fw = net.Firewall(name)
            fw.install(rules)
            stack.callback(fw.remove)
            fw.verify()
            return fw

        shared = install("demenzia_gateway", net.gateway_rules())
        profiles = [PROFILES["kuz"].guest(slot) for slot in GUEST_CHANNELS] + [PROFILES["kuz"]]
        links = [install(f"demenzia_s{p.link}", net.server_rules(p, "outside")) for p in profiles]
        links[0].remove()
        for fw in links[1:]:
            fw.verify()
        shared.verify()
    assert not net.Firewall("demenzia_gateway").read()
    print("Guest rules coexist and retire independently of the main link")


def check_applications():
    # The container needs read-only visibility of its actual cgroup path.
    import re

    group = Path("/proc/self/cgroup").read_text().strip().removeprefix("0::/").rstrip("/")
    if not group:
        if "--apps" in sys.argv:
            raise RuntimeError("Run with --cgroupns=host and read-only cgroupfs")
        return
    if not re.fullmatch(r"[a-zA-Z0-9_/.-]+", group) or not Path("/sys/fs/cgroup", group).is_dir():
        raise RuntimeError("Unexpected container cgroup")
    for uid in [os.geteuid(), os.geteuid() + 1]:
        for domains in (False, True):
            with tempfile.TemporaryDirectory() as temp:
                guard = net.Firewall(net.GUARD, Path(temp))
                settings = (
                    dict(mode="include", rules=["*.example.org"]) if domains else dict(mode="all", rules=[])
                )
                with patch.object(net, "app_group", return_value=group):
                    rules = net.guard_rules(
                        "8.8.4.4",
                        46404,
                        "1.1.1.1",
                        ("192.168.2.0/24", "management"),
                        policy=settings,
                        wan="outside",
                        app_uid=uid,
                    )
                guard.install(rules)
                if domains:
                    guard.add_targets([("198.18.1.3", "8.8.8.8")])
                dest = "198.18.1.3" if domains else "8.8.8.8"
                for tcp in (False, True):
                    direct = uid == os.geteuid()
                    observe(dest, "wan" if direct else "tun", wan if direct else tun, "8.8.8.8", tcp=tcp)
                    observe("1.1.1.1", "tun", tun, "1.1.1.1", port=53, tcp=tcp)
                    observe(LAN_PEER, "lan", lan, LAN_PEER, port=22, tcp=tcp)
                observe("9.9.9.9", None, None, None, port=53)
                guard.verify()
                guard.remove()
    print("Application routing: real socket match, wrong UID, TCP/UDP, protected DNS and LAN OK")


def link(device, source, next_hop):
    tap = "tap" + device
    net.run("ip", "link", "add", device, "type", "veth", "peer", "name", tap)
    for name in (device, tap):
        net.run("ip", "link", "set", name, "up")
    net.run("ip", "addr", "add", source + "/24", "dev", device)
    mac = Path("/sys/class/net", tap, "address").read_text().strip()
    net.run("ip", "neigh", "add", next_hop, "lladdr", mac, "nud", "permanent", "dev", device)
    sniffer = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0800))
    sniffer.bind((tap, 0))
    return sniffer


def observe(target, wanted, source, expected, port=443, tcp=False):
    with socket.socket(type=socket.SOCK_STREAM if tcp else socket.SOCK_DGRAM) as app:
        app.setblocking(False)
        if tcp:
            app.connect_ex((target, port))
        else:
            try:
                app.sendto(b"test", (target, port))
            except PermissionError:
                pass
        until = time.monotonic() + 0.25
        while time.monotonic() < until:
            for sock in select.select(list(taps), [], [], max(0, until - time.monotonic()))[0]:
                frame = sock.recv(2048)
                if len(frame) < 38 or frame[23] != (6 if tcp else 17):
                    continue
                got = (taps[sock], socket.inet_ntoa(frame[26:30]), socket.inet_ntoa(frame[30:34]))
                assert got == (wanted, source, expected), (target, got, (wanted, source, expected))
                return
        assert wanted is None, (target, wanted, "missing packet")


def isolated_user_namespace():
    """Accept only a fresh PID 1 with a single, unprivileged host UID mapping."""
    if sys.argv[1:] != ["--netns"] or os.getpid() != 1:
        return False
    mapping = Path("/proc/self/uid_map").read_text().split()
    if len(mapping) != 3 or mapping[0] != "0" or mapping[1] == "0" or mapping[2] != "1":
        return False
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines())
    # CAP_NET_ADMIN and CAP_NET_RAW are sufficient for nftables and packet observation.
    return (
        all(int(status[field], 16) == 0x3000 for field in ("CapEff", "CapPrm", "CapBnd"))
        and int(status["NoNewPrivs"]) == 1
        and Path("/run").is_mount()
        and Path("/tmp").is_mount()  # noqa: S108 - check the isolated mount, no file is created here
    )


if __name__ == "__main__":
    if not (Path("/.dockerenv").is_file() or isolated_user_namespace()):
        sys.exit("Use scripts/check-netns.sh or the isolated Docker test")
    if {name for _, name in socket.if_nameindex()} != {"lo"}:
        sys.exit("Requires an empty network namespace")
    check_gateway_links()
    wan, tun, lan = "192.0.2.2", "10.247.4.2", "192.168.2.10"
    taps = {
        link("outside", wan, "192.0.2.1"): "wan",
        link(net.IFACE, tun, "10.247.4.1"): "tun",
        link("management", lan, LAN_PEER): "lan",
    }
    net.run("ip", "route", "add", "default", "via", "192.0.2.1", "dev", "outside")
    net.run("ip", "route", "add", "default", "via", "10.247.4.1", "dev", net.IFACE, "table", str(net.TABLE))
    net.run("ip", "route", "add", "throw", "192.168.2.0/24", "table", str(net.TABLE), "proto", "189")
    net.run("ip", "-4", "rule", "add", *net.RULE)
    if "--apps" in sys.argv:
        check_applications()
    for mode in ("exclude", "include"):
        with tempfile.TemporaryDirectory() as folder:
            guard = net.Firewall(net.GUARD, Path(folder))
            policy = {"mode": mode, "rules": ["*.example.org", "2.3.4.0/24", "1.1.1.1"]}
            guard.install(
                net.guard_rules(
                    "8.8.4.4",
                    46404,
                    "1.1.1.1",
                    ("192.168.2.0/24", "management"),
                    policy=policy,
                    wan="outside",
                )
            )
            guard.add_targets([("198.18.1.3", "8.8.8.8")])
            guard.verify()
            matched, other = (("wan", wan), ("tun", tun))
            if mode == "include":
                matched, other = other, matched
            for tcp in (False, True):
                observe("198.18.1.3", *matched, "8.8.8.8", tcp=tcp)
                observe("8.8.8.8", *other, "8.8.8.8", tcp=tcp)
                observe("2.3.4.5", *matched, "2.3.4.5", tcp=tcp)
                observe(LAN_PEER, "lan", lan, LAN_PEER, port=22, tcp=tcp)
                observe("1.1.1.1", "tun", tun, "1.1.1.1", port=53, tcp=tcp)
            observe("198.19.1.4", None, None, None)
            observe("9.9.9.9", None, None, None, port=53)
            guard.verify()
            net.run(
                "nft", "-f", "-", data=f"add element inet {net.GUARD} targets {{ 198.18.1.4 : 8.8.8.8 }}\n"
            )
            try:
                guard.verify()
            except RuntimeError:
                pass
            else:
                raise AssertionError("Unapproved mapping ignored")
            guard.remove()
            print(mode, "TCP, UDP, shared IP, CIDR, LAN, DNS, tamper detection OK")
    guard = net.Firewall(net.GUARD)
    guard.install(net.guard_rules("8.8.4.4", 46404, "1.1.1.1", ("192.168.2.0/24", "management")))
    net.run("ip", "link", "delete", net.IFACE)
    for tap in list(taps):
        if taps[tap] == "tun":
            tap.close()
            del taps[tap]
    guard.verify()
    observe(LAN_PEER, "lan", lan, LAN_PEER, port=22, tcp=True)
    with socket.socket(type=socket.SOCK_DGRAM) as probe:
        try:
            probe.sendto(b"DemenziaVPN", ("192.0.2.42", 443))
        except OSError as exc:
            assert exc.errno in (errno.EACCES, errno.EPERM)
        else:
            raise AssertionError("unguarded packet after loss of TUN")
    net.unlock()
    assert not guard.marker.exists() and not guard.read()
    assert str(net.TABLE) not in net.run("ip", "-4", "rule").stdout
    assert "table " + str(net.TABLE) not in net.run("ip", "-4", "route", "show", "table", "all").stdout
    observe("8.8.8.8", "wan", wan, "8.8.8.8")
    print("TUN loss: public traffic blocked, local SSH preserved and direct egress restored after unlock")
