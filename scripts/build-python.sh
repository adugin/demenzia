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
args=(--require-hashes --only-binary=:all: --no-deps -r "clients/ubuntu/$1.lock")
pip_cmd=(env -i PATH=/usr/bin:/bin HOME="$HOME" PIP_CONFIG_FILE=/dev/null
         /usr/bin/python3 -Im pip --isolated --disable-pip-version-check --no-cache-dir)
if ! "${pip_cmd[@]}" install --no-compile --no-index \
    --find-links "$cache" --target "$stage" "${args[@]}"; then
    "${pip_cmd[@]}" download --index-url https://pypi.org/simple -d "$cache" "${args[@]}"
    "${pip_cmd[@]}" install --no-compile --no-index \
        --find-links "$cache" --target "$stage" "${args[@]}"
fi
if find "$stage" \( -name '*.pth' -o -name 'sitecustomize.py' -o -name 'usercustomize.py' \) -print -quit | grep -q .; then
    echo 'Unexpected Python startup hook in package' >&2
    exit 1
fi
chmod -R go-w "$stage"
chmod 755 "$stage"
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
    python3 -IB -c 'import sys,runpy; sys.path.insert(0,"build/desktop/router"); runpy.run_path("tests/desktop/dns_split.py", run_name="__main__")'
fi
