#!/bin/bash
# Post-build checks under a regular desktop account. Never run a system VPN.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID != 0 && $(uname -m) == aarch64 ]]
if [[ $# -gt 1 || ( $# == 1 && $1 != --isolated-network ) ]]; then
    echo "usage: bash scripts/check-spark.sh [--isolated-network]" >&2
    exit 2
fi
test -r build/desktop/ui.rcc
bash scripts/check.sh
bash scripts/check-relay.sh
/usr/bin/python3 -IB tests/native/certificates.py
/usr/bin/python3 -IB tests/native/paired_transport.py
/usr/bin/python3 -IB tests/system/application_scope.py
/usr/bin/python3 -IB -c 'import sys,runpy; sys.path.insert(0,"build/desktop/router"); runpy.run_path("tests/desktop/dns_split.py", run_name="__main__")'
/usr/bin/python3 -IB tests/desktop/preferences.py
/usr/bin/python3 -IB tests/desktop/desktop_ui.py
/usr/bin/python3 -IB tests/desktop/qt_startup.py
if [[ $# == 1 ]]; then
    image=python@sha256:782412e85d0f0984994c290652577d4018aff08145c85b262bb63dc0c7522254
    docker run --rm --pull=never --network none --cgroupns=host --read-only \
      --tmpfs /run --tmpfs /tmp --cap-drop ALL --cap-add NET_ADMIN --cap-add NET_RAW \
      --security-opt no-new-privileges --mount type=bind,src=/usr,dst=/usr,readonly \
      --mount "type=bind,src=$PWD/shared/linux,dst=/app/shared/linux,readonly" \
      --mount "type=bind,src=$PWD/clients/ubuntu/policy.py,dst=/app/clients/ubuntu/policy.py,readonly" \
      --mount "type=bind,src=$PWD/tests/system,dst=/app/tests/system,readonly" \
      "$image" /usr/bin/python3 -IB /app/tests/system/kernel_split.py --apps
fi
