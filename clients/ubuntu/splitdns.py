"""Privileged half of the local DNS bridge. Handles only IPv4 address pairs."""

import json
import select
import socket
import subprocess
import time
from contextlib import contextmanager

from profiles import BASE, SAFE_PATH


@contextmanager
def start(address, upstream, domains):
    parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    with parent, child:
        parent.settimeout(10)
        process = subprocess.Popen(
            ["/usr/bin/python3", "-IB", str(BASE / "dnsworker.py")],
            stdin=child.fileno(),
            stdout=subprocess.DEVNULL,
            env={"PATH": SAFE_PATH},
            cwd="/",
            user="demenzia",
            group="demenzia",
            extra_groups=[],
        )
        child.close()
        try:
            parent.sendall(json.dumps({"bind": address, "dns": upstream, "domains": domains}).encode())
            raw = parent.recv(3)
            if len(raw) != 2 or int.from_bytes(raw, "big") < 1024:
                raise RuntimeError("Не удалось запустить обработчик доменных правил")
            yield parent, f"{address}:{int.from_bytes(raw, 'big')}"
        finally:
            parent.close()
            process.wait(timeout=6)


def handle(channel, guard):
    packet = channel.recv(513)
    if not packet or len(packet) % 8 or len(packet) > 512:
        raise RuntimeError("Нарушена связь с обработчиком доменных правил")
    pairs = [
        (socket.inet_ntoa(packet[i : i + 4]), socket.inet_ntoa(packet[i + 4 : i + 8]))
        for i in range(0, len(packet), 8)
    ]
    guard.add_targets(pairs)
    channel.sendall(b"A")


def supervise(worker, channel, guard, verify):
    next_check = time.monotonic() + 5
    while worker.process.poll() is None:
        if time.monotonic() >= next_check:
            guard.verify()
            verify()
            next_check = time.monotonic() + 5
        if select.select([channel], [], [], max(0, min(0.5, next_check - time.monotonic())))[0]:
            handle(channel, guard)
