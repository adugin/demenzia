"""Linux supervisor. It never executes commands received from the network."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import selectors
import signal
import socket
import sys
from subprocess import TimeoutExpired

sys.path.insert(0, "/opt/demenzia")
import network as net
from profiles import ETC, PROFILES, public_ip


def stop(*_):
    raise SystemExit(0)


def ready():
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notify:
        notify.connect(os.environ["NOTIFY_SOCKET"].replace("@", "\0", 1))
        notify.sendall(b"READY=1")


def client(name):
    path = ETC / "client" / name
    profile = PROFILES[name]
    conf = json.loads((path / "endpoint.json").read_text())
    host, dns = public_ip(conf["host"]), public_ip(conf["dns"])
    with contextlib.ExitStack() as stack:
        lock = stack.enter_context(open("/run/demenzia-client.lock", "a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        net.preflight()
        if any(device == net.IFACE for _, device in socket.if_nameindex()):
            raise RuntimeError("Интерфейс уже занят")
        tun = net.tunnel(net.IFACE, profile.client, profile.gateway)
        stack.callback(os.close, tun)
        # Fail closed even on handshake failure. Disconnect removes the lock.
        net.run("nft", "-f", "-", data=net.guard_rules(host, profile.port, dns))
        sock = stack.enter_context(socket.socket())
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_MARK, net.MARK)
        sock.settimeout(10)
        sock.connect((host, profile.port))
        worker = stack.enter_context(contextlib.closing(profile.spawn("client", sock, path)))
        sock.close()
        worker.channel.settimeout(20)
        if not worker.authenticated():
            raise RuntimeError("Ошибка взаимной аутентификации")
        stack.callback(net.run, "resolvectl", "revert", net.IFACE, check=False)
        net.route(dns)
        worker.grant(tun)
        if worker.channel.recv(2) != b"A":
            raise RuntimeError("Интерфейс не принят транспортом")
        ready()
        while worker.process.poll() is None:
            try:
                worker.process.wait(timeout=10)
            except TimeoutExpired:
                net.run("nft", "list", "table", "inet", net.GUARD)
                net.run("systemctl", "is-active", "--quiet", "systemd-resolved.service")
        raise RuntimeError("Канал закрыт. Для снятия блокировки нажмите «Отключить»")


class Admission:
    """Bound pending handshakes. A failed or late worker cannot evict the owner."""
    LIMIT = 8

    def __init__(self, events, tun):
        self.events = events
        self.tun = tun
        self.workers = set()
        self.active = None

    def accept(self, conn, profile, path):
        if self.active is not None or len(self.workers) >= self.LIMIT:
            return
        worker = profile.spawn("server", conn, path)
        try:
            self.events.register(worker.channel, selectors.EVENT_READ, worker)
            self.workers.add(worker)
        except BaseException:
            worker.close()
            raise

    def discard(self, worker):
        self.events.unregister(worker.channel)
        self.workers.remove(worker)
        if self.active is worker:
            self.active = None
        worker.close()

    def update(self, worker):
        if worker not in self.workers:
            return
        if self.active is None:
            try:
                if worker.authenticated():
                    worker.grant(self.tun)
                    self.active = worker
            except OSError:
                pass
            if self.active is worker:
                # Close other pending sessions, including events already in this batch.
                for pending in self.workers - {worker}:
                    self.discard(pending)
                return
        self.discard(worker)

    def close(self):
        for worker in tuple(self.workers):
            self.discard(worker)


def serve(listener, profile, tun, path):
    listener.setblocking(False)
    with selectors.DefaultSelector() as events:
        events.register(listener, selectors.EVENT_READ)
        with contextlib.closing(Admission(events, tun)) as admission:
            ready()
            while True:
                for key, _ in events.select():
                    if key.fileobj is not listener:
                        admission.update(key.data)
                        continue
                    try:
                        conn, _ = listener.accept()
                    except (BlockingIOError, ConnectionAbortedError):
                        continue
                    with conn:
                        try:
                            admission.accept(conn, profile, path)
                        except ConnectionError:
                            continue


def server(name):
    profile = PROFILES[name]
    path = ETC / "server" / name
    if not all((path / file).is_file() for file in ("key.pem", "local.pem", "peer.pem")):
        raise RuntimeError("Сначала зарегистрируйте клиента")
    if Path("/proc/sys/net/ipv4/ip_forward").read_text().strip() != "1":
        raise RuntimeError("На сервере отключена пересылка IPv4")
    with contextlib.ExitStack() as stack:
        listener = stack.enter_context(socket.socket())
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("0.0.0.0", profile.port))
        tun = net.tunnel(f"dmzs{profile.slot}", profile.gateway, profile.client)
        stack.callback(os.close, tun)
        net.run("nft", "-f", "-", data=net.server_rules(profile))
        stack.callback(net.run, "nft", "delete", "table", "inet", f"demenzia_s{profile.slot}")
        listener.listen(32)
        serve(listener, profile, tun, path)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    {"client": client, "server": server}[sys.argv[1]](sys.argv[2])
