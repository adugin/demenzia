"""Offscreen interaction tests using the built Qt bundle and isolated fixture data."""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", QML_DISABLE_DISK_CACHE="1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import gui
import desktop
import manage
import preferences
import share
from PySide6.QtCore import Qt, QPointF, QObject, QUrl, qInstallMessageHandler
from PySide6.QtTest import QTest

node = dict(name="Домашний сервер", host="8.8.8.8", dns="1.1.1.1", user="root", port=22,
            protocol="kuz", profiles=["kuz", "magma", "p1024", "x768"])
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
        pos = control.mapToScene(QPointF(control.width()/2, control.height()/2)).toPoint()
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
            for page in ["Setup", "Server", "Share", "Backup", "Diagnostics", "Connection", "About"]:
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
            admin.assert_called_once_with("connect", "magma", "--options",
                data={"host": "8.8.8.8", "dns": "1.1.1.1", "policy": {"mode": "exclude", "rules": ["*.ipify.org"]}})
            data = admin.call_args.kwargs["data"]
            self.assertEqual(manage.connect_options(data), data)
            self.assertTrue(self.api.live["connected"])
            self.api.run("protocol", {"id": "kuz"})
            self.assertEqual(self.api.info["protocol"]["id"], "magma")
            status.return_value = offline
            self.click("powerDial")
            admin.assert_called_with("disconnect", data=None)
            self.assertFalse(self.api.live["locked"])

    def test_filter_editor_uses_server_data(self):
        self.click("tab2")
        self.api._shield = dict(enabled=True, allow=["safe.example"], block=["ad.example"],
                                sources=[dict(id=34, name="HaGeZi Normal", enabled=True, count=12, updated="")])
        self.api.changed.emit()
        self.api.filterUpdated.emit()
        QTest.qWait(100)
        self.assertTrue(self.item("shieldPage").property("filtering"))
        self.api._shield = {}
        self.api.changed.emit()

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

    def test_routes_are_editable_without_tunnel(self):
        self.click("tab1")
        self.item("routeEntry").setProperty("text", "*.example.org")
        self.click("addRoute")
        self.assertTrue(self.item("routesPage").property("dirty"))
        self.api.run("routing", {"mode": "exclude", "rules": ["*.example.org"]})
        self.assertFalse(self.item("routesPage").property("dirty"))


if __name__ == "__main__":
    unittest.main()
