#!/bin/bash
# Build unprivileged on the target CPU. No TUN, DNS or service actions.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
jobs=${JOBS:-2}
work=${BUILD_DIR:-$root/build}
mkdir -p "$work/cache"
cd "$work"
work=$PWD
prefix=$work/runtime
fetch() {
    local out=cache/$1
    if [[ ! -f $out ]]; then
        curl --proto '=https' -fLsS --retry 3 "$2" -o "$out.part"
        mv "$out.part" "$out"
    fi
    echo "$3  $out" | sha256sum -c -
}
fetch ssl.tar.gz https://github.com/openssl/openssl/releases/download/openssl-3.5.10/openssl-3.5.10.tar.gz \
    809c73022dfbda5dc7c6c6908cb838d59cbbace61c02f4e6b5cbf0b3c456ca03
fetch engine.tar.gz https://codeload.github.com/gost-engine/engine/tar.gz/refs/tags/v3.0.5 \
    840e0dd419885fb59661bf8c306981113a8d0109e196e71995178754abb150b9

if [[ ! -f $prefix/.ssl-3.5.10 ]]; then
    tar -xzf cache/ssl.tar.gz
    (
        cd openssl-3.5.10
        ./Configure --prefix="$prefix" --openssldir=/opt/demenzia/ssl --libdir=lib no-tests no-docs
        make -j"$jobs"
        make install_sw
    ) >ssl.log
    touch "$prefix/.ssl-3.5.10"
fi
tar -xzf cache/engine.tar.gz
export LD_LIBRARY_PATH="$prefix/lib"
cmake -S engine-3.0.5 -B gost -DGOST_BUILD_PROVIDER=OFF -DGOST_BUILD_ENGINE=ON \
    -DOPENSSL_ROOT_DIR="$prefix" -DOPENSSL_ENGINES_DIR="$prefix/lib/engines-3" -DCMAKE_BUILD_TYPE=Release
cmake --build gost --target gost_engine -j"$jobs"
install -m755 "$(find gost engine-3.0.5 -type f -name gost.so -print -quit)" "$prefix/lib/engines-3/gost.so"
