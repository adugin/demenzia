"""Exercise the real entry point, not just QQmlApplicationEngine.create()."""

import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

with tempfile.TemporaryDirectory() as folder:
    os.environ.update(
        QT_QPA_PLATFORM="offscreen",
        QT_QUICK_BACKEND="software",
        XDG_RUNTIME_DIR=folder,
        HOME=folder,
        XDG_CONFIG_HOME=folder,
    )
    ROOT = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(ROOT / path) for path in ("shared/linux", "clients/ubuntu")]
    import gui

    original = gui.create
    visible = []

    def checked(app, **opts):
        engine, api, window = original(app, **opts)

        def finish():
            visible.append(window.isVisible() and not window.grabWindow().isNull())
            app.quit()

        gui.QTimer.singleShot(300, finish)
        return engine, api, window

    with (
        patch.object(gui, "create", checked),
        patch(
            "desktop.read_status",
            return_value={"state": "off", "locked": False, "protocol": "", "time": "", "rx": "", "tx": ""},
        ),
    ):
        gui.show()
    assert visible == [True]
    print("Qt lock, local socket, QML, empty config and application shutdown OK")
