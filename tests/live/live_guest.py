"""Opt-in guest data plane. No root, TUN, system bus, host routes or saved identities.

Send the one-line public request on stdout to a trusted owner over a verified channel.
Return the verified public grant on stdin. The operator must revoke the temporary guest.
"""

from contextlib import closing
import json
import os
from pathlib import Path
import socket
import struct
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / path)
    for path in ("shared/linux", "clients/ubuntu", "build/desktop/router", "tests/native", "server/ubuntu")
]
import dns.message
import dns.rcode

import manage
import pairing
import profiles
from paired_transport import unprivileged


def ipv4_query(source, target, raw):
    # A single IPv4/UDP datagram for the worker's private TUN descriptor.
    udp = struct.pack("!HHHH", 53013, 53, len(raw) + 8, 0) + raw
    header = struct.pack(
        "!BBHHHBBH4s4s",
        0x45,
        0,
        20 + len(udp),
        0,
        0,
        64,
        17,
        0,
        socket.inet_aton(source),
        socket.inet_aton(target),
    )
    total = sum(struct.unpack("!10H", header))
    while total > 65535:
        total = (total & 65535) + (total >> 16)
    return header[:10] + struct.pack("!H", 65535 - total) + header[12:] + udp


def probe(profile, path, grant):
    with socket.create_connection((grant["host"], profile.port), timeout=10) as conn:
        with patch("subprocess.Popen", unprivileged):
            worker = profile.spawn("client", conn, path)
    with closing(worker):
        worker.channel.settimeout(15)
        assert worker.authenticated()
        peer, tap = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        with peer, tap:
            peer.settimeout(8)
            worker.grant(tap.fileno())
            assert worker.channel.recv(2) == b"A"
            for name, status in (
                ("example.org", dns.rcode.NOERROR),
                ("pagead2.googlesyndication.com", dns.rcode.NXDOMAIN),
            ):
                query = dns.message.make_query(name, "A")
                peer.send(ipv4_query(profile.client, grant["dns"], query.to_wire()))
                packet = peer.recv(1600)
                assert packet[0] == 0x45 and packet[9] == 17
                assert packet[12:16] == socket.inet_aton(grant["dns"])
                assert packet[16:20] == socket.inet_aton(profile.client)
                assert struct.unpack("!HH", packet[20:24]) == (53, 53013)
                reply = dns.message.from_wire(packet[28:])
                assert query.is_response(reply) and reply.rcode() == status
                assert status != dns.rcode.NOERROR or reply.answer


def main(name):
    with tempfile.TemporaryDirectory() as tmp:
        profiles.BASE = manage.ETC = base = Path(tmp)
        for directory in ("bin", "lib"):
            (base / directory).symlink_to(ROOT / "build/runtime" / directory)
        for cfg in ("gost.cnf", "pq.cnf"):
            (base / cfg).symlink_to(ROOT / "shared/native" / cfg)
        request = manage.pair_request({"profile": name})
        print(json.dumps(request), flush=True)
        grant = pairing.validate(profiles.read_message(sys.stdin.buffer), "grant")
        manage.accept_grant(grant)
        profile = profiles.PROFILES[name].guest(grant["channel"])
        path = profiles.client_path(base, name, grant["host"])
        profile.check_installed(path, "client")
        probe(profile, path, grant)
    print(name, "authenticated guest, DNS allow and DNS block OK", flush=True)


if __name__ == "__main__":
    if (
        len(sys.argv) != 3
        or sys.argv[1] != "--live"
        or sys.argv[2] not in profiles.PROFILES
        or os.geteuid() == 0
        or Path("/run/demenzia_lock.owner").exists()
        or Path("/sys/class/net/dmzvpn0").exists()
    ):
        raise SystemExit("Run unprivileged with --live <profile> and no active local VPN")
    main(sys.argv[2])
