#!/usr/bin/env bash
# Recover a machine left firewalled after the AmneziaVPN client was killed
# instead of disconnected.
#
# The client installs a kill switch as iptables chains named amnvpn.* plus one
# explicit route per split-tunnel exception. Both are removed by a graceful
# Disconnect. If the process dies without that, the kill switch keeps blocking
# everything that is not the (now non-existent) tunnel, and the machine appears
# to have lost its internet connection while the LAN still works.
#
# This removes only chains named amnvpn.* and only routes that carry an explicit
# gateway and no "proto" attribute -- DHCP and kernel routes always carry one, so
# they are left alone. Docker's rules are untouched.
#
# Run with sudo. Safe to run when nothing is wrong: it will report zero changes.

set -uo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run this with sudo" >&2; exit 1; }

say() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }

removed_rules=0
removed_routes=0

# ------------------------------------------------------------ firewall chains
for cmd in iptables ip6tables; do
    command -v "$cmd" >/dev/null || continue
    for table in filter nat mangle raw; do
        # Detach the jumps into amnvpn chains first, otherwise they cannot be deleted.
        while "$cmd" -t "$table" -S 2>/dev/null | grep -qE '^-A \S+ -j amnvpn'; do
            rule="$("$cmd" -t "$table" -S | grep -E '^-A \S+ -j amnvpn' | head -1)"
            chain="$(awk '{print $2}' <<<"$rule")"
            target="$(awk '{print $NF}' <<<"$rule")"
            "$cmd" -t "$table" -D "$chain" -j "$target" 2>/dev/null \
                && { echo "  detached $cmd/$table/$chain -> $target"; removed_rules=$((removed_rules+1)); }
        done
        for chain in $("$cmd" -t "$table" -S 2>/dev/null | awk '/^-N amnvpn/{print $2}'); do
            "$cmd" -t "$table" -F "$chain" 2>/dev/null
        done
        for chain in $("$cmd" -t "$table" -S 2>/dev/null | awk '/^-N amnvpn/{print $2}'); do
            "$cmd" -t "$table" -X "$chain" 2>/dev/null \
                && { echo "  removed  $cmd/$table/$chain"; removed_rules=$((removed_rules+1)); }
        done
    done
done
say "firewall: $removed_rules objects removed"

# ----------------------------------------------------------- leftover routes
# Split-tunnel exceptions are installed as "PREFIX via GATEWAY dev IFACE" with
# no proto. Match that shape against the gateways currently used by a default
# route, so nothing unrelated is considered.
mapfile -t GATEWAYS < <(ip route | awk '/^default via/{print $3}' | sort -u)
for gw in "${GATEWAYS[@]}"; do
    while read -r line; do
        case "$line" in
            default*|*proto*) continue ;;
        esac
        prefix="$(awk '{print $1}' <<<"$line")"
        dev="$(awk '{for(i=1;i<=NF;i++) if($i=="dev") print $(i+1)}' <<<"$line")"
        [ -n "$prefix" ] && [ -n "$dev" ] || continue
        ip route del "$prefix" via "$gw" dev "$dev" 2>/dev/null \
            && { echo "  removed route $prefix via $gw"; removed_routes=$((removed_routes+1)); }
    done < <(ip route | grep -F "via $gw ")
done
say "routes: $removed_routes removed"

# ------------------------------------------------------------- leftover links
for iface in $(ip -br link 2>/dev/null | awk '/^amn[0-9]/{print $1}'); do
    ip link del "$iface" 2>/dev/null && echo "  removed interface $iface"
done

# ------------------------------------------------------------------ verdict
say "state"
printf '  %-22s %s\n' "amnvpn chains left:" "$(iptables -S 2>/dev/null | grep -c amnvpn)"
printf '  %-22s %s\n' "default routes:"     "$(ip route | grep -c '^default')"
printf '  %-22s %s\n' "internet:"           "$(ping -c1 -W3 1.1.1.1 >/dev/null 2>&1 && echo ok || echo unreachable)"
printf '  %-22s %s\n' "docker chains:"      "$(iptables -S 2>/dev/null | grep -c '^-N DOCKER')"
