# Getting Qt for ARM64 with a chain of trust

Qt publishes official `linux_arm64` desktop builds, so this is a download problem rather
than a build problem. It became interesting because of one constraint that is common on
restricted or oddly-routed networks:

> `download.qt.io` was unreachable from the build machine — DNS resolved, but every
> connection timed out — while public mirrors responded normally.

That is awkward, because the usual installer,
[`aqtinstall`](https://github.com/miurahr/aqtinstall), verifies each archive against a
`.sha256` file that **only the official host publishes**. Mirrors carry the archives but not
those digests. So what was reachable could not be verified, and what could verify was not
reachable. `aqt` fails with:

```
Failed to download checksum for the file 'Updates.xml'. This may happen on unofficial mirrors.
```

Pointing it at a mirror with `--base` does not help, for the same reason.

## The approach

Separate **delivery** from **verification**, so the mirror never vouches for its own
content:

1. Fetch the authoritative digests from `download.qt.io` **out of band** — from any machine
   that can reach it. (In the original run this was the laptop administering the build
   host.)
2. Download the archives from a mirror on the build machine.
3. Verify each archive against the out-of-band digest.

`scripts/fetch-qt.sh` does this automatically. If `download.qt.io` is reachable it fetches
the digests directly and the pinned copy is unused; if not, it falls back to
`scripts/qt-sha1.txt`, which was captured from the official host.

As a first check the script also compares the package index itself: `Updates.xml` from the
mirror was byte-identical to the SHA-256 published by `download.qt.io`.

## What is fetched

For `qt6_6101` / `linux_gcc_arm64`, ten archives in the `Ubuntu_24_04-AARCH64` flavour:

- base package: `qtbase`, `qtdeclarative`, `qtsvg`, `qttools`, `qttranslations`,
  `qtwayland`, `icu`
- add-ons required by the client: `qtremoteobjects` (RemoteObjects), `qt5compat`
  (Core5Compat), `qtshadertools`

The client needs `Core Gui Network Xml RemoteObjects Quick Svg QuickControls2 Core5Compat
Concurrent LinguistTools Widgets` (`client/CMakeLists.txt`) and the service additionally
needs `DBus` (`service/server/CMakeLists.txt`). The set above covers all of them.

## The extraction trap

The archives extract flat into the prefix, and the ICU shared libraries land at the prefix
**root**:

```
Qt/6.10.1/gcc_arm64/libicuuc.so.73
Qt/6.10.1/gcc_arm64/lib/libQt6Core.so.6
```

`libQt6Core` declares `RUNPATH=$ORIGIN` and lists `libicui18n.so.73` and `libicuuc.so.73`
as `NEEDED`, so it looks for them **next to itself**, in `lib/`. Left where they land,
nothing Qt-based starts. Move them:

```bash
mv "$QT_ROOT"/libicu*.so* "$QT_ROOT/lib/"
```

`fetch-qt.sh` does this and then runs `qmake -query QT_VERSION` as a smoke test.

## Regenerating the pinned digests

Needed when changing `QT_VERSION`. Run this **on a machine that can reach
`download.qt.io`**, then commit the result as `scripts/qt-sha1.txt`:

```bash
QT_SHORT=6101     # 6.10.1 -> 6101
BASE="https://download.qt.io/online/qtsdkrepository/linux_arm64/desktop/qt6_${QT_SHORT}/qt6_${QT_SHORT}"

curl -sSf -o Updates.xml "$BASE/Updates.xml"
curl -sSf "$BASE/Updates.xml.sha256"          # keep this to verify the index later

python3 - Updates.xml "$QT_SHORT" > manifest.txt <<'PY'
import sys, xml.etree.ElementTree as ET
xml, short = sys.argv[1], sys.argv[2]
wanted = {f"qt.qt6.{short}.linux_gcc_arm64",
          f"qt.qt6.{short}.addons.qtremoteobjects.linux_gcc_arm64",
          f"qt.qt6.{short}.addons.qt5compat.linux_gcc_arm64",
          f"qt.qt6.{short}.addons.qtshadertools.linux_gcc_arm64"}
for p in ET.parse(xml).getroot().findall("PackageUpdate"):
    if p.findtext("Name") in wanted:
        v = p.findtext("Version")
        for a in (p.findtext("DownloadableArchives") or "").split(","):
            if a.strip():
                print(f"{p.findtext('Name')}/{v}{a.strip()}")
PY

: > qt-sha1.txt
while read -r path; do
    printf '%s  %s\n' "$(curl -sSf "$BASE/$path.sha1")" "$(basename "$path")" >> qt-sha1.txt
done < manifest.txt
```

`scripts/qt-manifest.txt` is a copy of the manifest for reference; `fetch-qt.sh` regenerates
it from `Updates.xml` at run time so it stays correct if the package layout changes.

## If you can reach download.qt.io

Then none of this is necessary and `aqtinstall` is the simpler path:

```bash
pip install aqtinstall
aqt install-qt linux_arm64 desktop 6.10.1 linux_gcc_arm64 \
    -m qtremoteobjects qt5compat qtshadertools --outputdir ~/Qt
```

`fetch-qt.sh` still works in that case, and will use the official digests automatically.
