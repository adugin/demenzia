"""Portable settings with no SSH password, OS-specific switches or key material."""

import json
import os
from pathlib import Path
import tempfile

from jsonschema import Draft202012Validator

import policy
from profiles import PROFILES, public_ip

HOME = Path.home() / ".config/demenzia"
HERE = Path(__file__).resolve().parent
SCHEMA = (HERE if (HERE / "contracts").exists() else HERE.parents[1]) / "contracts/settings-v1.schema.json"
VALIDATOR = Draft202012Validator(json.loads(SCHEMA.read_bytes()))
MAGIC = b"DemenziaVPN-settings-v1\0"
MAX_SIZE = 150000


def validate(data):
    if not VALIDATOR.is_valid(data):
        raise ValueError("Формат настроек не поддерживается или содержит лишние поля")
    seen = set()
    for node in data["servers"]:
        host = public_ip(node["host"])
        public_ip(node["dns"])
        if host in seen or node["protocol"] not in node["profiles"]:
            raise ValueError("Проверьте список серверов и выбранные протоколы")
        if not node["name"].strip() or not node["name"].isprintable():
            raise ValueError("Введите название сервера")
        if node.get("guest"):
            mapping = node["channels"]
            if (
                set(mapping) != set(node["profiles"])
                or len(set(mapping.values())) != len(mapping)
                or any(type(n) is not int for n in mapping.values())
            ):
                raise ValueError("Проверьте каналы гостевого доступа")
        elif node["port"] in (PROFILES[name].port for name in node["profiles"]):
            raise ValueError("Порт SSH совпадает с портом VPN")
        seen.add(host)
    if (seen and data["current"] not in seen) or (not seen and data["current"]):
        raise ValueError("Сервер по умолчанию отсутствует")
    return {**data, "routing": policy.validate(data["routing"])}


def current(data):
    return next((node for node in data["servers"] if node["host"] == data["current"]), {})


def upsert(data, node):
    entries = [item if item["host"] != node["host"] else node for item in data["servers"]]
    if node not in entries:
        entries.append(node)
    return validate({**data, "current": node["host"], "servers": entries})


def as_guest(data, grant, title):
    import pairing

    pairing.validate(grant, "grant")
    host, profile = grant["host"], grant["profile"]
    previous = next((node for node in data["servers"] if node["host"] == host), {})
    if previous and not previous.get("guest"):
        raise ValueError("Здесь уже есть профиль владельца этого сервера")
    mapping = {**previous.get("channels", {}), profile: grant["channel"]}
    node = dict(
        host=host,
        dns=grant["dns"],
        guest=True,
        channels=mapping,
        protocol=profile,
        profiles=[n for n in PROFILES if n in mapping],
        name=title.strip() or previous.get("name") or "Гостевой сервер",
    )
    return upsert(data, node)


def read_limited(path, maximum=MAX_SIZE):
    if not path.is_file():
        raise ValueError("Выберите обычный файл")
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("Слишком большой файл")
    return raw


def load(directory=HOME):
    path = directory / "settings.json"
    if path.exists():
        return validate(json.loads(read_limited(path)))
    state = {"version": 1, "servers": [], "current": "", "routing": {"mode": "all", "rules": []}}
    legacy = directory / "server.json"
    if legacy.exists():
        old = json.loads(read_limited(legacy))
        host, user, port, dns = old["server"]
        names = [name for name in PROFILES if name in old["profiles"]]
        if not names:
            raise ValueError("В прежней конфигурации нет известных профилей")
        return upsert(
            state,
            dict(
                name="Личный сервер",
                host=host,
                user=user,
                port=int(port),
                dns=dns,
                profiles=names,
                protocol=names[0],
            ),
        )
    return state


def write(path, data):
    """Private file, with atomic replacement on the same filesystem."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError("Выберите обычный файл")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def encode(data):
    raw = json.dumps(validate(data), separators=(",", ":"), ensure_ascii=False).encode()
    if len(raw) > MAX_SIZE - 128:
        raise ValueError("Слишком много настроек")
    return raw


def save(data, directory=HOME):
    write(directory / "settings.json", encode(data))


def cipher(password, salt):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    if not 12 <= len(password) <= 512:
        raise ValueError("Используйте пароль длиной от 12 до 512 знаков")
    kdf = Scrypt(salt=salt, length=32, n=2**16, r=8, p=1)
    return AESGCM(kdf.derive(password.encode("utf-8")))


def protect(data, password):
    salt, nonce = os.urandom(16), os.urandom(12)
    return MAGIC + salt + nonce + cipher(password, salt).encrypt(nonce, encode(data), MAGIC)


def unprotect(blob, password):
    from cryptography.exceptions import InvalidTag

    if not len(MAGIC) + 44 < len(blob) <= MAX_SIZE or not blob.startswith(MAGIC):
        raise ValueError("Нужен файл копии настроек DemenziaVPN")
    body = blob[len(MAGIC) :]
    try:
        raw = cipher(password, body[:16]).decrypt(body[16:28], body[28:], MAGIC)
    except InvalidTag as exc:
        raise ValueError("Неверный пароль или файл был изменён") from exc
    return validate(json.loads(raw))
