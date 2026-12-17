"""Bounded QR import and export. Only decode data, never navigate to embedded URLs."""

import base64
import io
import json

from PIL import Image
import qrcode
from qrcode.constants import ERROR_CORRECT_L
import zxingcpp

import policy
import preferences

ROUTES = b"demenzia:routes:1:"


def as_png(payload):
    if len(payload) > 2200:
        raise ValueError("Слишком много данных для QR. Используйте файл")
    code = qrcode.QRCode(error_correction=ERROR_CORRECT_L, box_size=6, border=4)
    code.add_data(payload, optimize=0)
    image = code.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def image_url(payload):
    return "data:image/png;base64," + base64.b64encode(as_png(payload)).decode("ascii")


def read_png(path, prefix):
    raw = preferences.read_limited(path, 5000000)
    with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG"]) as image:
        if image.width > 4096 or image.height > 4096:
            raise ValueError("Выберите изображение до 4096 × 4096 пикселей")
        qr = zxingcpp.read_barcode(
            image.convert("L"), formats=zxingcpp.BarcodeFormats(zxingcpp.BarcodeFormat.QRCode)
        )
    if not qr or not qr.valid or not qr.bytes.startswith(prefix) or len(qr.bytes) > 2200:
        raise ValueError("Нужен QR-код DemenziaVPN подходящего типа")
    return qr.bytes[len(prefix) :]


def encode_routes(rules):
    if not rules:
        raise ValueError("Добавьте хотя бы одно правило в разделе «Маршруты»")
    selected = policy.validate({"rules": rules, "mode": "all"})["rules"]
    return ROUTES + json.dumps(selected, separators=(",", ":")).encode()


def read_routes(path):
    return policy.parse_list(read_png(path, ROUTES).decode())
