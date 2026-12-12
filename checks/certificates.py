"""Local certificate policy checks. Only temporary keys, no network or services."""
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
import profiles
import manage

if os.geteuid() == 0:
    raise SystemExit("Run the offline certificate check as a regular user")

runtime = Path(os.environ.get("BUILD_DIR", root / "build")).resolve() / "runtime"
with tempfile.TemporaryDirectory() as tmp:
    profiles.BASE = base = Path(tmp)
    for name in ("bin", "lib"):
        (base / name).symlink_to(runtime / name)
    for name in ("pq.cnf", "gost.cnf"):
        (base / name).symlink_to(root / "src" / name)

    checker = base / "context"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                    "-ffunction-sections", "-Wl,--gc-sections", "-I", str(runtime / "include"),
                    root / "checks/context.c", "-L", runtime / "lib", "-lssl", "-lcrypto",
                    "-o", checker], check=True)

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
            for other in profiles.PROFILES.values():
                if other != profile:
                    reject(other, pem, role)
        for role, remote in (("client", "server"), ("server", "client")):
            local = base / name / role
            pin = local / "peer.pem"
            try:
                profile.check_installed(local, role)
            except ValueError:
                assert not pin.exists()
            else:
                raise AssertionError("Missing peer pin accepted")
            peer = (base / name / remote / "local.pem").read_text(encoding="ascii")
            pin.write_bytes(manage.check_pin(local, peer, profile, remote))
            profile.check_installed(local, role)
            key = local / "key.pem"
            key.chmod(0o640)
            try:
                profile.check_installed(local, role)
            except ValueError:
                pass
            else:
                raise AssertionError("Group-readable key accepted")
            finally:
                key.chmod(0o600)
            stream = io.BytesIO()
            profiles.write_credentials(stream, (local / "local.pem", local / "key.pem",
                                                pin))
            credentials = stream.getvalue()
            cmd = [checker, profile.suite, profile.group, role]
            subprocess.run(cmd, input=credentials, env=profile.env, check=True)
            for invalid in (credentials[:-1], credentials + b"extra", b"\xff\xff"):
                result = subprocess.run(cmd, input=invalid, env=profile.env,
                                        stderr=subprocess.PIPE)
                assert result.returncode == 1, "Invalid credentials must fail cleanly"
        print(f"{name}: both roles and TLS contexts validated")

    for name, alg, params in (("kuz", "gost2012_256", "paramset:TCA"),
                              ("kuz", "gost2012_512", "paramset:B"),
                              ("p1024", "EC", "ec_paramgen_curve:prime256v1")):
        profile = profiles.PROFILES[name]
        key, cert = base / "bad.key", base / "bad.pem"
        profile.openssl("genpkey", "-algorithm", alg, "-pkeyopt", params, "-out", key)
        profile.openssl("req", "-new", "-x509", "-key", key, "-days", "1",
                        "-subj", f"/CN=DemenziaVPN-server-{profile.slot}",
                        "-addext", "basicConstraints=critical,CA:FALSE",
                        "-addext", "extendedKeyUsage=serverAuth",
                        "-out", cert)
        reject(profile, cert.read_text(encoding="ascii"), "server")
        print(f"Rejected {alg} {params}")

    profile = profiles.PROFILES["p1024"]
    key = base / "p1024/server/key.pem"
    for ca, usage in (("TRUE", "serverAuth"), ("FALSE", None),
                      ("FALSE", "serverAuth,clientAuth")):
        extras = ["-addext", "extendedKeyUsage=" + usage] if usage else []
        profile.openssl("req", "-new", "-x509", "-key", key, "-days", "1",
                        "-sha384", "-subj", "/CN=DemenziaVPN-server-3",
                        "-addext", "basicConstraints=critical,CA:" + ca,
                        *extras, "-out", cert)
        reject(profile, cert.read_text(encoding="ascii"), "server")

    key.write_bytes((base / "p1024/client/key.pem").read_bytes())
    try:
        profile.identity(key.parent, "server")
    except ValueError:
        pass
    else:
        raise AssertionError("Mismatched local private key accepted")
    print("Rejected ambiguous roles, CA certificates and mismatched keys")
