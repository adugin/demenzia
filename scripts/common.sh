#!/usr/bin/env bash
# Shared settings for the demenzia scripts. Source, do not execute.
#
# Override any of these in the environment, e.g.
#   DEMENZIA_WORK=/data/amnezia AMNEZIA_TAG=5.0.2.0 ./scripts/build.sh

set -euo pipefail

# Upstream release to build. Patches in patches/ are written against this tag;
# building a different one may require rebasing them.
: "${AMNEZIA_TAG:=5.0.1.5}"
: "${AMNEZIA_REPO:=https://github.com/amnezia-vpn/amnezia-client.git}"

# Qt version used by upstream CI for this tag (.github/workflows/deploy.yml).
: "${QT_VERSION:=6.10.1}"
: "${QT_ARCH:=linux_gcc_arm64}"

# Conan version upstream pins in CI.
: "${CONAN_VERSION:=2.28.0}"

# install.sh runs under sudo, where $HOME is root's. Resolve the invoking user's
# home instead, so the build produced by build.sh is actually found.
if [ "$(id -u)" -eq 0 ] && [ -n "${SUDO_USER:-}" ]; then
    _INVOKER_HOME="$(getent passwd "$SUDO_USER" | cut -d: -f6)"
else
    _INVOKER_HOME="$HOME"
fi

# Where sources, Qt and build output live. Nothing is written inside the repo.
: "${DEMENZIA_WORK:=$_INVOKER_HOME/.cache/demenzia}"

# Group allowed to talk to the privileged service (see patches/0002).
: "${AMNEZIA_IPC_GROUP:=amnvpn}"

# Install prefix, matching upstream's own Linux layout.
: "${INSTALL_PREFIX:=/opt/AmneziaVPN}"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC_DIR="$DEMENZIA_WORK/amnezia-client"
QT_ROOT="$DEMENZIA_WORK/Qt/$QT_VERSION/gcc_arm64"
STAGE_DIR="$DEMENZIA_WORK/stage"

info()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
step()  { printf '\033[1;32m  ->\033[0m %s\n' "$*"; }
warn()  { printf '\033[1;33m  !\033[0m %s\n' "$*" >&2; }
die()   { printf '\033[1;31m  x\033[0m %s\n' "$*" >&2; exit 1; }

require_arm64() {
    local m
    m="$(uname -m)"
    [ "$m" = "aarch64" ] || [ "$m" = "arm64" ] \
        || die "this kit targets 64-bit ARM; this machine reports '$m'"
}
