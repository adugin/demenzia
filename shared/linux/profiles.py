"""Shared profile registry and unprivileged TLS worker launcher."""

import errno
import fcntl
import ipaddress
import json
import hmac
import os
from pathlib import Path
import socket
import subprocess
import tempfile
from dataclasses import dataclass, replace

BASE = Path("/opt/demenzia")
ETC = Path("/etc/demenzia")
SAFE_PATH = "/usr/sbin:/usr/bin:/sbin:/bin"
GUEST_CHANNELS = range(16, 32)


def guest_name(channel):
    if type(channel) is not int or channel not in GUEST_CHANNELS:
        raise ValueError("Недопустимый номер гостевого канала")
    return f"device{channel}"


class Worker:
    """Own the process and its private supervisor channel together."""

    def __init__(self, process, channel, transport):
        self.process = process
        self.channel = channel
        self.transport = transport

    def authenticated(self):
        return self.channel.recv(2) == b"R"

    def grant(self, tun):
        if socket.send_fds(self.channel, [b"G"], [tun]) != 1:
            raise ConnectionError("Ошибка передачи интерфейса")

    def close(self):
        # Closing stdin wakes relay() without signalling a different UID.
        with self.transport:
            self.channel.close()
            try:
                self.process.wait(timeout=0.25)
            except subprocess.TimeoutExpired:
                # A pending TLS handshake cannot poll the control channel.
                try:
                    self.transport.shutdown(socket.SHUT_RDWR)
                except OSError as exc:
                    if exc.errno != errno.ENOTCONN:
                        raise
                self.process.wait(timeout=2)


def write_credentials(stream, files):
    # Keep each OpenSSL decoder inside its own record. No shared PEM cursor.
    for file in files:
        with file.open("rb") as source:
            data = source.read(16385)
        if not 0 < len(data) <= 16384:
            raise ValueError("Неверный размер ключа или сертификата")
        stream.write(len(data).to_bytes(2, "big"))
        stream.write(data)


@dataclass(frozen=True)
class Profile:
    slot: int
    title: str
    suite: str
    group: str = "-"
    channel: int | None = None

    def guest(self, channel):
        # The certificate slot always identifies the cipher suite, even for a guest.
        guest_name(channel)
        return replace(self, channel=channel)

    @property
    def link(self):
        return self.slot if self.channel is None else self.channel

    @property
    def port(self):
        return 46400 + self.link

    @property
    def client(self):
        return f"10.247.{self.link}.2"

    @property
    def gateway(self):
        return f"10.247.{self.link}.1"

    @property
    def env(self):
        return {
            "PATH": SAFE_PATH,
            "LD_LIBRARY_PATH": str(BASE / "lib"),
            "OPENSSL_ENGINES": str(BASE / "lib/engines-3"),
            "OPENSSL_CONF": str(BASE / ("gost.cnf" if self.group == "-" else "pq.cnf")),
        }

    def identity(self, path, role):
        """Generate the key only at its owner. Return public PEM."""
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        key, cert = path / "key.pem", path / "local.pem"
        if key.exists() != cert.exists():
            raise RuntimeError("Неполная пара ключа и сертификата")
        if not key.exists():
            args = (
                ["gost2012_512", "-pkeyopt", "paramset:A"]
                if self.group == "-"
                else ["EC", "-pkeyopt", "ec_paramgen_curve:secp384r1"]
            )
            with tempfile.TemporaryDirectory(dir=path) as tmp:
                private, public = Path(tmp) / key.name, Path(tmp) / cert.name
                self.openssl("genpkey", "-algorithm", *args, "-out", private)
                self.openssl(
                    "req",
                    "-new",
                    "-x509",
                    "-key",
                    private,
                    "-days",
                    "365",
                    *([] if self.group == "-" else ["-sha384"]),
                    "-subj",
                    f"/CN=DemenziaVPN-{role}-{self.slot}",
                    "-addext",
                    "basicConstraints=critical,CA:FALSE",
                    "-addext",
                    "extendedKeyUsage=" + role + "Auth",
                    "-out",
                    public,
                )
                self.validate_cert(public.read_text(encoding="ascii"), role)
                private.replace(key)
                public.replace(cert)
        return self.check_local(path, role)

    @staticmethod
    def credential(file):
        if file.is_symlink() or not file.is_file() or not 0 < file.stat().st_size <= 16384:
            raise ValueError("Отсутствует или повреждён файл профиля")
        return file

    def check_local(self, path, role):
        key = self.credential(path / "key.pem")
        if key.stat().st_mode & 0o077:
            raise ValueError("Закрытый ключ доступен другим пользователям")
        cert = self.credential(path / "local.pem")
        pem = cert.read_text(encoding="ascii")
        self.validate_cert(pem, role)
        if not hmac.compare_digest(
            self.openssl("pkey", "-in", key, "-pubout"),
            self.openssl("x509", "-in", cert, "-pubkey", "-noout"),
        ):
            raise ValueError("Закрытый ключ не соответствует сертификату")
        return pem

    def check_installed(self, path, role):
        """Validate existing credentials without generating or replacing any files."""
        self.check_local(path, role)
        peer = self.credential(path / "peer.pem").read_text(encoding="ascii")
        self.validate_cert(peer, "client" if role == "server" else "server")

    def validate_cert(self, pem, role):
        kind = "gost" if self.group == "-" else "hybrid"
        drop = os.geteuid() == 0
        result = subprocess.run(
            [BASE / "bin/demenzia-certcheck", kind, role, str(self.slot)],
            env=self.env,
            input=pem.encode("ascii"),
            timeout=10,
            cwd="/",
            user="demenzia" if drop else None,
            group="demenzia" if drop else None,
            extra_groups=[] if drop else None,
        )
        if result.returncode:
            raise ValueError(f"Проверьте срок, роль и параметры сертификата для {self.title}")

    def openssl(self, *args):
        return subprocess.run(
            [BASE / "bin/openssl", *args],
            env=self.env,
            timeout=20,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            check=True,
        ).stdout

    def spawn(self, role, sock, path):
        sock.setblocking(True)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        fd = os.memfd_create("credentials", os.MFD_ALLOW_SEALING | os.MFD_CLOEXEC)
        try:
            with os.fdopen(fd, "wb", closefd=False) as stream:
                write_credentials(stream, (path / "local.pem", path / "key.pem", path / "peer.pem"))
            os.lseek(fd, 0, os.SEEK_SET)
            fcntl.fcntl(
                fd,
                fcntl.F_ADD_SEALS,
                fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL,
            )
            parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
            transport = None
            try:
                with child:
                    transport = sock.dup()
                    process = subprocess.Popen(
                        [
                            BASE / "bin/demenzia-transport",
                            role,
                            str(sock.fileno()),
                            str(fd),
                            self.client,
                            self.suite,
                            self.group,
                        ],
                        env=self.env,
                        cwd="/",
                        pass_fds=(sock.fileno(), fd),
                        user="demenzia",
                        group="demenzia",
                        extra_groups=[],
                        stdin=child.fileno(),
                        stdout=subprocess.DEVNULL,
                    )
                return Worker(process, parent, transport)
            except BaseException:
                if transport is not None:
                    transport.close()
                parent.close()
                raise
        finally:
            os.close(fd)


