#!/bin/bash
# Input source tree comes over a host-key-verified SSH session.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $EUID == 0 && $(uname -m) == x86_64 ]]
grep -qx 'ID=ubuntu' /etc/os-release
/usr/sbin/sshd -t
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l LC_ALL=C
apt-get update
packages=(build-essential cmake perl curl ca-certificates python3 iproute2 nftables)
options=(--no-install-recommends --no-remove --no-upgrade)
plan=$(apt-get -s install "${options[@]}" "${packages[@]}")
if grep -Eq '^(Inst|Remv|Conf) (openssh[^ ]*|ssh|ufw|netplan[^ ]*|network-manager|systemd[^ ]*)(:.*)? ' <<< "$plan"; then
    echo "Refusing changes to SSH or network management packages" >&2
    exit 1
fi
apt-get install -y "${options[@]}" "${packages[@]}"
/usr/sbin/sshd -t
bash scripts/build.sh
bash scripts/compile.sh
bash scripts/install.sh server
