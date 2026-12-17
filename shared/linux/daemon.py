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
import time
from subprocess import TimeoutExpired

sys.path.insert(0, str(Path(__file__).resolve().parent))
import network as net
from profiles import ETC, PROFILES, client_path, public_ip, server_profile


def stop(*_):
    raise SystemExit(0)


def ready():
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notify:
        notify.connect(os.environ["NOTIFY_SOCKET"].replace("@", "\0", 1))
        notify.sendall(b"READY=1")


def client(name):
    import policy
    import splitdns
    profile = PROFILES[name]
    options = Path(f"/run/demenzia-options-{name}.json")
    config = json.loads(options.read_bytes()) if options.exists() else {}
    path = client_path(ETC, name, config.get("host"))
    conf = json.loads((path / "endpoint.json").read_text())
    if "channel" in conf:
        profile = profile.guest(conf["channel"])
    host, dns = public_ip(conf["host"]), public_ip(config.get("dns", conf["dns"]))
    if config.get("host", host) != host:
        raise ValueError("Сервер не соответствует выбранному профилю")
    selection = policy.validate(config.get("policy", policy.DEFAULT))
    networks, domains = policy.split(selection)
    app_uid = config.get("app_uid")
    group_inode = net.app_inode(app_uid) if app_uid is not None else None
    with contextlib.ExitStack() as stack:
        lock = stack.enter_context(open("/run/demenzia-client.lock", "a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        profile.check_installed(path, "client")
        net.preflight()
        lan = net.direct_lan(net.lan_config())
        if any(device == net.IFACE for _, device in socket.if_nameindex()):
            raise RuntimeError("Интерфейс уже занят")
        # Install the fail-closed policy before activating a new interface.
        guard = net.Firewall(net.GUARD)
        wan = net.uplink() if networks or domains or group_inode else ""
        guard.install(net.guard_rules(host, profile.port, dns, lan, policy=selection, wan=wan,
                                      app_uid=app_uid))
        tun = net.tunnel(net.IFACE, profile.client, profile.gateway)
        stack.callback(os.close, tun)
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
        channel = resolver = None
        if domains:
            channel, resolver = stack.enter_context(splitdns.start(profile.client, dns, domains))
        net.route(dns, lan, resolver=resolver)

        def verify():
            net.verify_route(host, dns, lan, resolver=resolver)
            if wan and net.uplink() != wan:
                raise RuntimeError("Изменился основной интерфейс")
            if app_uid is not None and net.app_inode(app_uid) != group_inode:
                raise RuntimeError("Изменилась группа приложений")

        verify()
        guard.verify()
        worker.grant(tun)
        if worker.channel.recv(2) != b"A":
            raise RuntimeError("Интерфейс не принят транспортом")
        if app_uid is not None:
            marker = net.app_marker(app_uid, os.environ["INVOCATION_ID"])
            marker.write_text(str(group_inode), encoding="ascii")
            stack.callback(marker.unlink, missing_ok=True)
        ready()
        if channel:
            splitdns.supervise(worker, channel, guard, verify)
        while worker.process.poll() is None:
            try:
                worker.process.wait(timeout=5)
            except TimeoutExpired:
                guard.verify()
                verify()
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


def serve(listener, profile, tun, path, firewall):
    listener.setblocking(False)
    with selectors.DefaultSelector() as events:
        events.register(listener, selectors.EVENT_READ)
        with contextlib.closing(Admission(events, tun)) as admission:
            net.verify_gateway(firewall)
            ready()
            next_check = time.monotonic() + 5
            while True:
                if time.monotonic() >= next_check:
                    net.verify_gateway(firewall)
                    next_check = time.monotonic() + 5
                for key, _ in events.select(max(0, next_check - time.monotonic())):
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
    profile = server_profile(ETC, name)
    path = ETC / "server" / name
    profile.check_installed(path, "server")
    if net.FORWARD_FLAG.read_text().strip() != "1":
        raise RuntimeError("На сервере отключена пересылка IPv4")
    with contextlib.ExitStack() as stack:
        listener = stack.enter_context(socket.socket())
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("0.0.0.0", profile.port))  # noqa: S104 - public mTLS listener on the gateway
        device = f"dmzs{profile.link}"
        if any(name == device for _, name in socket.if_nameindex()):
            raise RuntimeError("Серверный интерфейс уже занят")
        firewall = net.Firewall(f"demenzia_s{profile.link}")
        if firewall.marker.exists():
            firewall.remove()
        firewall.install(net.server_rules(profile, net.uplink()))
        stack.callback(firewall.remove)
        tun = net.tunnel(device, profile.gateway, profile.client)
        stack.callback(os.close, tun)
        listener.listen(32)
        serve(listener, profile, tun, path, firewall)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    {"client": client, "server": server, "forward": net.forwarding}[sys.argv[1]](sys.argv[2])
