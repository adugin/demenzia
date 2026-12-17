"""Public, versioned device pairing. No private keys, SSH account or executable data."""

import hashlib
import io
import json
import re
import ssl

from profiles import PROFILES, guest_name, public_ip, read_message

PREFIX = b"demenzia:access:1:"
LIMIT = 2200


def certificate_id(cert):
    if not isinstance(cert, str) or not re.fullmatch(
        r"-----BEGIN CERTIFICATE-----\n[A-Za-z0-9+/=\n]{100,8192}\n"
        r"-----END CERTIFICATE-----\n",
        cert,
    ):
        raise ValueError("Некорректный сертификат")
    der = ssl.PEM_cert_to_DER_cert(cert)
    if ssl.DER_cert_to_PEM_cert(der) != cert:
        raise ValueError("Нестандартный формат PEM")
    return hashlib.sha256(der).hexdigest()


def device_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("Неверный идентификатор устройства")
    return value


def label(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 48 or not value.isprintable():
        raise ValueError("Укажите название устройства до 48 символов")
    return value.strip()


def validate(packet, kind=None):
    fields = {"kind", "profile", "cert"}
    if (
        not isinstance(packet, dict)
        or not fields <= packet.keys()
        or not isinstance(packet["profile"], str)
        or packet["profile"] not in PROFILES
        or packet["kind"] not in ("request", "grant")
        or (kind and packet["kind"] != kind)
    ):
        raise ValueError("Ожидается запрос или ответ DemenziaVPN")
    if packet["kind"] == "grant":
        fields |= {"id", "host", "dns", "channel"}
    if set(packet) != fields:
        raise ValueError("Проверьте поля приглашения")
    certificate_id(packet["cert"])
    if packet["kind"] == "grant":
        public_ip(packet["host"])
        public_ip(packet["dns"])
        guest_name(packet["channel"])
        device_id(packet["id"])
    return packet


def encode(packet):
    raw = PREFIX + json.dumps(validate(packet), sort_keys=True, separators=(",", ":")).encode("ascii")
    if len(raw) > LIMIT:
        raise ValueError("Слишком большой код доступа")
    return raw


def decode(raw):
    if len(raw) > LIMIT or not raw.startswith(PREFIX):
        raise ValueError("Нужен код доступа DemenziaVPN")
    packet = validate(read_message(io.BytesIO(raw[len(PREFIX) :])))
    if encode(packet) != raw:
        raise ValueError("Содержимое кода было изменено")
    return packet


def fingerprint(packet):
    # Include the endpoint and client ID, not just the server's public key.
    digest = hashlib.sha256(encode(packet)).hexdigest()[:32].upper()
    return " ".join(digest[i : i + 4] for i in range(0, 32, 4))
