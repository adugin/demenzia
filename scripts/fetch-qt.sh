#!/usr/bin/env bash
# Fetch Qt for linux_arm64 with a verifiable chain of trust.
#
# The usual installer (aqtinstall) cannot help when download.qt.io is
# unreachable but mirrors are: it verifies archives against .sha256 files that
# only the official host publishes, so what is reachable cannot be verified and
# what can be verified is not reachable.
#
# This script separates delivery from verification:
#
#   * archives are downloaded from a mirror;
#   * every archive is checked against a SHA1 published by download.qt.io and
#     obtained OUT OF BAND -- either fetched here directly, or, if this machine
#     cannot reach that host, taken from scripts/qt-sha1.txt, which was captured
#     from download.qt.io on a machine that could.
#
# The mirror therefore never vouches for its own content.
#
# Regenerating scripts/qt-sha1.txt for a different Qt version is described in
# docs/QT-BOOTSTRAP.md.

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

# This only downloads and unpacks; it can usefully be run on another machine to
# stage Qt for one that cannot reach a mirror. So warn rather than refuse.
case "$(uname -m)" in
    aarch64|arm64) : ;;
    *) warn "this machine is $(uname -m); the arm64 Qt fetched here will only run on aarch64" ;;
esac

QT_SHORT="${QT_VERSION//./}"                       # 6.10.1 -> 6101
BASE_PATH="online/qtsdkrepository/linux_arm64/desktop/qt6_${QT_SHORT}/qt6_${QT_SHORT}"
OFFICIAL="https://download.qt.io"
MIRRORS=(
    "https://ftp.fau.de/qtproject"
    "https://mirrors.ocf.berkeley.edu/qt"
    "https://qt-mirror.dannhauer.de/qt"
)

DL_DIR="$DEMENZIA_WORK/qt-dl"
mkdir -p "$DL_DIR/archives" "$QT_ROOT"

reachable() { curl -sf -o /dev/null --max-time 15 "$1" 2>/dev/null; }

pick_mirror() {
    for m in "${MIRRORS[@]}"; do
        if reachable "$m/$BASE_PATH/Updates.xml"; then echo "$m"; return 0; fi
    done
    return 1
}

info "selecting a source for Qt $QT_VERSION ($QT_ARCH)"
MIRROR="$(pick_mirror)" || die "no configured mirror is reachable"
step "mirror: $MIRROR"

if reachable "$OFFICIAL/$BASE_PATH/Updates.xml"; then
    step "download.qt.io is reachable; digests will be taken from it directly"
    DIGEST_SOURCE="official"
else
    step "download.qt.io is NOT reachable; using the pinned digests in scripts/qt-sha1.txt"
    DIGEST_SOURCE="pinned"
    [ -s "$REPO_ROOT/scripts/qt-sha1.txt" ] \
        || die "scripts/qt-sha1.txt is missing and the official host is unreachable"
fi

# ---------------------------------------------------------------- package index
info "fetching the package index"
curl -sSf --max-time 120 -o "$DL_DIR/Updates.xml" "$MIRROR/$BASE_PATH/Updates.xml"
step "Updates.xml: $(stat -c%s "$DL_DIR/Updates.xml") bytes"

if [ "$DIGEST_SOURCE" = "official" ]; then
    want="$(curl -sSf --max-time 60 "$OFFICIAL/$BASE_PATH/Updates.xml.sha256" | cut -d' ' -f1)"
    got="$(sha256sum "$DL_DIR/Updates.xml" | cut -d' ' -f1)"
    [ "$want" = "$got" ] || die "Updates.xml from the mirror does not match download.qt.io"
    step "index verified against download.qt.io"
fi

