"""Exercise the actual Paramiko adapter without opening a network connection."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / path) for path in ("shared/linux", "clients/ubuntu")]
import password_ssh


class SSH(unittest.TestCase):
    def test_closed_login_does_not_save_a_new_host(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(Path, "home", return_value=Path(tmp)),
            patch.object(password_ssh.paramiko, "SSHClient") as new,
        ):
            connection = new.return_value
            connection.get_transport.return_value = None
            with self.assertRaises(ConnectionError):
                password_ssh.login("192.0.2.1", "tester", 22, "", None)
            connection.close.assert_called_once()
            self.assertFalse(list(Path(tmp).rglob("known_hosts*")))

    def test_closed_connection_cannot_start_a_command(self):
        connection = Mock()
        transport = connection.get_transport.return_value
        transport.is_active.return_value = False
        with self.assertRaises(ConnectionError):
            password_ssh.execute(connection, "unused")
        transport.open_session.assert_not_called()


if __name__ == "__main__":
    unittest.main()
