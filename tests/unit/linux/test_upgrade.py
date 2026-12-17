"""Test upgrade and timer races with temporary files and an in-memory service manager."""

from contextlib import contextmanager
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import upgrade as u
import client

ROOT = Path(__file__).resolve().parents[3]


class Update(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root, self.data = base / "target", base / "data"
        self.root.mkdir()
        self.data.mkdir()
        self.original = {n: ("# fixture " + n).encode() for n in u.FILES[:4]}
        for n, data in self.original.items():
            (self.root / n).write_bytes(data)
        self.token = "d" * 32
        self.running = {u.service("kuz"), u.service("x768"), "demenzia-forward.service"}
        self.initial = self.running.copy()
        self.busy, self.broken = False, False
        self.events = []
        refs = tuple(u.digest(self.root / n) for n in u.FILES[:4])
        mocks = patch.multiple(
            u,
            ROOT=self.root,
            DATA=self.data,
            UNITS=ROOT / "server/ubuntu",
            PREVIOUS=(refs,),
            call=self.simulate,
        )
        mocks.start()
        self.addCleanup(mocks.stop)

    def simulate(self, command, *args):
        self.events.append((command, *args))
        if command == "/usr/sbin/sshd":
            self.assertEqual(args, ("-t",))
        elif command == "/usr/bin/ss":
            return "connected" if self.busy else ""
        elif command == "/usr/bin/systemd-run":
            self.assertEqual(args[0], "--on-active=5min")
            self.assertTrue((self.data / "upgrade.py").is_file())
            self.assertEqual(args[-2:], ("rollback", self.token))
            self.running.add(args[2].removeprefix("--unit=") + ".timer")
        else:
            self.assertEqual(command, "/usr/bin/systemctl")
            action, *names = args
            if action == "show":
                return "active" if names[-1] in self.running else "inactive"
            if action == "start":
                if self.broken:
                    self.broken = False
                    raise RuntimeError("Simulated startup failure")
                self.running.update(names)
                self.running.add("demenzia-forward.service")
            elif action == "stop":
                self.running.difference_update(names)
            else:
                raise AssertionError(args)
        return ""

    def restored(self):
        self.assertEqual({p.name: p.read_bytes() for p in self.root.iterdir()}, self.original)
        self.assertEqual({n for n in self.running if n.endswith(".service")}, self.initial)
        self.assertFalse((self.data / "pending.json").exists())

    def test_timer_loses_race_after_commit(self):
        u.migrate(self.token)
        u.finish("commit", self.token)
        u.finish("rollback", self.token)
        self.assertEqual(self.running, self.initial)
        self.assertFalse((self.data / "pending.json").exists())
        for name in u.FILES:
            self.assertEqual(
                (self.root / name).read_bytes(),
                (ROOT / ("server/ubuntu" if name == "devices.py" else "shared/linux") / name).read_bytes(),
            )
        before = self.events[:]
        u.migrate(self.token)
        self.assertEqual(self.events[len(before) :], [("/usr/sbin/sshd", "-t")])

    def test_delayed_confirmation_cannot_override_rollback(self):
        u.migrate(self.token)
        u.finish("rollback", "e" * 32)
        self.assertTrue((self.data / "pending.json").exists())
        with self.assertRaises(RuntimeError):
            u.migrate("a" * 32)
        u.finish("rollback", self.token)
        self.restored()
        with self.assertRaises(RuntimeError):
            u.finish("commit", self.token)

    def test_old_units_restored_on_start_failure(self):
        self.broken = True
        with self.assertRaisesRegex(RuntimeError, "startup failure"):
            u.migrate(self.token)
        self.restored()

    def test_active_connection_or_local_edit_prevents_update(self):
        self.busy = True
        with self.assertRaisesRegex(RuntimeError, "Active VPN"):
            u.migrate(self.token)
        self.restored()
        self.busy = False
        (self.root / "profiles.py").write_bytes(b"# local change\n")
        with self.assertRaises(ValueError):
            u.migrate(self.token)
        self.assertFalse(any(c[1] == "stop" for c in self.events))
        self.assertEqual((self.root / "profiles.py").read_bytes(), b"# local change\n")

    def test_legacy_without_active_vpn_remains_stopped(self):
        self.running.clear()
        u.migrate(self.token)
        u.finish("commit", self.token)
        self.assertFalse(self.running)

    def test_fresh_ssh_is_required(self):
        args = ("8.8.8.8", "root", 22, ["kuz"], "", None)
        active = {"installed": True, "devices": False, "services": {"kuz": True}}
        for fail in (True, False):
            first, second = Mock(), Mock()

            @contextmanager
            def login(*args, fail=fail, second=second):
                if fail:
                    raise OSError("no new SSH session")
                yield second

            with (
                patch.object(client, "inspect_gateway", side_effect=[active, {**active, "devices": True}]),
                patch.object(client, "session", login),
                patch.object(client, "bundle", return_value=b"bundle"),
            ):
                if fail:
                    with self.assertRaises(RuntimeError):
                        client.upgrade_gateway(first, args)
                    self.assertIn("rollback", first.call_args.args[0])
                    second.assert_not_called()
                else:
                    self.assertTrue(client.upgrade_gateway(first, args)["devices"])
                    self.assertIn("commit", second.call_args.args[0])
                    self.assertEqual(first.call_count, 1)
