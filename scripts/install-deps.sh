#!/usr/bin/env bash
# Install the system packages needed to build AmneziaVPN on Ubuntu 24.04 arm64.
# Run with sudo. Everything else the build needs (Qt, Conan, Go, OpenSSL, libssh,
# amneziawg-go, ...) is fetched and built by the other scripts.

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

[ "$(id -u)" -eq 0 ] || die "run this with sudo"

PACKAGES=(
    build-essential          # gcc/g++ 13, make
    cmake                    # >= 3.25 required by the project
    ninja-build
    git
    python3 python3-venv     # Conan runs from a virtualenv
    pkg-config
    perl autoconf automake libtool   # needed by OpenSSL and libssh recipes
    patchelf file
    libgl1-mesa-dev          # Qt Gui
    libxkbcommon-dev libxcb-cursor0
    libsecret-1-dev          # qtkeychain
    libdbus-1-dev            # the service talks to systemd-resolved over D-Bus
    libvulkan-dev            # optional for Qt Quick, silences a configure warning
    p7zip-full               # unpacking the Qt archives
    curl ca-certificates
)

info "installing build dependencies"
apt-get update
apt-get install -y "${PACKAGES[@]}"

step "done"
cmake --version | head -1
gcc --version | head -1
