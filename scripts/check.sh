#!/bin/bash
# Local checks. The full suite needs a prepared build, Git history and the developer tools.
set -euo pipefail
cd "$(dirname "$0")/.."
if (( $# > 1 )) || [[ $# == 1 && $1 != --full ]]; then
    echo 'usage: bash scripts/check.sh [--full]' >&2
    exit 2
fi
if [[ ${1:-} == --full ]]; then
    if [[ $EUID == 0 || ! -s build/desktop/geosite.json.gz || ! -s build/runtime/lib/libssl.so.3 ]]; then
        echo 'Prepare the native and desktop builds as a regular user. See docs/QUALITY.md.' >&2
        exit 2
    fi
    python3 -IB scripts/check-repository.py --history
elif [[ -e .git ]]; then
    python3 -IB scripts/check-repository.py
fi
for f in scripts/*.sh server/ubuntu/*.sh; do bash -n "$f"; done
portable=(clients/ubuntu/demenzia{,-session} .githooks/pre-commit .codex/review.sh)
for f in "${portable[@]}"; do sh -n "$f"; done
shellcheck scripts/*.sh server/ubuntu/*.sh "${portable[@]}"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
install -m644 clients/ubuntu/*.service server/ubuntu/*.service "$tmp/"
systemd-analyze verify "$tmp"/*.service
python3 -IB -m ruff check .
python3 -IB -m ruff format --check .
python3 -IB -m pytest
if [[ ${1:-} == --full ]]; then
    python3 -IB -m pytest tests/tools
    node tools/node_modules/pyright/index.js --pythonpath /usr/bin/python3
    bash scripts/compile.sh
    bash scripts/check-native.sh
    bash scripts/check-desktop.sh
fi