AES = "TLS_AES_256_GCM_SHA384"
PROFILES = {
    "kuz": Profile(4, "Кузнечик · ГОСТ 2012-512", "GOST2012-KUZNYECHIK-KUZNYECHIKOMAC"),
    "magma": Profile(5, "Магма · ГОСТ 2012-512", "GOST2012-MAGMA-MAGMAOMAC"),
    # Keep slot 2 retired. Old endpoints and pins must not alias another profile.
    "p1024": Profile(3, "P-384 + ML-KEM-1024 · основной", AES, "SecP384r1MLKEM1024"),
    "x768": Profile(1, "X25519 + ML-KEM-768 · экспериментальный", AES, "X25519MLKEM768"),
}


def server_profile(root, name):
    if name in PROFILES:
        return PROFILES[name]
    for channel in GUEST_CHANNELS:
        if name == guest_name(channel):
            link = json.loads((root / "server" / name / "link.json").read_bytes())
            return PROFILES[link["profile"]].guest(channel)
    raise ValueError("Неизвестный серверный профиль")


def read_message(stream):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Повторяющиеся поля запроса")
        return obj

    raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("Слишком большой запрос")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def public_ip(value):
    if not isinstance(value, str):
        raise ValueError("Адрес должен быть строкой")
    ip = ipaddress.IPv4Address(value)
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        raise ValueError("Ожидается публичный IPv4-адрес")
    return str(ip)


def client_path(root, name, host=None):
    """Keep a legacy pin usable. Never reuse a key across different gateways."""
    if name not in PROFILES:
        raise ValueError("Неизвестный профиль")
    base = root / "client"
    legacy = base / name
    saved = legacy / "endpoint.json"
    if host is not None:
        host = public_ip(host)
        if saved.exists() and json.loads(saved.read_bytes())["host"] == host:
            return legacy
        return base / "nodes" / host / name
    if saved.exists():
        return legacy
    choices = list((base / "nodes").glob("*/" + name + "/endpoint.json"))
    if len(choices) > 1:
        raise ValueError("Укажите адрес сервера")
    return choices[0].parent if choices else legacy
