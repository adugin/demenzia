"""Local certificate policy checks. Only temporary keys, no network or services."""
import os
from pathlib import Path
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
import profiles

if os.geteuid() == 0:
    raise SystemExit("Run the offline certificate check as a regular user")

runtime = Path(os.environ.get("BUILD_DIR", root / "build")).resolve() / "runtime"
with tempfile.TemporaryDirectory() as tmp:
    profiles.BASE = base = Path(tmp)
    for name in ("bin", "lib"):
        (base / name).symlink_to(runtime / name)
    for name in ("pq.cnf", "gost.cnf"):
        (base / name).symlink_to(root / "src" / name)

    def reject(profile, cert, role):
        try:
            profile.validate_cert(cert, role)
        except ValueError:
            return
        raise AssertionError("Certificate unexpectedly accepted")

    for name, profile in profiles.PROFILES.items():
        for role in ("client", "server"):
            path = base / name / role
            pem = profile.identity(path, role)
            assert profile.identity(path, role) == pem
            reject(profile, pem, "server" if role == "client" else "client")
            reject(profiles.PROFILES["p1024" if profile.group == "-" else "kuz"], pem, role)
        print(f"{name}: both roles validated")

    for name, alg, params in (("kuz", "gost2012_256", "paramset:TCA"),
                              ("kuz", "gost2012_512", "paramset:B"),
                              ("p1024", "EC", "ec_paramgen_curve:prime256v1")):
        profile = profiles.PROFILES[name]
        key, cert = base / "bad.key", base / "bad.pem"
        profile.openssl("genpkey", "-algorithm", alg, "-pkeyopt", params, "-out", key)
        profile.openssl("req", "-new", "-x509", "-key", key, "-days", "1",
                        "-subj", "/CN=Offline", "-addext", "extendedKeyUsage=serverAuth",
                        "-out", cert)
        reject(profile, cert.read_text(encoding="ascii"), "server")
        print(f"Rejected {alg} {params}")
