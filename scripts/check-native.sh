#!/bin/bash
# After build.sh and compile.sh. Ephemeral identities and loopback only.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $EUID == 0 || $# != 0 ]]; then
    echo 'Run bash scripts/check-native.sh as a normal user' >&2
    exit 2
fi
prefix=${BUILD_DIR:-$PWD/build}/runtime
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
# Keep instrumentation out of release binaries and the gateway build.
cc -std=c11 -Wall -Wextra -Werror -O1 -g -ffunction-sections -Wl,--gc-sections \
    -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer \
    -I"$prefix/include" tests/native/relay.c -L"$prefix/lib" -lcrypto -o "$tmp/relay"
LD_LIBRARY_PATH="$prefix/lib" "$tmp/relay"
python3 -IB tests/native/certificates.py
python3 -IB tests/native/paired_transport.py
