"""Regression checks using temporary files and mocked OS boundaries only."""
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import profiles
import network
import client
import manage


class Provisioning(unittest.TestCase):
    def test_request_validation(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":{"y":1,"y":2}}', b'{}' + b' ' * 65535):
            with self.assertRaises(ValueError):
                profiles.read_message(io.BytesIO(raw))
        for value in (True, 134744072, None):
            with self.assertRaises(ValueError):
                profiles.public_ip(value)
        for names in ([], ["magma", "magma"], ["invalid"]):
            with self.assertRaises(ValueError):
                client.gateway("9.9.9.9", "operator", 22, names)

    def test_bundle_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(client, "BASE", Path(tmp)):
            for name in client.SERVER_FILES:
                file = client.BASE / name
                file.parent.mkdir(exist_ok=True)
                file.write_bytes((ROOT / name).read_bytes())
            (client.BASE / "src/extra.pem").touch()
            with tarfile.open(fileobj=io.BytesIO(client.bundle())) as archive:
                self.assertEqual(archive.getnames(), list(client.SERVER_FILES))
            file.unlink()
            file.symlink_to(client.BASE / "LICENSE")
            with self.assertRaises(ValueError):
                client.bundle()

    def test_rollback_second_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = Path(tmp) / "one", Path(tmp) / "missing/two"
            first.write_bytes(b"before")
            with self.assertRaises(FileNotFoundError):
                manage.commit_files({first: b"after", second: b"partial"})
            self.assertEqual(first.read_bytes(), b"before")
            self.assertEqual(list(Path(tmp).iterdir()), [first])

    def test_invalid_batch_never_pins_first_peer(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(manage, "ETC", Path(tmp)):
            with patch.object(manage, "check_pin", side_effect=[b"ok", ValueError()]), \
                 patch.object(profiles.Profile, "identity") as create:
                with self.assertRaises(ValueError):
                    manage.enroll("register", {"kuz": "first", "magma": "second"})
                create.assert_not_called()
                self.assertFalse(list(Path(tmp).iterdir()))

    def test_bind_cannot_move_existing_endpoint(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(manage, "ETC", Path(tmp)):
            path = Path(tmp) / "client/kuz"
            path.mkdir(parents=True)
            for name in ("local.pem", "key.pem"):
                (path / name).touch()
            original = json.dumps({"host": "9.9.9.9"})
            (path / "endpoint.json").write_text(original)
            with patch.object(manage, "check_pin", return_value=b"cert"):
                with self.assertRaises(ValueError):
                    manage.enroll("bind", {"kuz": {"host": "8.8.8.8", "dns": "1.1.1.1",
                                                   "cert": "unused"}})
            self.assertEqual((path / "endpoint.json").read_text(), original)
            self.assertFalse((path / "peer.pem").exists())


if __name__ == "__main__":
    unittest.main()
