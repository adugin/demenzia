#!/usr/bin/env bash
# Install a build produced by build.sh into /opt/AmneziaVPN, matching the layout
# upstream's own Linux installer uses, and register the systemd service and
# desktop entry. Run with sudo.
#
# This deliberately does not run upstream's deploy/data/linux/post_install.sh:
# that script also calls killall, toggles steamos-readonly and writes its own
# log files. The steps below are the same minus the parts that do not apply.

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

[ "$(id -u)" -eq 0 ] || die "run this with sudo"

# The user who owns the desktop session, not root.
TARGET_USER="${SUDO_USER:-}"
[ -n "$TARGET_USER" ] || die "cannot determine the invoking user; run via sudo, not as root directly"

[ -d "$SRC_DIR/build" ] || die "no build found at $SRC_DIR/build -- run ./scripts/build.sh first"

# ---------------------------------------------------------------------- stage
info "staging"
rm -rf "$STAGE_DIR"
export PATH="$SRC_DIR/.venv/bin:$PATH"
cmake --install "$SRC_DIR/build" --prefix "$STAGE_DIR" >/dev/null
step "$(du -sh "$STAGE_DIR" | cut -f1) staged at $STAGE_DIR"

# ---------------------------------------------------------------------- group
# Patch 0002 restricts the privileged service's IPC socket to root and members
# of this group. Group membership is resolved from the group database, not from
# the caller's supplementary groups, so it takes effect without a re-login.
info "access group"
if getent group "$AMNEZIA_IPC_GROUP" >/dev/null; then
    step "group $AMNEZIA_IPC_GROUP exists"
else
    groupadd -r "$AMNEZIA_IPC_GROUP"
    step "created group $AMNEZIA_IPC_GROUP"
fi
if id -nG "$TARGET_USER" | tr ' ' '\n' | grep -qx "$AMNEZIA_IPC_GROUP"; then
    step "$TARGET_USER already in $AMNEZIA_IPC_GROUP"
else
    usermod -aG "$AMNEZIA_IPC_GROUP" "$TARGET_USER"
    step "added $TARGET_USER to $AMNEZIA_IPC_GROUP"
fi

# -------------------------------------------------------------------- install
info "installing to $INSTALL_PREFIX"
systemctl stop AmneziaVPN 2>/dev/null || true
# The tree is made read-only after install, so make it writable again to replace it.
chmod -R u+w "$INSTALL_PREFIX" 2>/dev/null || true
rm -rf "$INSTALL_PREFIX"
cp -r "$STAGE_DIR" "$INSTALL_PREFIX"

install -m 644 "$INSTALL_PREFIX/AmneziaVPN.service" /etc/systemd/system/
install -m 644 "$INSTALL_PREFIX/AmneziaVPN.desktop" /usr/share/applications/
install -m 644 "$INSTALL_PREFIX/AmneziaVPN.png"     /usr/share/pixmaps/
ln -sf "$INSTALL_PREFIX/bin/AmneziaVPN" /usr/local/bin/AmneziaVPN

# Same hardening upstream applies: the installed tree is not writable.
chmod -R a-w "$INSTALL_PREFIX"
step "installed and set read-only"

systemctl daemon-reload
systemctl enable --now AmneziaVPN
sleep 2

info "done"
printf '  %-22s %s\n' "service:"  "$(systemctl is-active AmneziaVPN) / $(systemctl is-enabled AmneziaVPN)"
printf '  %-22s %s\n' "launcher:" "/usr/local/bin/AmneziaVPN"
printf '  %-22s %s\n' "awg:"      "$("$INSTALL_PREFIX/bin/amneziawg-go" --version 2>&1 | head -1)"
echo
echo "Launch AmneziaVPN from the applications menu or run: AmneziaVPN"
echo
warn "Do not kill the client process. The kill switch and split-tunnel routes are"
warn "removed only by a graceful Disconnect. If the process is killed, run"
warn "  sudo $REPO_ROOT/scripts/firewall-cleanup.sh"
