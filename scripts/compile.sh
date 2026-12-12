#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
prefix=${BUILD_DIR:-$PWD/build}/runtime
cc -std=c11 -Wall -Wextra -Werror -O2 -fstack-protector-strong -D_FORTIFY_SOURCE=2 \
   -fPIE -pie -Wl,-z,relro,-z,now -I"$prefix/include" src/transport.c \
   -L"$prefix/lib" -lssl -lcrypto -o "$prefix/bin/demenzia-transport"
