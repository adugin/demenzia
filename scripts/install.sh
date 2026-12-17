#!/bin/bash
# Requires root. No start, enable, networking or tunnel creation.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID == 0 ]]
case $1 in
    client) [[ $(uname -m) == aarch64 ]]
            [[ -f build/desktop/geosite.json.gz && -d build/desktop/router/re2 ]]
            [[ -s build/desktop/ui.rcc && -x build/desktop/qtlib/PySide6/Qt/libexec/rcc ]]
            if [[ -n ${2:-} ]]; then
                /usr/bin/python3 -IB -c 'import sys; sys.path.insert(0, "src"); import network; network.direct_lan(sys.argv[1])' "$2"
            fi
            /usr/bin/python3 -I -c "import paramiko, jsonschema, cryptography, PIL; from gi.repository import Gio" || {
                echo 'Install python3-paramiko python3-jsonschema python3-cryptography python3-pil python3-gi' >&2
                exit 1
            }
            for cmd in ssh pkexec nft resolvectl ip ss curl systemd-run; do command -v "$cmd" >/dev/null; done ;;
    server) [[ $(uname -m) == x86_64 && -f /etc/os-release ]]
            grep -qx 'ID=ubuntu' /etc/os-release ;;
    *) exit 2 ;;
esac
prefix=/opt/demenzia
runtime=build/runtime
sessions=$(systemctl list-units --state=active,activating,deactivating --no-legend 'demenzia-*@*.service')
if [[ -n $sessions ]]; then
    echo 'Stop active sessions before updating' >&2
    exit 1
fi
if ! getent passwd demenzia >/dev/null; then
    useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin demenzia
fi
[[ $(id -u demenzia) != 0 && $(id -gn demenzia) == demenzia ]]
[[ $(getent passwd demenzia | cut -d: -f6-7) == /nonexistent:/usr/sbin/nologin ]]
[[ ! -L "$prefix" && ! -L /etc/demenzia ]]
install -d -m700 /etc/demenzia "/etc/demenzia/$1"
install -d -m755 "$prefix"/{bin,lib/engines-3,ssl,scripts,src,units}
install -m755 "$runtime/bin/"{demenzia-transport,demenzia-certcheck,openssl} "$prefix/bin/"
install -m644 "$runtime/lib/"{libcrypto.so.3,libssl.so.3} "$prefix/lib/"
install -m644 "$runtime/lib/engines-3/gost.so" "$prefix/lib/engines-3/"
install -m644 src/{daemon,network,profiles,manage,pairing}.py src/gost.cnf src/pq.cnf "$prefix/"
install -m644 "units/demenzia-$1@.service" /etc/systemd/system/
if [[ $1 == server ]]; then
    install -m644 src/devices.py "$prefix/"
    install -m644 units/demenzia-forward.service /etc/systemd/system/
else
    install -m644 src/{client,gui,desktop,applications,share,password_ssh,gateway_probe}.py "$prefix/"
    install -m644 src/preferences.py "$prefix/"
    install -d -m755 "$prefix/contracts"
    install -m644 contracts/settings-v1.schema.json "$prefix/contracts/"
    install -m644 src/{policy,dnsworker,splitdns}.py "$prefix/"
    install -m644 build/desktop/geosite.json.gz "$prefix/"
    for package in router qtlib; do
        dest="$prefix/$package"
        [[ ! -L $dest ]]
        next=$(mktemp -d "$prefix/.$package.XXXXXXXX")
        cp -a --no-preserve=ownership "build/desktop/$package/." "$next/"
        chmod -R go-w "$next"
        chmod 755 "$next"
        if [[ -d $dest ]]; then
            previous=$(mktemp -d "$prefix/.previous.XXXXXXXX")
            mv "$dest" "$previous/"
            if ! mv "$next" "$dest"; then
                mv "$previous/$package" "$dest"
                exit 1
            fi
            rm -rf -- "$previous"
        else
            mv "$next" "$dest"
        fi
    done
    install -m644 build/desktop/ui.rcc "$prefix/ui.rcc.new"
    mv -T "$prefix/ui.rcc.new" "$prefix/ui.rcc"
    install -m644 build/assets/{OFL,Lucide-LICENSE,GeoSite-LICENSE}.txt "$prefix/"
    install -Dm644 src/qml/mark.svg /usr/share/icons/hicolor/scalable/apps/demenzia.svg
    if [[ -n ${2:-} ]]; then
        printf '%s\n' "$2" > "$prefix/lan.conf"
        chmod 644 "$prefix/lan.conf"
    fi
    install -m755 scripts/demenzia /usr/local/bin/
    install -Dm755 scripts/demenzia-session /usr/libexec/demenzia-session
    install -Dm644 units/org.demenzia.vpn.policy /usr/share/polkit-1/actions/org.demenzia.vpn.policy
    install -m644 units/DemenziaVPN.desktop /usr/share/applications/
    # Ship only the source files needed to provision a new gateway.
    install -m644 src/{daemon,network,profiles,manage,pairing}.py src/gost.cnf src/pq.cnf src/transport.c src/certcheck.c src/cert_policy.h "$prefix/src/"
    install -m644 src/{shield,devices}.py "$prefix/src/"
    install -m644 scripts/install-shield.sh scripts/upgrade.py "$prefix/scripts/"
    install -m644 units/demenzia-shield*.service "$prefix/units/"
    install -m644 scripts/{bootstrap,build,compile,install}.sh "$prefix/scripts/"
    install -m644 units/demenzia-{server@,forward}.service "$prefix/units/"
    install -m644 LICENSE "$prefix/"
fi
systemctl daemon-reload
echo "DemenziaVPN $1 installed (stopped)"
