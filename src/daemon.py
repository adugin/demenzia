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


def close_worker(worker):
    with contextlib.suppress(BrokenPipeError):
        worker.stdin.close()
    worker.stdout.close()
    if worker.poll() is None:
        worker.kill()
    worker.wait()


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
        worker = profile.spawn("client", sock, tun, path)
        stack.callback(close_worker, worker)
        sock.close()
        if worker.stdout.read(1) != b"R":
            raise RuntimeError("Ошибка взаимной аутентификации")
        stack.callback(net.run, "resolvectl", "revert", net.IFACE, check=False)
        net.route(dns)
        worker.stdin.write(b"G")
        worker.stdin.flush()
        ready()
        while worker.poll() is None:
            try:
                worker.wait(timeout=10)
            except TimeoutExpired:
                net.run("nft", "list", "table", "inet", net.GUARD)
                net.run("systemctl", "is-active", "--quiet", "systemd-resolved.service")
        raise RuntimeError("Канал закрыт. Для снятия блокировки нажмите «Отключить»")


def serve(listener, profile, tun, path):
    # Handshake in bounded parallel workers. Only one authenticated worker
    # receives permission to consume TUN packets. New peers cannot evict it.
    workers = set()
    with selectors.DefaultSelector() as events:
        events.register(listener, selectors.EVENT_READ)
        active = None
        try:
            ready()
            while True:
                for key, _ in events.select():
                    if key.fileobj == listener:
                        conn, _ = listener.accept()
                        with conn:
                            if len(workers) < 8 and active is None:
                                worker = profile.spawn("server", conn, tun, path)
                                workers.add(worker)
                                events.register(worker.stdout, selectors.EVENT_READ, worker)
                        continue
                    worker = key.data
                    if worker.stdout.read(1) == b"R" and active is None:
                        try:
                            worker.stdin.write(b"G")
                            worker.stdin.flush()
                            active = worker
                            continue
                        except BrokenPipeError:
                            pass
                    events.unregister(worker.stdout)
                    if active is worker:
                        active = None
                    workers.remove(worker)
                    close_worker(worker)
        finally:
            for worker in workers:
                close_worker(worker)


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
