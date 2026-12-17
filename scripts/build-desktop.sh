#!/bin/bash
# Run unprivileged on the client. The CLI/C TLS runtime has its own build step.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID != 0 && $(uname -m) == aarch64 ]]
/usr/bin/python3 -IB -c 'import sys, yaml, paramiko, jsonschema, cryptography, PIL; assert sys.version_info[:2] == (3, 12)'
bash scripts/build-python.sh router
bash scripts/build-python.sh qtlib
/usr/bin/python3 -IB scripts/build-ui.py
/usr/bin/python3 -IB checks/preferences.py
/usr/bin/python3 -IB checks/desktop_ui.py
/usr/bin/python3 -IB checks/qt_startup.py
