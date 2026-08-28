#!/usr/bin/env python3
"""End-to-end AmneziaWG test for the locally built amneziawg-go.

Proves that the userspace AmneziaWG implementation actually completes a
handshake and carries traffic on this machine and architecture, with the
obfuscation parameters that define each protocol version -- rather than merely
checking that the binary starts.

Two amneziawg-go instances are started: a "server" in the root network
namespace and a "client" in a namespace of its own, joined by a veth pair.
Both sides are given identical AWG parameters. A successful ping across the
tunnel means the handshake and data path work.

Nothing leaves the machine: the addresses are private, the keys are generated
per run and discarded, and the namespace, interfaces and processes are removed
on exit even if the test fails.

Requires root (it creates network namespaces and TUN devices).

Usage:
    sudo ./tests/awg-e2e.py --profile v2
    sudo ./tests/awg-e2e.py --profile v3.1
    sudo ./tests/awg-e2e.py --profile both
"""

import argparse
import os
import socket
import subprocess
import sys
import time

try:
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    from cryptography.hazmat.primitives import serialization
except ImportError:
    sys.exit("python3-cryptography is required: sudo apt-get install python3-cryptography")

DEFAULT_BINARY = "/opt/AmneziaVPN/bin/amneziawg-go"
UAPI_DIR = "/var/run/amneziawg"

# How the client classifies a configuration, from
# client/core/models/protocols/awgProtocolConfig.cpp:
#   S3/S4 present, or a range (with a dash) in H1-H4  -> version 2
#   J1-J3 / Itime / RandomTrailers / DisableCookies   -> version 3.1
#   only I1-I5                                        -> version 1.5
#
# The 3.1 values below are exactly the defaults the client writes when it
# installs an AmneziaWG container on a server
# (client/core/utils/constants/protocolConstants.h), so this exercises the
# configuration a fresh install would actually produce.

JUNK1 = ("<r 2><b 0x858000010001000000000669636c6f756403636f6d0000010001"
         "c00c000100010000105a00044d583737>")

COMMON = {
    "jc": "4", "jmin": "40", "jmax": "70",
    "s1": "15", "s2": "39",
    "h1": "1234567", "h2": "7654321", "h3": "1122334", "h4": "4433221",
}

PROFILES = {
    "v2": {
        **COMMON,
        "s3": "88",          # cookie reply packet junk size  -> marks version 2
        "s4": "102",         # transport packet junk size     -> marks version 2
    },
    "v3.1": {
        **COMMON,
        "s3": "88", "s4": "102",
        "i1": JUNK1,
        "content_padding_addition": "10-100",
        "rekey_after_time": "100-120",
        "rekey_timeout": "3-7",
        "reject_after_time": "150-180",
        "keepalive_timeout": "5-15",
        "max_handshake_attempts": "15-20",
        "random_trailers": "true",
        "disable_cookies": "true",
    },
}

REPORT_KEYS = (
    "last_handshake_time_sec", "rx_bytes", "tx_bytes",
    "jc", "s3", "s4", "h1", "h4",
    "random_trailers", "disable_cookies", "content_padding_addition",
    "max_handshake_attempts", "rekey_after_time", "i1",
)


def sh(cmd, netns=None, check=False):
    if netns:
        cmd = f"ip netns exec {netns} " + cmd
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if check and r.returncode:
        print(f"  ! {cmd}\n    {r.stderr.strip()}")
    return r


def keypair():
    k = X25519PrivateKey.generate()
    priv = k.private_bytes(serialization.Encoding.Raw,
                           serialization.PrivateFormat.Raw,
                           serialization.NoEncryption())
    pub = k.public_key().public_bytes(serialization.Encoding.Raw,
                                      serialization.PublicFormat.Raw)
    return priv.hex(), pub.hex()


