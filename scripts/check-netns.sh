#!/bin/bash
# No sudo, existing interface, external network, host mount propagation or running daemon.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $EUID == 0 || $# != 0 ]]; then
    echo 'Run bash scripts/check-netns.sh as a normal user' >&2
    exit 2
fi
parent_net=$(readlink /proc/self/ns/net)
parent_mount=$(readlink /proc/self/ns/mnt)
# shellcheck disable=SC2016  # Expand only inside the new namespaces.
exec env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C HOME=/tmp \
    unshare --user --map-root-user --net --mount --propagation private --pid --fork --mount-proc \
    /bin/bash -euc '
        [[ $$ == 1 && $(readlink /proc/self/ns/net) != "$1" && $(readlink /proc/self/ns/mnt) != "$2" ]]
        mount -t tmpfs -o mode=0755,nosuid,nodev,noexec tmpfs /run
        mkdir /run/check
        cp --parents shared/linux/{network,profiles}.py clients/ubuntu/policy.py \
            tests/system/kernel_split.py /run/check/
        cd /run/check
        mount -t tmpfs -o mode=1777,nosuid,nodev,noexec tmpfs /tmp
        mount -t sysfs -o ro,nosuid,nodev,noexec sysfs /sys
        ip link set lo up
        exec setpriv --bounding-set=-all,+net_admin,+net_raw --inh-caps=-all --ambient-caps=-all \
            --no-new-privs /usr/bin/python3 -IB tests/system/kernel_split.py --netns
    ' check-netns "$parent_net" "$parent_mount"
