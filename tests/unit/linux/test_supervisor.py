"""Regression checks using temporary files and mocked OS boundaries only."""

import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

import profiles
import network
import client
import gateway_bundle
import manage
import daemon
import shield

ROOT = Path(__file__).resolve().parents[3]


class Shield(unittest.TestCase):
    def test_reserved_dns_endpoint(self):
        rules = shield.dns_rules()
        self.assertIn('iifname "dmzs*" ip saddr 10.247.0.0/16', rules)
        self.assertIn("th dport 53 dnat ip to 10.247.0.53:5453", rules)
        self.assertIn("ip daddr 10.247.0.53 drop", rules)
        for profile in profiles.PROFILES.values():
            guard = network.server_rules(profile, "eth0")
            self.assertIn(f"ip saddr {profile.client} ip daddr 10.247.0.53", guard)
            self.assertIn("th dport 5453 ct status dnat accept", guard)

    def test_filter_inputs(self):
        self.assertEqual(shield.domains(["Example.com.", "example.com"]), ["example.com"])
        for source in ([True], [999], ["https://third.party"]):
            with self.assertRaises(ValueError):
                shield.entries(source)
        for entry in ("@@||abc.ru", "https://foo.bar", "example.com\n||x.com", "a/b.example"):
            with self.assertRaises(ValueError):
                shield.domains([entry])

    @patch("shield.api")
    def test_restore_lists_on_rejected_change(self, api):
        before = {"filters": shield.entries([34]), "enabled": True, "interval": 24, "user_rules": []}
        api.side_effect = [before, {}, OSError(), {}, {}, {}]
        with self.assertRaises(OSError):
            shield.set_policy(dict(enabled=True, sources=[1], allow=[], block=[]))
        self.assertFalse(api.call_args_list[3].args[1]["data"]["enabled"])
        self.assertEqual(api.call_args_list[-1].args[1], {"enabled": True, "interval": 24})