def uapi(sock_path, payload, timeout=8):
    """Speak the wireguard-go UAPI protocol over its unix socket."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect(sock_path)
    s.sendall(payload.encode())
    buf = b""
    while True:
        try:
            chunk = s.recv(4096)
        except socket.timeout:
            break
        if not chunk:
            break
        buf += chunk
        if buf.endswith(b"\n\n"):
            break
    s.close()
    return buf.decode()


class Topology:
    """Isolated two-peer topology; removes itself on exit."""

    def __init__(self, tag, binary):
        self.ns = f"awgt{tag}"
        self.srv = f"awg{tag}s"
        self.cli = f"awg{tag}c"
        self.veth_a = f"vth{tag}a"
        self.veth_b = f"vth{tag}b"
        self.binary = binary
        self.link_net = f"10.{tag}.0"
        self.tun_net = f"10.{tag}.99"

    def __enter__(self):
        self.destroy()
        sh(f"ip netns add {self.ns}", check=True)
        sh(f"ip link add {self.veth_a} type veth peer name {self.veth_b}", check=True)
        sh(f"ip link set {self.veth_b} netns {self.ns}", check=True)
        sh(f"ip addr add {self.link_net}.1/24 dev {self.veth_a}", check=True)
        sh(f"ip link set {self.veth_a} up", check=True)
        sh(f"ip addr add {self.link_net}.2/24 dev {self.veth_b}", netns=self.ns, check=True)
        sh(f"ip link set {self.veth_b} up", netns=self.ns, check=True)
        sh("ip link set lo up", netns=self.ns, check=True)
        return self

    def __exit__(self, *exc):
        self.destroy()

    def destroy(self):
        sh("pkill -x amneziawg-go")
        time.sleep(1)
        sh(f"ip netns del {self.ns}")
        sh(f"ip link del {self.veth_a}")
        sh(f"ip link del {self.srv}")
        sh(f"ip link del {self.cli}")
        for name in (self.srv, self.cli):
            try:
                os.unlink(f"{UAPI_DIR}/{name}.sock")
            except OSError:
                pass

    def start_daemons(self):
        subprocess.Popen(f"{self.binary} -f {self.srv}",
                         shell=True, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.Popen(f"ip netns exec {self.ns} {self.binary} -f {self.cli}",
                         shell=True, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(20):
            if (os.path.exists(f"{UAPI_DIR}/{self.srv}.sock")
                    and os.path.exists(f"{UAPI_DIR}/{self.cli}.sock")):
                time.sleep(1)
                return True
            time.sleep(0.5)
        return False


def run_profile(name, binary, tag):
    params = PROFILES[name]
    print(f"\n{'=' * 62}\nAmneziaWG {name}\n{'=' * 62}")

    with Topology(tag, binary) as topo:
        if not topo.start_daemons():
            print("  ! amneziawg-go did not create its UAPI sockets")
            return False

        srv_priv, srv_pub = keypair()
        cli_priv, cli_pub = keypair()
        shared = "".join(f"{k}={v}\n" for k, v in params.items())

        r1 = uapi(f"{UAPI_DIR}/{topo.srv}.sock",
                  f"set=1\nprivate_key={srv_priv}\nlisten_port=51820\n{shared}"
                  f"public_key={cli_pub}\nallowed_ip={topo.tun_net}.2/32\n\n")
        r2 = uapi(f"{UAPI_DIR}/{topo.cli}.sock",
                  f"set=1\nprivate_key={cli_priv}\nlisten_port=51821\n{shared}"
                  f"public_key={srv_pub}\nendpoint={topo.link_net}.1:51820\n"
                  f"allowed_ip={topo.tun_net}.1/32\npersistent_keepalive_interval=5\n\n")
        print(f"  configure: server {r1.strip()} | client {r2.strip()}")
        if "errno=0" not in r1 or "errno=0" not in r2:
            print("  ! the daemon rejected the configuration")
            return False

        sh(f"ip addr add {topo.tun_net}.1/24 dev {topo.srv}", check=True)
        sh(f"ip link set {topo.srv} up", check=True)
        sh(f"ip addr add {topo.tun_net}.2/24 dev {topo.cli}", netns=topo.ns, check=True)
        sh(f"ip link set {topo.cli} up", netns=topo.ns, check=True)

        time.sleep(3)
        ping = sh(f"ping -c 4 -W 3 {topo.tun_net}.1", netns=topo.ns)
        for line in (ping.stdout or ping.stderr).strip().splitlines():
            print(f"  {line}")

        print("  server readback:")
        state = uapi(f"{UAPI_DIR}/{topo.srv}.sock", "get=1\n\n")
        for line in state.splitlines():
            if line.split("=")[0] in REPORT_KEYS:
                print(f"    {line[:100]}")

        ok = ping.returncode == 0
        print(f"\n  RESULT: {'PASS' if ok else 'FAIL'}")
        return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", choices=["v2", "v3.1", "both"], default="both")
    ap.add_argument("--binary", default=DEFAULT_BINARY,
                    help=f"path to amneziawg-go (default: {DEFAULT_BINARY})")
    args = ap.parse_args()

    if os.geteuid() != 0:
        sys.exit("this test creates network namespaces and TUN devices; run it with sudo")
    if not os.path.isfile(args.binary):
        sys.exit(f"amneziawg-go not found at {args.binary} -- build and install first, "
                 f"or pass --binary")

    profiles = ["v2", "v3.1"] if args.profile == "both" else [args.profile]
    results = {}
    for i, name in enumerate(profiles):
        results[name] = run_profile(name, args.binary, tag=31 + i)

    print(f"\n{'=' * 62}")
    for name, ok in results.items():
        print(f"  AmneziaWG {name:5} {'PASS' if ok else 'FAIL'}")
    sys.exit(0 if all(results.values()) else 1)


if __name__ == "__main__":
    main()
