#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
prefix=${BUILD_DIR:-$PWD/build}/runtime
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
cc -std=c11 -Wall -Wextra -Werror -O2 -ffunction-sections -Wl,--gc-sections \
    -I"$prefix/include" tests/native/relay.c -L"$prefix/lib" -lcrypto -o "$tmp/check"
LD_LIBRARY_PATH="$prefix/lib" "$tmp/check"
