"""Qt Quick application entry. Never started as root."""

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BUNDLE = HERE if (HERE / "ui.rcc").is_file() else HERE.parents[1] / "build/desktop"
sys.path[:0] = [str(HERE), str(BUNDLE / "qtlib"), str(BUNDLE / "router")]

from PySide6.QtCore import QCoreApplication, QMetaObject, QResource, QStandardPaths, QUrl, QLockFile, QTimer
from PySide6.QtGui import QFontDatabase, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from desktop import Desktop


def create(app, *, preview=False, settings=None):
    QQuickStyle.setStyle("Basic")
    if not QResource.registerResource(str(BUNDLE / "ui.rcc")):
        raise RuntimeError("Не удалось загрузить интерфейс DemenziaVPN")
    if QFontDatabase.addApplicationFont(":/Onest.ttf") < 0:
        raise RuntimeError("Не удалось загрузить шрифт")
    app.setWindowIcon(QIcon(":/ui/mark.svg"))
    engine = QQmlApplicationEngine()
    api = Desktop(BUNDLE, preview=preview, settings=settings)
    engine.rootContext().setContextProperty("vpn", api)
    engine.load(QUrl("qrc:/ui/Main.qml"))
    roots = engine.rootObjects()
    if len(roots) != 1 or not isinstance(roots[0], QQuickWindow):
        raise RuntimeError("Ошибка загрузки QML")
    return engine, api, roots[0]


def show(preview=False, autostart=False):
    if os.geteuid() == 0:
        raise PermissionError("Откройте приложение от обычного пользователя")
    app = QApplication([sys.argv[0]])
    QCoreApplication.setOrganizationName("Demenzia")
    QCoreApplication.setApplicationName("DemenziaVPN")
    app.setDesktopFileName("DemenziaVPN")
    session = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.RuntimeLocation)
    endpoint = session + ("/demenzia-preview" if preview else "/demenzia-desktop")
    lock = QLockFile(endpoint + ".lock")
    if not lock.tryLock(0):
        another = QLocalSocket()
        another.connectToServer(endpoint)
        if another.waitForConnected(1500):
            another.disconnectFromServer()
        return
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    QLocalServer.removeServer(endpoint)
    if not server.listen(endpoint):
        raise RuntimeError("Не удалось открыть локальный канал управления окном")
    engine, api, window = create(app, preview=preview)

    def present():
        window.showNormal()
        window.raise_()
        window.requestActivate()

    def wake():
        while server.hasPendingConnections():
            server.nextPendingConnection().deleteLater()
        present()

    server.newConnection.connect(wake)
    if api.tray:
        tray = QSystemTrayIcon(app.windowIcon(), app)
        tray.setToolTip("DemenziaVPN")
        menu = QMenu()
        menu.addAction("Открыть DemenziaVPN", present)
        switch = menu.addAction("Подключить", lambda: api.run("toggle", {}))
        menu.addSeparator()
        menu.addAction(
            "Завершить приложение",
            lambda: QMetaObject.invokeMethod(window, "requestExit") if not api.busy else present(),
        )
        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda reason: (
                present()
                if reason
                in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick)
                else None
            )
        )
        notified = False

        def hidden(visible):
            nonlocal notified
            if not visible and not notified and api.info["prefs"]["tray"] and api.info["prefs"]["notify"]:
                notified = True
                tray.showMessage(
                    "DemenziaVPN работает в трее",
                    "Для выхода нажмите на значок и выберите «Завершить приложение».",
                )

        window.visibleChanged.connect(hidden)

        def change():
            switch.setEnabled(not api.live["busy"] and not api.live["pending"])
            switch.setText("Отключить" if api.live["locked"] else "Подключить")
            tray.setToolTip(f"DemenziaVPN · {api.live['text']}")

        api.liveChanged.connect(change)
        api.message.connect(
            lambda text, error: (
                tray.showMessage("DemenziaVPN", text)
                if not window.isVisible() and api.info["prefs"]["notify"]
                else None
            )
        )
        tray.show()
    if not autostart or not api.tray or not api.info["prefs"]["tray"]:
        present()
    if autostart and not preview and api.info["prefs"]["autoConnect"]:
        QTimer.singleShot(2000, api.autostart)
    app.aboutToQuit.connect(api.stop)
    app.exec()
    window.deleteLater()
    server.close()