# ------------------------------------------------------------------- manifest
# Which archives to take. Derived from Updates.xml so it stays correct if the
# upstream package layout changes; falls back to the pinned copy.
info "building the archive list"
python3 - "$DL_DIR/Updates.xml" "$QT_SHORT" > "$DL_DIR/manifest.txt" <<'PY'
import sys, xml.etree.ElementTree as ET
xml, short = sys.argv[1], sys.argv[2]
wanted = {
    f"qt.qt6.{short}.linux_gcc_arm64",                       # qtbase, qtdeclarative, qtsvg, qttools, icu, ...
    f"qt.qt6.{short}.addons.qtremoteobjects.linux_gcc_arm64",
    f"qt.qt6.{short}.addons.qt5compat.linux_gcc_arm64",
    f"qt.qt6.{short}.addons.qtshadertools.linux_gcc_arm64",
}
for pkg in ET.parse(xml).getroot().findall("PackageUpdate"):
    name = pkg.findtext("Name")
    if name not in wanted:
        continue
    version = pkg.findtext("Version")
    for archive in (pkg.findtext("DownloadableArchives") or "").split(","):
        archive = archive.strip()
        if archive:
            print(f"{name}/{version}{archive}")
PY
step "$(wc -l < "$DL_DIR/manifest.txt") archives to fetch"

# -------------------------------------------------------------------- digests
DIGESTS="$DL_DIR/sha1.txt"
if [ "$DIGEST_SOURCE" = "official" ]; then
    info "fetching authoritative digests from download.qt.io"
    : > "$DIGESTS"
    while IFS= read -r path; do
        h="$(curl -sSf --max-time 60 "$OFFICIAL/$BASE_PATH/$path.sha1" || true)"
        [ ${#h} -eq 40 ] || die "no digest for $(basename "$path")"
        printf '%s  %s\n' "$h" "$(basename "$path")" >> "$DIGESTS"
    done < "$DL_DIR/manifest.txt"
else
    cp "$REPO_ROOT/scripts/qt-sha1.txt" "$DIGESTS"
fi
step "$(wc -l < "$DIGESTS") digests"

# ------------------------------------------------------------------- download
info "downloading and verifying"
fail=0
while IFS= read -r path; do
    name="$(basename "$path")"
    want="$(grep -F " $name" "$DIGESTS" | cut -d' ' -f1)"
    [ ${#want} -eq 40 ] || { warn "no digest for $name"; fail=1; continue; }
    out="$DL_DIR/archives/$name"

    if [ -f "$out" ] && [ "$(sha1sum "$out" | cut -d' ' -f1)" = "$want" ]; then
        step "cached   $name"; continue
    fi
    curl -sSf -L --max-time 1800 --retry 3 -o "$out" "$MIRROR/$BASE_PATH/$path" \
        || { warn "download failed: $name"; fail=1; continue; }

    got="$(sha1sum "$out" | cut -d' ' -f1)"
    if [ "$got" = "$want" ]; then
        step "verified $name ($(stat -c%s "$out") bytes)"
    else
        warn "DIGEST MISMATCH for $name -- discarding"
        rm -f "$out"; fail=1
    fi
done < "$DL_DIR/manifest.txt"
[ "$fail" -eq 0 ] || die "one or more archives could not be verified"

# -------------------------------------------------------------------- extract
info "extracting into $QT_ROOT"
rm -rf "$QT_ROOT"; mkdir -p "$QT_ROOT"
for f in "$DL_DIR"/archives/*.7z; do
    7z x -y -bso0 -bsp0 -o"$QT_ROOT" "$f" >/dev/null || die "failed to extract $f"
done

# The ICU libraries land at the prefix root, but libQt6Core has RUNPATH=$ORIGIN
# and looks for them next to itself. Without this move Qt will not start.
if compgen -G "$QT_ROOT/libicu*.so*" > /dev/null; then
    mv "$QT_ROOT"/libicu*.so* "$QT_ROOT/lib/"
    step "moved ICU libraries into lib/"
fi

"$QT_ROOT/bin/qmake" -query QT_VERSION >/dev/null 2>&1 \
    || die "Qt does not run after extraction"
info "Qt $("$QT_ROOT/bin/qmake" -query QT_VERSION) ready at $QT_ROOT"
