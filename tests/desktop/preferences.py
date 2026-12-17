"""Portable contract, legacy import and authenticated settings backup."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / path) for path in ("shared/linux", "clients/ubuntu")]
import preferences as prefs
from profiles import PROFILES


class Preferences(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.legacy = self.root / "server.json"
        self.legacy.write_text(
            json.dumps({"server": ["1.1.1.1", "root", "22", "8.8.8.8"], "profiles": list(PROFILES)})
        )
        self.data = prefs.load(self.root)

    def test_migrate_without_destroying_legacy(self):
        before = self.legacy.read_bytes()
        node = prefs.current(self.data)
        self.assertEqual(node["protocol"], "kuz")
        self.assertEqual(node["port"], 22)
        self.assertEqual(node["profiles"], list(PROFILES))
        data = prefs.upsert(self.data, {**node, "host": "9.9.9.9", "name": "Сервер Б"})
        self.assertEqual(len(data["servers"]), 2)
        prefs.save(data, self.root)
        self.assertEqual(self.legacy.read_bytes(), before)
        self.assertEqual(prefs.load(self.root), data)
        self.assertEqual((self.root / "settings.json").stat().st_mode & 0o777, 0o600)

    def test_schema_rejects_secrets_and_local_paths(self):
        for forbidden in ("password", "keyFile", "command", "device"):
            with self.assertRaises(ValueError):
                prefs.upsert(self.data, {**prefs.current(self.data), forbidden: "sensitive"})
        with self.assertRaises(ValueError):
            prefs.validate({**self.data, "version": 100})
        self.assertEqual(set(prefs.VALIDATOR.schema["$defs"]["protocol"]["enum"]), set(PROFILES))

    def test_guest_has_network_channels_but_no_ssh_identity(self):
        node = dict(
            name="Гость",
            host="9.9.9.9",
            dns="8.8.8.8",
            guest=True,
            channels={"kuz": 16},
            profiles=["kuz"],
            protocol="kuz",
        )
        data = prefs.upsert(self.data, node)
        self.assertEqual(prefs.current(data), node)
        for bad in (
            {"user": "root"},
            {"port": 22},
            {"channels": {"kuz": 4}},
            {"channels": {"magma": 17}},
            {"channels": {"kuz": 17.0}},
            {"guest": False},
        ):
            with self.assertRaises(ValueError):
                prefs.upsert(data, {**node, **bad})

    def test_authenticated_backup(self):
        password = "test example fixture"  # noqa: S105 - disposable encryption fixture
        blob = prefs.protect(self.data, password)
        self.assertNotIn(b"1.1.1.1", blob)
        self.assertNotEqual(prefs.protect(self.data, password), blob)
        self.assertEqual(prefs.unprotect(blob, password), self.data)
        with self.assertRaises(ValueError):
            prefs.unprotect(blob, password + "!")
        with self.assertRaises(ValueError):
            prefs.unprotect(blob[:-1] + bytes((blob[-1] ^ 1,)), password)


if __name__ == "__main__":
    unittest.main()
