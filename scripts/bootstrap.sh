#!/bin/bash
# Input source tree comes over a host-key-verified SSH session.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID == 0 && $(uname -m) == x86_64 ]]
grep -qx 'ID=ubuntu' /etc/os-release
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends build-essential cmake perl curl ca-certificates python3 iproute2 nftables
bash scripts/build.sh
bash scripts/compile.sh
bash scripts/install.sh server
