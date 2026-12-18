"""Unprivileged pairing and transport integration. Only ephemeral keys and loopback."""

from contextlib import closing, contextmanager, ExitStack
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / path) for path in ("shared/linux", "clients/ubuntu", "server/ubuntu")]
import client
import devices
import manage
import profiles

if os.geteuid() == 0:
    raise SystemExit("Run as a normal user")
os.umask(0o077)
BUILD = Path(os.environ.get("BUILD_DIR", ROOT / "build")).resolve()
HOST, DNS = "8.8.8.8", "1.1.1.1"  # metadata only, no Internet connections
rejects = TestCase().assertRaises


def datagram(src, dst, msg):
    return (
        struct.pack(
            "!BBHHHBBH4s4s",
            0x45,
            0,
            20 + len(msg),
            0,
            0,
            64,
            17,
            0,
            socket.inet_aton(src),
            socket.inet_aton(dst),
        )
        + msg
    )


REAL_POPEN = subprocess.Popen


def unprivileged(cmd, **kwargs):
    # A normal user cannot switch UIDs. The child still enforces geteuid() != 0.
    if (
        cmd[0] != profiles.BASE / "bin/demenzia-transport"
        or os.geteuid() == 0
        or kwargs.pop("user") != "demenzia"
        or kwargs.pop("group") != "demenzia"
        or kwargs.pop("extra_groups") != []
    ):
        raise PermissionError()
    return REAL_POPEN(cmd, **kwargs)


def relay(profile, client_path, server_path):

    with ExitStack() as scope:
        own = scope.enter_context
        server = own(socket.socket())
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        outgoing = own(socket.create_connection(server.getsockname(), timeout=5))
        incoming = own(server.accept()[0])
        with patch.object(subprocess, "Popen", unprivileged):
            left = own(closing(profile.spawn("server", incoming, server_path)))
            right = own(closing(profile.spawn("client", outgoing, client_path)))
        incoming.close()
        outgoing.close()
        taps = []
        for worker in (left, right):
            worker.channel.settimeout(12)
            assert worker.authenticated()
            peer, fd = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
            taps.append(own(peer))
            peer.settimeout(6)
            with fd:
                worker.grant(fd.fileno())
        assert right.channel.recv(2) == b"A"
        server_tun, client_tun = taps
        for size in (8, 1200, 1340):
            payload = os.urandom(size)
            request = datagram(profile.client, DNS, payload)
            reply = datagram(DNS, profile.client, payload)
            client_tun.send(request)
            assert server_tun.recv(1600) == request
            server_tun.send(reply)
            assert client_tun.recv(1600) == reply


class StubHost:
    """Scope systemd, SSH and port checks to an in-memory gateway."""

    def __init__(self):
        self.services = set()
        self.calls = []
        self.lost = False
        self.depth = 0
        self.fresh = 0

    def call(self, *args, check=True):
        cmd, *params = args
        self.calls.append(args)
        out, rc = "", 0
        if cmd == "/usr/sbin/sshd":
            assert params == ["-T"]
            out = "port 46416\n"
        elif cmd == "/usr/bin/systemd-run":
            assert params[0] == "--on-active=5min" and params[3:5] == ["/usr/bin/systemctl", "stop"]
            assert params[-1].startswith("demenzia-server@device")
            self.services.add(params[2].removeprefix("--unit=") + ".timer")
        else:
            assert cmd == "/usr/bin/systemctl"
            action, name = params
            assert name.startswith(("demenzia-server@device", "demenzia-guest-"))
            if action == "is-active":
                out, rc = ("active", 0) if name in self.services else ("inactive", 3)
            elif action == "start":
                assert any(s.endswith(".timer") for s in self.services)
                self.services.add(name)
            elif action == "stop":
                self.services.discard(name)
            else:
                raise AssertionError(action)
        return subprocess.CompletedProcess(args, rc, out, "")

    @contextmanager
    def session(self, *args):
        if self.depth and self.lost:
            raise ConnectionError("Simulated fresh SSH failure")
        self.depth += 1
        try:

            def run(command, **options):
                if command == "/usr/sbin/sshd -t":
                    assert self.depth == 2
                    self.fresh += 1
                    return
                assert command == "/usr/bin/python3 -IB /opt/demenzia/manage.py devices"
                data = options["data"]
                if data["action"] == "confirm":
                    assert self.depth == 2
                return devices.control(data)

            yield run
        finally:
            self.depth -= 1


def check():
    host = StubHost()
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(devices, "call", host.call),
        patch.object(client, "session", host.session),
        patch.object(client, "inspect_gateway", return_value={"devices": True}),
        patch.object(devices, "available", side_effect=lambda port: port != 46418),
    ):
        base = profiles.BASE = Path(tmp)
        for name in ("bin", "lib"):
            (base / name).symlink_to(BUILD / "runtime" / name)
        for name in ("pq.cnf", "gost.cnf"):
            (base / name).symlink_to(ROOT / "shared/native" / name)
        devices.ETC = base / "gateway"
        registry = devices.ETC / "server"
        registry.mkdir(parents=True)
        manage.ETC = base / "endpoint"

        def remote(action, **fields):
            return client.device_request(
                HOST, "root", 46417, list(profiles.PROFILES), dict(action=action, **fields), DNS
            )

        for index, name in enumerate(profiles.PROFILES):
            request = manage.pair_request({"profile": name})
            result = remote("issue", name="Устройство " + str(index + 1), request=request)
            grant = result["grant"]
            channel, device = 19 + index, grant["id"]
            assert grant["channel"] == channel
            assert remote("code", id=device)["grant"] == grant
            assert remote("issue", name="Повтор", request=request)["grant"] == grant
            assert len(result["devices"]) == index + 1 and host.fresh == index + 1
            assert host.services == {devices.unit(i) for i in range(19, channel + 1)}
            manage.accept_grant(grant)
            key = profiles.guest_name(channel)
            profile = profiles.server_profile(devices.ETC, key)
            local = profiles.client_path(manage.ETC, name, HOST)
            assert profile == profiles.PROFILES[name].guest(channel)
            assert json.loads((local / "endpoint.json").read_bytes())["channel"] == channel
            relay(profile, local, registry / key)
            print(name, "guest", channel, "loopback mTLS and bidirectional packets OK")

        before = host.services.copy()
        remote("stop", id=device)
        assert host.services == before - {devices.unit(channel)}
        host.lost = True
        with rejects(RuntimeError):
            remote("start", id=device)
        assert host.services == before - {devices.unit(channel)}
        host.lost = False
        remote("start", id=device)
        assert host.services == before
        remote("revoke", id=device)
        assert host.services == before - {devices.unit(channel)}
        assert not (registry / key).exists()
        assert not list((registry / "revoked" / device).iterdir())
        with rejects(ValueError):
            remote("issue", name="Replay", request=request)
        new = manage.pair_request({"profile": name})
        replacement = remote("issue", name="Замена", request=new)["grant"]
        assert replacement["channel"] == channel and replacement["id"] != device
        with rejects(ValueError):
            remote("revoke", id=device)
        assert host.services == before
        manage.accept_grant(replacement)
        with rejects(ValueError):
            manage.accept_grant(grant)
        with patch.object(devices, "available", return_value=False), rejects(ValueError):
            remote("issue", name="Нет места", request=manage.pair_request({"profile": "kuz"}))
        with rejects(ValueError):
            profiles.server_profile(devices.ETC, "../device19")
        print("SSH rollback, independent revocation, replay, capacity and stale channel protection OK")


if __name__ == "__main__":
    check()
