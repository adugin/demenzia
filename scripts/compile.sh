#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
prefix=${BUILD_DIR:-$PWD/build}/runtime
for target in transport certcheck; do
    cc -std=c11 -Wall -Wextra -Werror -O2 -fstack-protector-strong -D_FORTIFY_SOURCE=2 \
       -fPIE -pie -Wl,-z,relro,-z,now -I"$prefix/include" "shared/native/$target.c" \
       -L"$prefix/lib" -lssl -lcrypto -o "$prefix/bin/demenzia-$target"
done