class Provisioning(unittest.TestCase):
    def test_ssh_port_conflict(self):
        with self.assertRaises(ValueError):
            client.gateway("9.9.9.9", "root", 46404, ["kuz"])

    @patch("client.session")
    def test_fresh_login_before_cancelling_rollback(self, session):
        run, fresh = Mock(), session.return_value.__enter__.return_value
        args = ("9.9.9.9", "root", 22, ["kuz"], "", None)
        client.start_checked(run, args)
        self.assertIn("--on-active=5min", run.call_args_list[0].args[0])
        self.assertIn("systemctl start demenzia-server@kuz", run.call_args_list[1].args[0])
        session.assert_called_once_with(*args)
        self.assertEqual(fresh.call_args_list[0].args[0], "/usr/sbin/sshd -t")
        self.assertTrue(fresh.call_args_list[-1].args[0].endswith(".timer"))

    @patch("client.session", side_effect=TimeoutError)
    def test_ssh_loss_stops_gateway(self, session):
        run = Mock()
        with self.assertRaises(RuntimeError):
            client.start_checked(run, ("9.9.9.9", "root", 22, ["kuz"], "", None))
        self.assertIn("systemctl stop demenzia-server@kuz", run.call_args_list[2].args[0])

    def test_request_validation(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":{"y":1,"y":2}}', b"{}" + b" " * 65535):
            with self.assertRaises(ValueError):
                profiles.read_message(io.BytesIO(raw))
        for value in (True, 134744072, None):
            with self.assertRaises(ValueError):
                profiles.public_ip(value)
        for names in ([], ["magma", "magma"], ["invalid"]):
            with self.assertRaises(ValueError):
                client.gateway("9.9.9.9", "operator", 22, names)

    def test_registration_reply_limits(self):
        # Only local helper processes writing fixed data to stdout.
        cmd = [sys.executable, "-IB", "-c"]
        self.assertEqual(client.registration_reply(cmd + ['print("{}")'], {}), {})
        with self.assertRaises(ValueError):
            client.registration_reply(cmd + ['print("x" * 70000)'], {})
        with self.assertRaises(client.subprocess.TimeoutExpired):
            client.registration_reply(cmd + ["import time; time.sleep(10)"], {}, timeout=0.1)

    def test_bundle_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(client, "BASE", Path(tmp)):
            client.subprocess.run(
                [sys.executable, "-IB", ROOT / "clients/ubuntu/gateway_bundle.py", client.BASE],
                cwd=tmp,
                check=True,
            )
            required = {"LICENSE", "scripts/build.sh", "scripts/compile.sh", "scripts/install.sh"}
            for folder in ("server/ubuntu", "shared/native", "shared/linux"):
                required.update(
                    p.relative_to(ROOT).as_posix()
                    for p in (ROOT / folder).iterdir()
                    if p.suffix in {".py", ".sh", ".c", ".h", ".cnf", ".service"}
                )
            self.assertCountEqual(gateway_bundle.FILES, required)
            (client.BASE / "shared/linux/extra.pem").touch()
            (client.BASE / ".env").touch()
            with tarfile.open(fileobj=io.BytesIO(client.bundle())) as archive:
                self.assertCountEqual(archive.getnames(), required)
                for item in archive:
                    self.assertTrue(item.isfile())
                    self.assertEqual(archive.extractfile(item).read(), (ROOT / item.name).read_bytes())
            file = client.BASE / "server/ubuntu/bootstrap.sh"
            file.unlink()
            with self.assertRaises(ValueError):
                client.bundle()
            file.symlink_to(client.BASE / "LICENSE")
            with self.assertRaises(ValueError):
                client.bundle()

    def test_gateway_modules_load_without_a_client_checkout(self):
        # Isolated Python must be able to import the installed gateway without Qt or client modules.
        with tempfile.TemporaryDirectory() as tmp:
            for name in gateway_bundle.FILES:
                if name.endswith(".py") and not name.endswith("/upgrade.py"):
                    shutil.copyfile(ROOT / name, Path(tmp) / Path(name).name)
            subprocess.run(
                [
                    sys.executable,
                    "-IBS",
                    "-c",
                    "import sys; sys.path.insert(0, '.'); import daemon, manage, devices, shield",
                ],
                cwd=tmp,
                check=True,
            )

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
            with (
                patch.object(manage, "check_pin", side_effect=[b"ok", ValueError()]),
                patch.object(profiles.Profile, "identity") as create,
            ):
                with self.assertRaises(ValueError):
                    manage.enroll("register", {"kuz": "first", "magma": "second"})
                create.assert_not_called()
                self.assertFalse(list(Path(tmp).iterdir()))

    def test_legacy_pin_and_per_server_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = profiles.client_path(root, "kuz", "1.1.1.1")
            b = profiles.client_path(root, "kuz", "8.8.8.8")
            self.assertNotEqual(a, b)
            for path in (a, b):
                path.mkdir(parents=True)
                (path / "endpoint.json").write_text("{}")
            with self.assertRaises(ValueError):
                profiles.client_path(root, "kuz")
            legacy = root / "client/kuz"
            legacy.mkdir()
            (legacy / "endpoint.json").write_text('{"host":"9.9.9.9"}')
            self.assertEqual(profiles.client_path(root, "kuz", "9.9.9.9"), legacy)
            self.assertEqual(profiles.client_path(root, "kuz"), legacy)
            self.assertEqual(profiles.client_path(root, "kuz", "8.8.8.8"), b)
            with self.assertRaises(ValueError):
                profiles.client_path(root, "kuz", "../../")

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
                    manage.enroll("bind", {"kuz": {"host": "8.8.8.8", "dns": "1.1.1.1", "cert": "unused"}})
            self.assertEqual((path / "endpoint.json").read_text(), original)
            self.assertFalse((path / "peer.pem").exists())


class SessionHelper(unittest.TestCase):
    def test_application_routing_uses_only_pkexec_caller(self):
        import os

        with patch.dict(os.environ, {"PKEXEC_UID": "1000"}):
            options = manage.connect_options({"apps": True})
            self.assertEqual(options["app_uid"], 1000)
            self.assertNotIn("app_uid", manage.connect_options({"apps": False}))
            for bad in ({"apps": 1}, {"app_uid": 2}, {"apps": "other.slice"}):
                with self.assertRaises(ValueError):
                    manage.connect_options(bad)
        for uid in ("0", "-1", "4294967295", "21; bad"):
            with patch.dict(os.environ, {"PKEXEC_UID": uid}), self.assertRaises(ValueError):
                manage.connect_options({"apps": True})
        rules = network.guard_rules(
            "8.8.8.8", 46404, "1.1.1.1", policy=options["policy"], app_uid=1000, wan="wlan0"
        )
        self.assertIn(
            'meta skuid 1000 socket cgroupv2 level 4 "user.slice/user-1000.slice/'
            'user@1000.service/demenzia.slice"',
            rules,
        )
        self.assertLess(rules.index("53, 853"), rules.index("socket cgroupv2"))
        self.assertNotIn("@selected", rules)
        with self.assertRaises(ValueError):
            network.app_marker(1000, "../../bad")
        self.assertNotEqual(network.app_marker(1000, "0" * 32), network.app_marker(1000, "1" * 32))

    def test_desktop_options_cross_admin_boundary(self):
        request = {
            "host": "8.8.8.8",
            "dns": "1.1.1.1",
            "policy": {"mode": "exclude", "rules": ["*.ipify.org", "geosite:youtube"]},
        }
        self.assertEqual(manage.connect_options(request), request)
        default = manage.connect_options({"host": "8.8.8.8"})
        self.assertEqual(default["policy"], {"mode": "all", "rules": []})
        for bad in (None, ["host"], {"cmd": "true"}, {"host": "../"}, {"dns": "127.0.0.1"}):
            with self.assertRaises(ValueError):
                manage.connect_options(bad)

    def test_limited_grant_has_no_enrollment_access(self):
        from xml.etree import ElementTree

        xml = ElementTree.parse(ROOT / "clients/ubuntu/org.demenzia.vpn.policy")  # noqa: S314 - local policy
        self.assertEqual(len(xml.findall("action")), 1)
        self.assertEqual(xml.findtext("action/annotate"), "/usr/libexec/demenzia-session")
        self.assertNotIn("yes", [x.text for x in xml.findall("action/defaults/*")])
        for args in (
            ["prepare"],
            ["register"],
            ["bind"],
            ["pair"],
            ["accept"],
            ["devices"],
            ["connect", "kuz", "x"],
            ["connect", "../kuz"],
            ["connect", "x768", "--options", "x"],
            ["disconnect", "extra"],
        ):
            result = client.subprocess.run(
                ["/bin/sh", ROOT / "clients/ubuntu/demenzia-session", *args], capture_output=True, timeout=2
            )
            self.assertEqual(result.returncode, 2, args)
            self.assertEqual(result.stderr, b"", args)

    @patch("client.subprocess.run")
    def test_grant_resolves_to_the_dedicated_executable(self, run):
        client.admin("connect", "kuz")
        self.assertIn("/usr/libexec/demenzia-session", run.call_args.args[0])
        self.assertNotIn("/usr/bin/python3", run.call_args.args[0])
        client.admin("prepare")
        self.assertNotIn("/usr/libexec/demenzia-session", run.call_args.args[0])


class ExistingServer(unittest.TestCase):
    def state(self):
        return {
            "os": "ubuntu",
            "arch": "x86_64",
            "systemd": True,
            "tun": True,
            "installed": True,
            "partial": False,
            "services": {
                name: {"registered": True, "active": True} for name in [*profiles.PROFILES, "shield"]
            },
        }

    def test_incomplete_server_is_not_overwritten(self):
        for change in ({"partial": True}, {"arch": "aarch64"}, {"tun": False}, {"services": {}}):
            with self.assertRaises(ValueError):
                client.inspect_gateway(Mock(return_value={**self.state(), **change}))

    @patch("client.bundle", side_effect=AssertionError)
    @patch("client.admin")
    @patch("client.session")
    def test_repeat_does_not_rebuild_restart_or_replace_keys(self, session, admin, bundle):
        run = session.return_value.__enter__.return_value

        def execute(cmd, **kwargs):
            if "manage.py register" in cmd:
                return {"kuz": "peer"}
            if kwargs.get("reply"):
                return self.state()

        run.side_effect = execute
        admin.return_value = {"kuz": "local"}
        client.provision("8.8.8.8", "root", 22, "1.1.1.1", ["kuz"], progress=Mock(), start=True, shield=True)
        self.assertGreaterEqual(session.call_count, 3)
        self.assertEqual(admin.call_args_list[-1].args, ("bind",))
        self.assertEqual(admin.call_args_list[-1].kwargs["data"]["kuz"]["cert"], "peer")
        bundle.assert_not_called()
        self.assertFalse(
            any("systemctl start" in c.args[0] or "systemctl stop" in c.args[0] for c in run.call_args_list)
        )

    @patch("client.start_checked")
    def test_only_new_units_participate_in_rollback(self, start):
        state = self.state()
        state["services"]["magma"]["active"] = False
        client.ensure_started(Mock(), ("1.1.1.1", "root", 22, ["kuz", "magma"], "", None), state)
        self.assertEqual(start.call_args.args[1][3], ["magma"])

    @patch("client.bundle", return_value=b"tar")
    def test_fresh_gateway_gets_runtime_and_selected_filter(self, bundle):
        state = self.state()
        state["installed"] = False
        state["services"]["shield"]["registered"] = False
        run = Mock()
        client.ensure_runtime(run, state, True, Mock())
        setup = run.call_args_list[0]
        self.assertIn("bash server/ubuntu/bootstrap.sh", setup.args[0])
        self.assertIn("bash server/ubuntu/install-shield.sh", setup.args[0])
        self.assertEqual(setup.kwargs["data"], b"tar")
        self.assertIn("shield.py ready", run.call_args.args[0])


class SessionAdmission(unittest.TestCase):
    def setUp(self):
        self.admission = daemon.Admission(Mock(), 42)
        self.addCleanup(self.admission.close)

    def pending(self):
        worker = Mock()
        profile = Mock()
        profile.spawn.return_value = worker
        self.admission.accept(None, profile, "test")
        profile.spawn.assert_called_once_with("server", None, "test")
        worker.grant.assert_not_called()
        return worker

    def test_only_one_grant_for_concurrent_ready_events(self):
        first, second = self.pending(), self.pending()
        self.admission.update(first)
        self.admission.update(second)
        first.grant.assert_called_once_with(42)
        second.grant.assert_not_called()
        second.close.assert_called_once()
        self.assertIs(self.admission.active, first)
        self.admission.update(first)
        self.assertIsNone(self.admission.active)
        first.grant.assert_called_once()

    def test_failed_or_disappearing_handshake(self):
        first, second = self.pending(), self.pending()
        first.authenticated.return_value = False
        self.admission.update(first)
        first.grant.assert_not_called()
        second.grant.side_effect = BrokenPipeError()
        self.admission.update(second)
        self.assertIsNone(self.admission.active)
        self.assertFalse(self.admission.workers)

    def test_concurrency_cap(self):
        for _ in range(self.admission.LIMIT):
            self.pending()
        profile = Mock()
        self.admission.accept(None, profile, "test")
        profile.spawn.assert_not_called()


class FirewallOwnership(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.firewall = network.Firewall(network.GUARD, Path(tmp.name))
        self.firewall.marker.write_text("dmz_" + "b" * 32)
        self.owned = [{"chain": {"name": "dmz_" + "b" * 32}}]
        self.firewall.snapshot = self.owned
        self.firewall.rules = "expected rules"

    @patch("network.run")
    def test_foreign_table_never_deleted(self, run):
        with patch.object(self.firewall, "read", return_value=[{"chain": {"name": "other"}}]):
            with self.assertRaises(RuntimeError):
                self.firewall.remove()
            with self.assertRaises(RuntimeError):
                self.firewall.verify()
        run.assert_not_called()
        self.assertTrue(self.firewall.marker.exists())

    @patch("network.run")
    def test_reinstall_lost_rules_and_signal_failure(self, run):
        with patch.object(self.firewall, "read", return_value=None):
            with self.assertRaises(RuntimeError):
                self.firewall.verify()
        run.assert_called_once_with("nft", "-f", "-", data="expected rules")

    @patch("network.run")
    def test_repair_owned_table_in_one_operation(self, run):
        changed = self.owned + [{"rule": {}}]
        with patch.object(self.firewall, "read", return_value=changed):
            with self.assertRaises(RuntimeError):
                self.firewall.verify()
        run.assert_called_once_with(
            "nft", "-f", "-", data=("delete table inet demenzia_lock\nexpected rules")
        )

    @patch("network.run")
    @patch("network.resolver_ready")
    def test_dns_and_transport_drift(self, ready, run):
        dns = "1.1.1.1"
        values = {"dns": dns, "domain": "~.", "default-route": "yes"}
        run.side_effect = lambda cmd, opt, dev: Mock(stdout="Link 5 (dmzvpn0): " + values[opt])
        with patch.object(network, "route_device", side_effect=[network.IFACE, network.IFACE, "eth0"]):
            network.verify_route("9.9.9.9", dns)
        with patch.object(network, "route_device", return_value=network.IFACE):
            with self.assertRaises(RuntimeError):
                network.verify_route("9.9.9.9", dns)
        values["dns"] += " 9.9.9.9"
        with self.assertRaises(RuntimeError):
            network.verify_route("9.9.9.9", dns)


class SplitTunnel(unittest.TestCase):
    @patch("network.run")
    def test_direct_lan_only(self, run):
        run.return_value.stdout = '[{"dev":"lan0","scope":"link"}]'
        lan = network.direct_lan("192.168.2.0/24")
        rules = network.guard_rules("9.9.9.9", 46404, "1.1.1.1", lan)
        allow = 'oifname "lan0" ip daddr 192.168.2.0/24 accept'
        self.assertGreater(rules.index(allow), rules.index("53, 853"))
        self.assertNotIn(allow, network.guard_rules("9.9.9.9", 46404, "1.1.1.1"))
        network.route("1.1.1.1", lan)
        self.assertIn("throw", run.call_args_list[1].args)
        self.assertIn("rule", run.call_args_list[3].args)
        for bad in ("0.0.0.0/0", "9.9.9.0/24", "192.168.2.1/24"):
            with self.assertRaises(ValueError):
                network.direct_lan(bad)
        for raw in ("[]", '[{"dev":"eth0","gateway":"10.0.0.1"}]', '[{"dev":"dmzvpn0","scope":"link"}]'):
            run.return_value.stdout = raw
            with self.assertRaises(ValueError):
                network.direct_lan("192.168.2.0/24")


class Gateway(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, value in (("FORWARD_DIR", Path(tmp.name)), ("FORWARD_FLAG", Path(tmp.name) / "flag")):
            change = patch.object(network, name, value)
            change.start()
            self.addCleanup(change.stop)
        network.FORWARD_FLAG.write_text("0")

    @patch("network.Firewall")
    def test_forwarding_ownership(self, fw):
        fw.return_value.marker = network.FORWARD_DIR / "marker"
        fw.return_value.snapshot = [{"rule": {}}]
        network.FORWARD_FLAG.write_text("1")
        network.forwarding("start")
        network.forwarding("stop")
        fw.return_value.install.assert_not_called()
        self.assertEqual(network.FORWARD_FLAG.read_text(), "1")
        network.FORWARD_FLAG.write_text("0")
        network.forwarding("start")
        fw.return_value.install.assert_called_once()
        self.assertEqual(network.FORWARD_FLAG.read_text().strip(), "1")
        network.forwarding("stop")
        self.assertEqual(network.FORWARD_FLAG.read_text().strip(), "0")

    @patch("network.Firewall")
    def test_no_forwarding_without_guard(self, fw):
        fw.return_value.install.side_effect = RuntimeError()
        with self.assertRaises(RuntimeError):
            network.forwarding("start")
        self.assertEqual(network.FORWARD_FLAG.read_text(), "0")

    @patch("network.Firewall")
    def test_shared_policy_drift(self, fw):
        guard = fw.return_value
        guard.snapshot = [{"chain": {"name": "guard"}}]
        guard.read.return_value = guard.snapshot
        guard.owned.return_value = True
        network.forwarding("start")
        profile = Mock()
        network.verify_gateway(profile)
        profile.verify.assert_called_once()
        for rows in (None, guard.snapshot + [{"rule": {}}]):
            guard.read.return_value = rows
            with self.assertRaises(RuntimeError):
                network.verify_gateway(profile)
        guard.remove.assert_not_called()
        network.FORWARD_FLAG.write_text("0")
        with self.assertRaises(RuntimeError):
            network.verify_gateway(profile)

    @patch("network.run")
    def test_explicit_uplink(self, run):
        run.return_value.stdout = '[{"dev":"eth0"},{"dev":"eth1","metric":10}]'
        self.assertEqual(network.uplink(), "eth0")
        run.return_value.stdout = '[{"dev":"eth0"},{"dev":"eth1"}]'
        with self.assertRaises(RuntimeError):
            network.uplink()
        self.assertNotIn("*", network.gateway_rules())
        for dev in ("", "lo", "dmzs1", "bad name"):
            with self.assertRaises(ValueError):
                network.server_rules(profiles.PROFILES["kuz"], dev)


class Status(unittest.TestCase):
    @patch("network.run")
    def test_manual_egress_probe_is_fixed_bounded_and_strict(self, run):
        run.return_value.stdout = "8.8.8.8\n200"
        self.assertEqual(client.check_egress(), "8.8.8.8")
        cmd = run.call_args.args
        self.assertEqual(cmd[:2], ("/usr/bin/curl", "--disable"))
        self.assertEqual(cmd[-1], "https://api.ipify.org")
        for flag in ("--noproxy", "--ipv4", "--max-filesize", "--max-time"):
            self.assertIn(flag, cmd)
        self.assertNotIn("--location", cmd)
        self.assertNotIn("--insecure", cmd)
        for value in (
            "8.8.8.8\n302",
            "localhost\n200",
            "127.0.0.1\n200",
            "1.1.1.1\n8.8.8.8\n200",
            "::1\n200",
            "<html>\n200",
            (" " * 70) + "8.8.8.8\n200",
        ):
            run.return_value.stdout = value
            with self.assertRaises(ValueError):
                client.check_egress()

    def test_guard_can_outlive_service(self):
        states = ["inactive"] * len(profiles.PROFILES)
        self.assertIn("Отключить", client.session_status(states, True))
        states[0] = "active"
        self.assertNotIn("Подключено", client.session_status(states, False))
        self.assertIn("Подключено", client.session_status(states, True))
        states[1] = "active"
        self.assertNotIn("Подключено", client.session_status(states, True))

    def test_worker_uses_private_descriptor_only_after_admission(self):
        with patch.object(profiles.socket, "send_fds", return_value=1) as grant:
            worker = profiles.Worker(Mock(), Mock(), MagicMock())
            worker.channel.recv.return_value = b"R"
            self.assertTrue(worker.authenticated())
            grant.assert_not_called()
            worker.grant(11)
            grant.assert_called_once_with(worker.channel, [b"G"], [11])

    def test_worker_close_uses_control_channel(self):
        worker = profiles.Worker(Mock(), Mock(), MagicMock())
        worker.close()
        worker.channel.close.assert_called_once()
        worker.process.wait.assert_called_once_with(timeout=0.25)
        worker.transport.shutdown.assert_not_called()
        worker.process.kill.assert_not_called()

    def test_close_pending_handshake(self):
        worker = profiles.Worker(Mock(), Mock(), MagicMock())
        worker.process.wait.side_effect = [profiles.subprocess.TimeoutExpired("tls", 0.25), 1]
        worker.close()
        worker.transport.shutdown.assert_called_once_with(profiles.socket.SHUT_RDWR)
        worker.process.wait.assert_called_with(timeout=2)
        worker.process.kill.assert_not_called()
