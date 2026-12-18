#!/bin/bash
# Run on the dedicated gateway after the base installation.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $EUID == 0 && $(uname -m) == x86_64 && -d /etc/demenzia/server ]]
umask 077
prefix=/opt/demenzia
store=/var/lib/demenzia-shield
[[ ! -L $store && ! -L $prefix ]]
if ! /usr/bin/python3 -IB -c "import bcrypt,yaml" 2>/dev/null; then
    export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
    apt-get install -y --no-install-recommends --no-remove --no-upgrade python3-bcrypt python3-yaml
fi
if ! getent passwd demenzia-dns >/dev/null; then
    useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin demenzia-dns
fi
[[ $(id -u demenzia-dns) != 0 && $(id -gn demenzia-dns) == demenzia-dns ]]
[[ $(getent passwd demenzia-dns | cut -d: -f6-7) == /nonexistent:/usr/sbin/nologin ]]
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
url=https://github.com/AdguardTeam/AdGuardHome/releases/download/v1.0.2/AdGuardHome_linux_amd64.tar.gz
curl --proto '=https' -fsSL --retry 3 --max-time 120 "$url" -o "$tmp/agh.tar.gz"
echo "65272303eebdbf85f12a752e3c6e779c2761aa77f98ee03f9ff20134314fec2c  $tmp/agh.tar.gz" | sha256sum -c -
tar -xzf "$tmp/agh.tar.gz" -C "$tmp" --no-same-owner ./AdGuardHome/AdGuardHome ./AdGuardHome/LICENSE.txt
install -m755 "$tmp/AdGuardHome/AdGuardHome" "$prefix/bin/AdGuardHome.new"
mv -T "$prefix/bin/AdGuardHome.new" "$prefix/bin/AdGuardHome"
install -m644 "$tmp/AdGuardHome/LICENSE.txt" "$prefix/AdGuardHome-LICENSE.txt"
install -m644 server/ubuntu/shield.py "$prefix/shield.py"
install -m644 server/ubuntu/demenzia-shield{,-net}.service /etc/systemd/system/
install -d -m700 -o demenzia-dns -g demenzia-dns "$store"
/usr/bin/python3 -IB "$prefix/shield.py" init
systemctl daemon-reload
systemctl restart demenzia-shield.service
/usr/bin/python3 -IB "$prefix/shield.py" ready
install -d -m755 /etc/systemd/system/demenzia-server@.service.d
printf '%s\n' '[Unit]' 'Wants=demenzia-shield.service' 'After=demenzia-shield.service' > "$tmp/shield"
install -m644 "$tmp/shield" /etc/systemd/system/demenzia-server@.service.d/10-shield.conf
systemctl daemon-reload
/usr/sbin/sshd -t
