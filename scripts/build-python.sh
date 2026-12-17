#!/bin/bash
# Hash-pinned ARM64 wheels, unpacked without root or a running VPN.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID != 0 && $(uname -m) == aarch64 ]]
case "$1" in router|qtlib) ;; *) exit 2 ;; esac
target=build/desktop/$1
cache=build/qt-wheels
mkdir -p build/desktop "$cache"
stage=$(mktemp -d build/desktop/stage.XXXXXXXX)
trap 'rm -rf -- "$stage"' EXIT
args=(--require-hashes --only-binary=:all: --no-deps -r "scripts/$1.lock")
if ! python3 -Im pip --disable-pip-version-check install --no-compile --no-index \
    --find-links "$cache" --target "$stage" "${args[@]}"; then
    python3 -Im pip --disable-pip-version-check download -d "$cache" "${args[@]}"
    python3 -Im pip --disable-pip-version-check install --no-compile --no-index \
        --find-links "$cache" --target "$stage" "${args[@]}"
fi
if [[ -e $target ]]; then
    old=$(mktemp -d build/desktop/old.XXXXXXXX)
    mv -- "$target" "$old/"
    if ! mv -- "$stage" "$target"; then
        mv -- "$old/$1" "$target"
        exit 1
    fi
    rm -rf -- "$old"
else
    mv -- "$stage" "$target"
fi
if [[ $1 == router ]]; then
    python3 -IB -c 'import sys,runpy; sys.path.insert(0,"build/desktop/router"); runpy.run_path("scripts/build-geosite.py", run_name="__main__")'
    python3 -IB -c 'import sys,runpy; sys.path.insert(0,"build/desktop/router"); runpy.run_path("checks/dns_split.py", run_name="__main__")'
fi
