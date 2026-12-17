#!/bin/bash
# Local, offline checks. No desktop session, credentials or kernel changes.
set -euo pipefail
cd "$(dirname "$0")/.."
for f in scripts/*.sh server/ubuntu/*.sh; do bash -n "$f"; done
sh -n clients/ubuntu/demenzia
sh -n clients/ubuntu/demenzia-session
shellcheck scripts/*.sh server/ubuntu/*.sh clients/ubuntu/demenzia{,-session}
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
install -m644 clients/ubuntu/*.service server/ubuntu/*.service "$tmp/"
systemd-analyze verify "$tmp"/*.service
python3 -IB -m ruff check .
python3 -IB -m ruff format --check .
python3 -IB -m pytest
