"""Offscreen interaction tests using the built Qt bundle and isolated fixture data."""

import os
from pathlib import Path
import ssl
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", QML_DISABLE_DISK_CACHE="1")
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / path) for path in ("shared/linux", "clients/ubuntu")]
import gui
import manage
import pairing
import preferences
import share
from PySide6.QtCore import QMetaObject, Qt, QPointF, QUrl, qInstallMessageHandler
from PySide6.QtTest import QTest

node = dict(
    name="Домашний сервер",
    host="8.8.8.8",
    dns="1.1.1.1",
    user="root",
    port=22,
    protocol="kuz",
    profiles=["kuz", "magma", "p1024", "x768"],
)
sample = dict(version=1, servers=[node], current=node["host"], routing={"mode": "all", "rules": []})
offline = dict(state="off", locked=False, protocol="", time="00:00", rx="0 Б", tx="0 Б")
errors = []


def find(item, name):
    if item.objectName() == name:
        return item
    for child in item.childItems():
        found = find(child, name)
        if found is not None:
            return found
    return None


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = gui.QApplication([])
        cls.app.setOrganizationName("DemenziaTests")
        cls.app.setApplicationName("DemenziaTests")
        cls.prev = qInstallMessageHandler(lambda level, context, text: errors.append(text))
        cls.mock = patch("desktop.read_status", return_value=offline)
        cls.mock.start()
        cls.engine, cls.api, cls.window = gui.create(cls.app, preview=True, settings=sample)
        cls.window.show()
        QTest.qWait(300)
        cls.api._timer.stop()

    @classmethod
    def tearDownClass(cls):
        cls.api.stop()
        cls.window.deleteLater()
        QTest.qWait(50)
        cls.mock.stop()
        qInstallMessageHandler(cls.prev)
        if errors:
            raise AssertionError(errors[:10])

    def setUp(self):
        self.api.preview = True
        self.api.data = preferences.validate(sample)
        self.api._update(offline)
        self.api.changed.emit()
        self.window.resize(448, 796)
        self.window.switchTab(0)
        QTest.qWait(80)

    def item(self, name):
        item = find(self.window.contentItem(), name)
        self.assertIsNotNone(item, name)
        return item

    def click(self, name):
        control = self.item(name)
        self.assertTrue(control.isVisible() and control.isEnabled(), name)
        pos = control.mapToScene(QPointF(control.width() / 2, control.height() / 2)).toPoint()
        self.assertTrue(self.window.contentItem().contains(QPointF(pos)), (name, pos))
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, pos)
        QTest.qWait(230)
        deadline = time.monotonic() + 3
        while (self.api.busy or self.api._reading) and time.monotonic() < deadline:
            time.sleep(0.01)
            self.app.processEvents()
        self.assertFalse(self.api.busy, self.api.live["job"])

    def test_navigate_small_light_and_dark(self):
        for size, light in [((372, 628), True), ((448, 796), False)]:
            self.window.resize(*size)
            self.api.run("setting", {"name": "light", "value": light})
            QTest.qWait(120)
            for i, title in enumerate(["powerDial", "routesPage", "shieldPage", "settingsPage"]):
                self.click("tab" + str(i))
                self.assertTrue(self.item(title).isVisible())
                self.assertFalse(self.window.grabWindow().isNull())
            for page in [
                "Setup",
                "Server",
                "Share",
                "Backup",
                "Diagnostics",
                "Connection",
                "About",
                "Pair",
                "Devices",
                "Applications",
            ]:
                self.api.navigate.emit(page)
                QTest.qWait(200)
                self.assertEqual(self.item("stack").property("depth"), 2, page)
                self.window.back()
                QTest.qWait(200)
                self.assertEqual(self.item("stack").property("depth"), 1)

    def test_qr_roundtrip_does_not_contain_credentials(self):
        rules = ["*.example.org", "geosite:youtube", "1.1.1.1"]
        self.api.run("routing", dict(mode="exclude", rules=rules))
        self.assertTrue(self.api.routeCode().startswith("data:image/png;base64,"))
        raw = share.encode_routes(rules)
        self.assertNotIn(b"8.8.8.8", raw)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rules.png"
            path.write_bytes(share.as_png(raw))
            self.assertEqual(self.api.importRules(QUrl.fromLocalFile(str(path)).toString()), rules)
            path.write_bytes(share.as_png(b"https://example.org/"))
            with self.assertRaises(ValueError):
                share.read_routes(path)
        self.assertTrue(self.api.routeFor("www.youtube.com", self.api.data["routing"]).startswith("Напрямую"))
        self.assertTrue(self.api.routeFor("example.com", self.api.data["routing"]).startswith("Через VPN"))

    def test_connect_click_matches_selected_host_protocol_and_policy(self):
        self.api.run("protocol", {"id": "magma"})
        self.api.run("routing", {"mode": "exclude", "rules": ["*.ipify.org"]})
        with patch("desktop.client.admin") as admin, patch("desktop.read_status") as status:
            status.return_value = {**offline, "state": "on", "locked": True, "protocol": "magma"}
            self.api.preview = False
            self.click("powerDial")
            admin.assert_called_once_with(
                "connect",
                "magma",
                "--options",
                data={
                    "host": "8.8.8.8",
                    "dns": "1.1.1.1",
                    "policy": {"mode": "exclude", "rules": ["*.ipify.org"]},
                },
            )
            data = admin.call_args.kwargs["data"]
            self.assertEqual(manage.connect_options(data), data)
            self.assertTrue(self.api.live["connected"])
            self.api.run("protocol", {"id": "kuz"})
            self.assertEqual(self.api.info["protocol"]["id"], "magma")
            status.return_value = offline
            self.click("powerDial")
            admin.assert_called_with("disconnect", data=None)
            self.assertFalse(self.api.live["locked"])

    def test_pairing_uses_public_data_and_requires_confirmation(self):
        # Exercise the GUI boundary with opaque DER. Native X.509 checks use real
        # disposable certificates in certificates.py and paired_transport.py.
        cert = ssl.DER_cert_to_PEM_cert(os.urandom(780))
        request = dict(kind="request", profile="kuz", cert=cert)
        grant = dict(
            kind="grant",
            profile="kuz",
            cert=ssl.DER_cert_to_PEM_cert(os.urandom(810)),
            id=pairing.certificate_id(cert),
            channel=20,
            host="9.9.9.9",
            dns="1.1.1.1",
        )
        self.api.navigate.emit("Share")
        QTest.qWait(250)
        self.click("pairDevice")
        self.api.preview = False
        with (
            patch("desktop.client.admin", return_value=request) as admin,
            patch("desktop.prefs.save") as save,
            tempfile.TemporaryDirectory() as tmp,
        ):
            self.click("pairRequest")
            admin.assert_called_once_with("pair", data={"profile": "kuz"})
            self.assertEqual(self.api.info["transfer"]["fingerprint"], pairing.fingerprint(request))
            path = Path(tmp) / "request.png"
            url = QUrl.fromLocalFile(str(path)).toString()
            self.api.run("exportAccess", {"url": url})
            self.assertEqual(
                share.read_png(path, pairing.PREFIX), pairing.encode(request)[len(pairing.PREFIX) :]
            )
            self.click("clearTransfer")
            self.api.run("importAccess", dict(url=url, kind="grant"))
            self.assertFalse(self.api.info["transfer"])
            self.app.clipboard().setText(pairing.encode(grant).decode())
            self.click("pasteAccess")
            self.assertEqual(self.api.info["transfer"]["fingerprint"], pairing.fingerprint(grant))
            self.assertFalse(self.item("acceptAccess").isEnabled())
            self.api.run("accept", dict(name="Guest", verified=False))
            self.assertEqual(admin.call_count, 1)
            self.click("verifyAccess")
            self.click("acceptAccess")
            admin.assert_called_with("accept", data=grant)
            save.assert_called_once()
            self.assertFalse(self.api.info["capabilities"]["manage"])
            self.assertEqual(self.api.info["protocol"]["port"], 46420)
            self.assertNotIn("user", self.api.info["node"])
            with patch("desktop.client.device_request") as ssh:
                self.api.run("devices", dict(request={"action": "list"}))
                ssh.assert_not_called()
            self.click("tab2")
            self.assertFalse(self.item("getShield").isVisible())
            self.app.clipboard().clear()

    def test_guest_list_and_request(self):
        self.api.navigate.emit("Devices")
        QTest.qWait(250)
        self.api.preview = False
        cert = ssl.DER_cert_to_PEM_cert(os.urandom(820))
        request = dict(kind="request", profile="kuz", cert=cert)
        row = dict(id=pairing.certificate_id(cert), profile="kuz", name="Laptop", channel=21, active=True)
        with patch("desktop.client.device_request", return_value=dict(devices=[row])) as api:
            self.click("listDevices")
            self.assertEqual(self.api.info["access"]["devices"][0]["title"], "Кузнечик")
            self.app.clipboard().setText(pairing.encode(request).decode())
            self.click("pasteAccess")
            self.item("guestName").setProperty("text", "Laptop")
            self.assertFalse(self.item("issueAccess").isEnabled())
            self.click("verifyAccess")
            self.assertTrue(self.item("issueAccess").isEnabled())
            self.assertEqual(api.call_count, 1)
            self.app.clipboard().clear()
        self.window.back()
        QTest.qWait(260)
        self.assertFalse(self.api.info["transfer"])
        self.api._access = {}

    def test_application_shortcut_and_guard(self):
        self.api._programs = [
            dict(id="fixture.desktop", name="Fixture", reason=""),
            dict(id="deny.desktop", name="D-Bus", reason="D-Bus"),
        ]
        self.click("tab3")
        self.click("appLauncher")
        self.click("toggleAppRoutes")
        self.assertTrue(self.api.opts["apps"])
        self.assertFalse(self.item("launch-fixture.desktop").isEnabled())
        self.click("pin-fixture.desktop")
        self.assertEqual(self.api.info["favorites"], ["fixture.desktop"])
        self.assertFalse(self.item("pin-deny.desktop").isEnabled())
        self.api.preview = False
        connected = {**offline, "state": "on", "protocol": "kuz", "locked": True, "appRouting": True}
        with (
            patch("desktop.client.admin") as admin,
            patch("desktop.read_status", return_value=connected),
            patch("desktop.applications.prepare") as prepare,
            patch("desktop.applications.launch") as launch,
            patch("desktop.applications.count_sockets", return_value=3),
        ):
            self.api.run("toggle", {})
            for _ in range(40):
                QTest.qWait(25)
                if not self.api.busy:
                    break
            prepare.assert_called_once()
            self.assertIs(admin.call_args.kwargs["data"]["apps"], True)
            self.assertFalse(self.item("toggleAppRoutes").isEnabled())
            self.click("launch-fixture.desktop")
            launch.assert_called_once_with("fixture.desktop", "kuz")
            self.click("checkSockets")
            self.assertEqual(self.api.info["sockets"], 3)
        self.api._update(offline)
        self.api.opts["apps"] = False
        self.api._favorites.clear()
        self.api._programs = []

    def test_diagnostics_is_opt_in_and_discards_result(self):
        with patch("desktop.client.check_egress", return_value=node["host"]) as check:
            self.api.preview = False
            self.api.navigate.emit("Diagnostics")
            QTest.qWait(220)
            check.assert_not_called()
            self.click("checkEgress")
            self.assertEqual(self.item("ipResult").property("text"), "Адрес скрыт")
            self.click("ipResult")
            self.assertEqual(self.item("ipResult").property("text"), node["host"])
            self.click("ipResult")
            self.assertEqual(self.item("ipResult").property("text"), "Адрес скрыт")
            self.assertTrue(self.api.info["egress"]["matches"])
            self.assertNotIn(node["host"], self.api.info["diagnostic"])
            self.window.back()
            QTest.qWait(220)
            self.assertFalse(self.api.info["egress"])
            check.assert_called_once()

    def test_filter_editor_uses_server_data(self):
        self.click("tab2")
        self.api._shield = dict(
            enabled=True,
            allow=["safe.example"],
            block=["ad.example"],
            sources=[dict(id=34, name="HaGeZi Normal", enabled=True, count=12, updated="")],
        )
        self.api.changed.emit()
        self.api.filterUpdated.emit()
        QTest.qWait(100)
        self.assertTrue(self.item("shieldPage").property("filtering"))
        self.api._shield = {}
        self.api.changed.emit()

    def test_extend_preserves_custom_ssh_dns_and_installed_profiles(self):
        current = dict(node, profiles=["kuz"], user="alice", port=2222, dns="9.9.9.9")
        self.api.save(preferences.upsert(sample, current))
        self.api.navigate.emit("Extend")
        QTest.qWait(220)
        for key, value in (("Host", node["host"]), ("Port", "2222"), ("User", "alice"), ("Dns", "9.9.9.9")):
            self.assertEqual(self.item("setup" + key).property("text"), value)
        self.assertTrue(self.item("setupHost").property("readOnly"))
        self.assertFalse(self.item("setup-kuz").isEnabled())
        self.assertFalse(self.item("installButton").isEnabled())
        self.click("setup-magma")
        self.assertTrue(self.item("installButton").isEnabled())
        self.assertFalse(self.item("setupPage").property("filter"))
        self.window.back()
        QTest.qWait(250)

    def test_form_is_read_only_in_preview(self):
        with patch("desktop.client.provision") as provision, patch("desktop.client.admin") as admin:
            self.click("addServer")
            self.assertEqual(self.item("setupHost").property("text"), "")
            self.assertFalse(self.item("installButton").isEnabled())
            self.window.back()
            QTest.qWait(250)
            self.click("powerDial")
            provision.assert_not_called()
            admin.assert_not_called()

    def test_pending_route_edits_are_protected(self):
        self.click("tab1")
        self.item("routeEntry").setProperty("text", "*.Example.ORG")
        self.click("tab2")
        self.click("stayDraft")
        self.assertTrue(self.item("routesPage").property("dirty"))
        self.click("tab3")
        self.click("saveDraft")
        self.assertEqual(self.api.data["routing"], dict(mode="exclude", rules=["*.example.org"]))
        self.assertTrue(self.item("settingsPage").isVisible())
        self.click("tab1")
        self.item("routeEntry").setProperty("text", "bad")
        self.window.back()
        QTest.qWait(250)
        self.click("saveDraft")
        self.assertTrue(self.item("routesPage").isVisible())
        self.assertTrue(QMetaObject.invokeMethod(self.window, "requestExit"))
        QTest.qWait(250)
        self.click("stayDraft")
        self.click("tab0")
        self.click("dropDraft")
        self.assertTrue(self.item("powerDial").isVisible())
        self.assertEqual(self.api.data["routing"]["rules"], ["*.example.org"])

    def test_exit_prompt_preserves_an_active_session_on_cancel(self):
        self.api._update({**offline, "state": "on", "locked": True, "protocol": "kuz"})
        with patch("desktop.client.admin") as admin:
            self.window.requestExit()
            QTest.qWait(250)
            self.click("cancelExit")
            self.assertTrue(self.window.isVisible())
            admin.assert_not_called()

    def test_routes_are_editable_without_tunnel(self):
        self.click("tab1")
        self.item("routeEntry").setProperty("text", "*.example.org")
        self.click("addRoute")
        self.assertTrue(self.item("routesPage").property("dirty"))
        self.api.run("routing", {"mode": "exclude", "rules": ["*.example.org"]})
        self.assertFalse(self.item("routesPage").property("dirty"))


if __name__ == "__main__":
    unittest.main()
