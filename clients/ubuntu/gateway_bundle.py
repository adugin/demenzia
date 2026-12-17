"""One allowlist for staging gateway sources and sending them over verified SSH."""

import io
from pathlib import Path
import subprocess
import sys
import tarfile

FILES = (
    "LICENSE",
    "scripts/build.sh",
    "scripts/compile.sh",
    "scripts/install.sh",
    "shared/linux/daemon.py",
    "shared/linux/manage.py",
    "shared/linux/network.py",
    "shared/linux/pairing.py",
    "shared/linux/profiles.py",
    "shared/native/cert_policy.h",
    "shared/native/certcheck.c",
    "shared/native/gost.cnf",
    "shared/native/pq.cnf",
    "shared/native/transport.c",
    "server/ubuntu/bootstrap.sh",
    "server/ubuntu/demenzia-forward.service",
    "server/ubuntu/demenzia-server@.service",
    "server/ubuntu/demenzia-shield-net.service",
    "server/ubuntu/demenzia-shield.service",
    "server/ubuntu/devices.py",
    "server/ubuntu/install-shield.sh",
    "server/ubuntu/shield.py",
    "server/ubuntu/upgrade.py",
)


def sources(base):
    for name in FILES:
        path = base / name
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"Неверный файл установки: {name}")
        yield name, path


def bundle(base):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as archive:
        for name, path in sources(base):
            archive.add(path, arcname=name, recursive=False)
    return data.getvalue()


if __name__ == "__main__":
    target = Path(sys.argv[1])
    for name, source in sources(Path(__file__).resolve().parents[2]):
        subprocess.run(["/usr/bin/install", "-Dm644", "--", source, target / name], check=True)
