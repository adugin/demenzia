#!/bin/bash
# Same QML files, wheel versions and offscreen checks for ARM64 and x86-64.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID != 0 ]]
qt=build/desktop/qtlib/PySide6
# The vpn context object and caller-owned ids are resolved by the runtime tests.
"$qt/qmllint" --ignore-settings --bare -I "$qt/Qt/qml" --unqualified disable \
    --unused-imports warning -W 0 clients/qt/qml/*.qml
/usr/bin/python3 -IB scripts/build-ui.py
/usr/bin/python3 -IB -c 'import sys,runpy; sys.path.insert(0,"build/desktop/router"); runpy.run_path("tests/desktop/dns_split.py", run_name="__main__")'
/usr/bin/python3 -IB tests/desktop/preferences.py
/usr/bin/python3 -IB tests/desktop/ssh.py
/usr/bin/python3 -IB tests/desktop/desktop_ui.py
/usr/bin/python3 -IB tests/desktop/qt_startup.py
