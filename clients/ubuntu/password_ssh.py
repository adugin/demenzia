"""Password login for the desktop. Never pass credentials to a shell or subprocess."""

import base64
import hashlib
import io
import json
from pathlib import Path
import time

import paramiko

from profiles import read_message


class ConfirmHost(paramiko.MissingHostKeyPolicy):
    def __init__(self, confirm):
        self.confirm = confirm

    def missing_host_key(self, client, hostname, key):
        # A known server switching algorithms is also a key change.
        if client.get_host_keys().lookup(hostname):
            raise ValueError("Ключ SSH сервера изменился")
        digest = hashlib.sha256(key.asbytes()).digest()
        fingerprint = base64.b64encode(digest).decode("ascii").rstrip("=")
        if not self.confirm or not self.confirm(hostname, key.get_name(), "SHA256:" + fingerprint):
            raise ValueError("Ключ SSH не подтверждён")
        client.get_host_keys().add(hostname, key.get_name(), key)


def active_transport(connection):
    transport = connection.get_transport()
    if transport is None or not transport.is_active():
        raise ConnectionError("Соединение с VPS закрыто. Проверьте SSH")
    return transport


def login(host, user, port, password, confirm):
    directory = Path.home() / ".config" / "demenzia"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    pins = directory / f"known_hosts-{host}-{port}"
    connection = paramiko.SSHClient()
    try:
        connection.load_system_host_keys()
        if pins.exists():
            connection.load_host_keys(str(pins))
        connection.set_missing_host_key_policy(ConfirmHost(confirm))
        connection.connect(
            host,
            port=int(port),
            username=user,
            password=password,
            look_for_keys=False,
            allow_agent=False,
            timeout=12,
            banner_timeout=15,
            auth_timeout=20,
        )
        active_transport(connection).set_keepalive(20)
        if not pins.exists() and connection.get_host_keys():
            with pins.open("x", encoding="ascii") as file:
                for name, keys in connection.get_host_keys().items():
                    for kind, key in keys.items():
                        file.write(f"{name} {kind} {key.get_base64()}\n")
        return connection
    except BaseException as exc:
        connection.close()
        if isinstance(exc, paramiko.BadHostKeyException):
            raise ValueError("Ключ SSH изменился. Проверьте VPS через консоль провайдера") from exc
        if isinstance(exc, paramiko.AuthenticationException):
            raise ValueError("VPS отклонил логин или пароль SSH") from exc
        raise


def execute(connection, command, data=None, timeout=30, reply=False):
    # Consume both streams continuously, including long compiler output.
    deadline = time.monotonic() + timeout
    with active_transport(connection).open_session(timeout=15) as channel:
        channel.settimeout(30)
        channel.set_combine_stderr(not reply)
        channel.exec_command(command)
        if data is not None:
            channel.sendall(json.dumps(data).encode() if reply else data)
        channel.shutdown_write()
        output = bytearray()
        while True:
            if time.monotonic() >= deadline:
                raise TimeoutError("Превышено время операции SSH")
            if channel.recv_ready():
                chunk = channel.recv(32768)
                if reply:
                    output.extend(chunk)
                    if len(output) > 65536:
                        raise ValueError("Слишком большой ответ сервера")
            elif channel.recv_stderr_ready():
                channel.recv_stderr(32768)
            elif channel.exit_status_ready():
                break
            else:
                time.sleep(0.05)
        code = channel.recv_exit_status()
        if code != 0:
            raise RuntimeError(f"Команда на VPS завершилась с кодом {code}. Проверьте права и зависимости")
        if reply:
            return read_message(io.BytesIO(output))
