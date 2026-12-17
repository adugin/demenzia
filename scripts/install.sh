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
                /usr/bin/python3 -IB -c 'import sys; sys.path.insert(0, "shared/linux"); import network; network.direct_lan(sys.argv[1])' "$2"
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
install -d -m755 "$prefix"/{bin,lib/engines-3,ssl}
install -m755 "$runtime/bin/"{demenzia-transport,demenzia-certcheck,openssl} "$prefix/bin/"
install -m644 "$runtime/lib/"{libcrypto.so.3,libssl.so.3} "$prefix/lib/"
install -m644 "$runtime/lib/engines-3/gost.so" "$prefix/lib/engines-3/"
install -m644 shared/linux/{daemon,network,profiles,manage,pairing}.py shared/native/{gost,pq}.cnf "$prefix/"
if [[ $1 == server ]]; then
    install -m644 server/ubuntu/devices.py "$prefix/"
    install -m644 server/ubuntu/demenzia-{server@,forward}.service /etc/systemd/system/
else
    install -m644 clients/ubuntu/demenzia-client@.service /etc/systemd/system/
    install -m644 clients/ubuntu/{client,gui,desktop,applications,share,password_ssh,gateway_probe,gateway_bundle}.py "$prefix/"
    install -m644 clients/ubuntu/preferences.py "$prefix/"
    install -d -m755 "$prefix/contracts"
    install -m644 contracts/settings-v1.schema.json "$prefix/contracts/"
    install -m644 clients/ubuntu/{policy,dnsworker,splitdns}.py "$prefix/"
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
    install -Dm644 clients/qt/qml/mark.svg /usr/share/icons/hicolor/scalable/apps/demenzia.svg
    if [[ -n ${2:-} ]]; then
        printf '%s\n' "$2" > "$prefix/lan.conf"
        chmod 644 "$prefix/lan.conf"
    fi
    install -m755 clients/ubuntu/demenzia /usr/local/bin/
    install -Dm755 clients/ubuntu/demenzia-session /usr/libexec/demenzia-session
    install -Dm644 clients/ubuntu/org.demenzia.vpn.policy /usr/share/polkit-1/actions/org.demenzia.vpn.policy
    install -m644 clients/ubuntu/DemenziaVPN.desktop /usr/share/applications/
    /usr/bin/python3 -IB clients/ubuntu/gateway_bundle.py "$prefix"
fi
systemctl daemon-reload
echo "DemenziaVPN $1 installed (stopped)"
