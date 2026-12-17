#!/bin/bash
# No network, credentials, root privileges, sockets, device or service actions.
set -euo pipefail
cd "$(dirname "$0")/.."
for f in scripts/*.sh server/ubuntu/*.sh; do bash -n "$f"; done
sh -n clients/ubuntu/demenzia
sh -n clients/ubuntu/demenzia-session
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
install -m644 clients/ubuntu/*.service server/ubuntu/*.service "$tmp/"
systemd-analyze verify "$tmp"/*.service
python3 -I -B checks/static.py
python3 -IB checks/offline.py
python3 -IB checks/gateway_upgrade.py
python3 -IB checks/routing.py
