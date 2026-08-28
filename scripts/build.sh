#!/usr/bin/env bash
# Fetch upstream AmneziaVPN at the pinned tag, apply the patches in patches/,
# and compile for aarch64. Does not touch the system; see install.sh for that.
#
# Usage:  ./scripts/build.sh [tag]

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
require_arm64

[ $# -ge 1 ] && AMNEZIA_TAG="$1"

mkdir -p "$DEMENZIA_WORK"

# --------------------------------------------------------------------- source
info "[1/5] upstream source at tag $AMNEZIA_TAG"
if [ ! -d "$SRC_DIR/.git" ]; then
    git clone --branch "$AMNEZIA_TAG" --depth 1 "$AMNEZIA_REPO" "$SRC_DIR"
else
    step "reusing $SRC_DIR"
fi
cd "$SRC_DIR"
step "HEAD $(git rev-parse --short HEAD)"
git submodule update --init --recursive --depth 1
step "submodules checked out"

# -------------------------------------------------------------------- patches
info "[2/5] applying patches"
for p in "$REPO_ROOT"/patches/*.patch; do
    [ -e "$p" ] || continue
    name="$(basename "$p")"
    if git apply --check "$p" 2>/dev/null; then
        git apply "$p"
        step "applied  $name"
    elif git apply --reverse --check "$p" 2>/dev/null; then
        step "already  $name"
    else
        die "$name does not apply to tag $AMNEZIA_TAG.
    Patches are written against the tag in scripts/common.sh. Rebase them,
    or build the tag they were written for. Do NOT skip 0002: without it the
    privileged service accepts commands from any local user (see docs/SECURITY.md)."
    fi
done

# ------------------------------------------------------------------ toolchain
info "[3/5] Python toolchain"
[ -d .venv ] || python3 -m venv .venv
./.venv/bin/pip install -q "conan==$CONAN_VERSION"
./.venv/bin/conan profile detect --force >/dev/null
CONAN_ARCH="$(awk -F= '/^arch=/{print $2}' "$HOME/.conan2/profiles/default" 2>/dev/null || true)"
step "conan $(./.venv/bin/conan --version | awk '{print $3}'), detected arch ${CONAN_ARCH:-unknown}"
[ "${CONAN_ARCH:-}" = "armv8" ] || warn "Conan detected arch '${CONAN_ARCH:-unknown}', expected armv8"

# Patch 0001 removes the vendor's prebuilt-binary remote from the bootstrap, so
# only conancenter should be configured. Warn loudly if that is not the case.
if ./.venv/bin/conan remote list 2>/dev/null | grep -q amnezia; then
    warn "a remote named 'amnezia' is configured; prebuilt vendor binaries may be"
    warn "used instead of building from source. Remove it: conan remote remove amnezia"
fi

# ------------------------------------------------------------------ configure
info "[4/5] configure"
[ -x "$QT_ROOT/bin/qmake" ] || die "Qt not found at $QT_ROOT -- run ./scripts/fetch-qt.sh first"
export PATH="$SRC_DIR/.venv/bin:$PATH"
cmake -S . -B build -G Ninja \
      -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_PREFIX_PATH="$QT_ROOT"

# ---------------------------------------------------------------------- build
info "[5/5] build"
# Conan builds several dependencies from source on first run; expect this to
# take a while. Parallelism is capped by available memory, not cores.
cmake --build build --config Release --parallel "$(nproc)"

info "build complete"
for b in client/AmneziaVPN service/server/AmneziaVPN-service \
         service/server/amneziawg-go service/server/openvpn service/server/tun2socks; do
    [ -f "build/$b" ] && printf '  %-24s %s\n' "$(basename "$b")" \
        "$(file -b "build/$b" | cut -d, -f1-2)"
done
echo
echo "next: sudo ./scripts/install.sh"
