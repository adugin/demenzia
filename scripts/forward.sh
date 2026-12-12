#!/bin/bash
# Only on an explicitly started, dedicated gateway. Existing forwarding
# belongs to the administrator. Never turn it off in that case.
set -euo pipefail
state=/run/demenzia-forward/owned
flag=/proc/sys/net/ipv4/ip_forward
case $1 in
    start)
        if [[ $(cat "$flag") == 0 ]]; then
            nft -f - <<'NFT'
create table inet demenzia_gateway
add chain inet demenzia_gateway guard { type filter hook forward priority 100; policy drop; }
add rule inet demenzia_gateway guard iifname "dmzs*" accept
add rule inet demenzia_gateway guard oifname "dmzs*" accept
NFT
            touch "$state"
            echo 1 > "$flag"
        fi
        ;;
    stop)
        if [[ -f "$state" ]]; then
            echo 0 > "$flag"
            nft delete table inet demenzia_gateway
            unlink "$state"
        fi
        ;;
    *) exit 2 ;;
esac
