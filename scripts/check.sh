#!/bin/bash
# No network, credentials, root privileges, sockets, device or service actions.
set -euo pipefail
cd "$(dirname "$0")/.."
for f in scripts/*.sh scripts/demenzia; do bash -n "$f"; done
sh -n scripts/demenzia-session
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
install -m644 units/*.service "$tmp/"
systemd-analyze verify "$tmp"/*.service
python3 -I -B checks/static.py
python3 -IB checks/offline.py
python3 -IB checks/gateway_upgrade.py
python3 -IB checks/routing.py
