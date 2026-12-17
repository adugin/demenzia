"""Build a binary Qt resource bundle from reviewed QML, fonts and static icons."""
import hashlib
from pathlib import Path
import subprocess
import tarfile
import urllib.request
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "build/assets"
OUT = ROOT / "build/desktop"
QML = ROOT / "clients/qt/qml"
ICONS = """house git-fork shield-check settings-2 power share-2 plus chevron-right chevron-down
arrow-left server globe lock-keyhole key-round check arrow-up arrow-down upload network info eye
eye-off refresh-cw file-text trash-2 qr-code external-link copy layout-grid moon clock x shield-ban
list-filter search hard-drive shield-alert fingerprint user-round check-check settings laptop
smartphone monitor download arrow-right logs file-up file-down badge-check shield-off circle-help
router cable scan-line zap file-key-2 link-2 unplug toggle-right blocks sun folder-open pencil pen-line
lock lock-open user-round-plus shield-half globe-lock wrench package-check circle-alert circle-check
scan-qr-code shield video""".split()
FONT = "https://raw.githubusercontent.com/google/fonts/main/ofl/onest/"


def fetch(filename, url, digest):
    target = ASSETS / filename
    if target.exists():
        data = target.read_bytes()
    else:
        if not url.startswith("https://"):
            raise ValueError("HTTPS asset URL required")
        with urllib.request.urlopen(url, timeout=50) as reply:  # noqa: S310 - pinned HTTPS assets
            if not reply.geturl().startswith("https://"):
                raise ValueError("Unsafe asset redirect")
            data = reply.read(18000001)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Invalid checksum: " + filename)
    if not target.exists():
        target.write_bytes(data)
    return target


def bundle():
    ASSETS.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    assets = {"ui/" + f.name: f for f in QML.iterdir()
              if f.name == "qmldir" or f.suffix in {".qml", ".svg"}}
    assets["Onest.ttf"] = fetch("Onest.ttf", FONT + "Onest%5Bwght%5D.ttf",
                                "966c5c29b4755da84b6854d5c21dd4eaa2420225d0e9874de602de176d4a9f31")
    assets["OFL.txt"] = fetch("OFL.txt", FONT + "OFL.txt",
                              "071195d8806e226faeee60259c28ca67b458227af5195a73f5cfcab06e3003bc")
    assets["GeoSite-LICENSE.txt"] = fetch("GeoSite-LICENSE.txt",
        "https://raw.githubusercontent.com/v2fly/domain-list-community/master/LICENSE",
        "b9d84a22870d3f21c91a4c6e410c9cc51d00902f5233ad0c84011479244bf7d2")
    archive = fetch("lucide.tgz", "https://registry.npmjs.org/lucide-static/-/lucide-static-1.93.0.tgz",
                    "cfa89e123098d7e24a2d7a1d859d19669164dae32e21ba44bf482df77c8202bf")
    with tarfile.open(archive) as source:
        for name in [f"icons/{key}.svg" for key in ICONS] + ["LICENSE"]:
            member = source.getmember("package/" + name)
            if not member.isfile() or member.size > 100000:
                raise ValueError(name)
            stream = source.extractfile(member)
            if stream is None:
                raise ValueError(name)
            with stream:
                data = stream.read()
            if name.endswith(".svg"):
                if any(s in data.lower() for s in (b"href", b"script", b"entity", b"url(", b"foreignobject")):
                    raise ValueError(name)
                data = data.replace(b"currentColor", b"#ffffff")
            else:
                name = "Lucide-LICENSE.txt"
            path = ASSETS / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            assets[name] = path
    tree = ET.Element("RCC")
    resources = ET.SubElement(tree, "qresource", prefix="/")
    for name, path in sorted(assets.items()):
        ET.SubElement(resources, "file", alias=name).text = str(path)
    ET.ElementTree(tree).write(OUT / "ui.qrc")
    executable = OUT / "qtlib/PySide6/Qt/libexec/rcc"
    subprocess.run([executable, "--binary", "--no-compress", "-o", OUT / "ui.rcc.tmp",
                    OUT / "ui.qrc"], check=True)
    (OUT / "ui.rcc.tmp").replace(OUT / "ui.rcc")
    print("Qt resource bundle", len(assets), "assets")


if __name__ == "__main__":
    bundle()
