# Verification

"It compiles and the window opens" is not evidence that a VPN works. These are the checks
that were actually run, and how to repeat them.

---

## AmneziaWG end to end

[`tests/awg-e2e.py`](../tests/awg-e2e.py) starts two `amneziawg-go` instances — a "server"
in the root network namespace and a "client" in a namespace of its own, joined by a veth
pair — configures both with identical AmneziaWG parameters over the UAPI socket, and pings
across the tunnel. A reply means the handshake completed and the data path works on this
architecture.

```bash
sudo ./tests/awg-e2e.py --profile both
```

Keys are generated per run and discarded; addresses are private; the namespace, interfaces
and processes are removed on exit even when the test fails. Nothing leaves the machine.

### Results on aarch64 (DGX Spark, Ubuntu 24.04.4)

| Profile | Parameters exercised | Result |
|---|---|---|
| **v2** | `S3`, `S4` junk sizes, magic headers `H1`–`H4`, junk packets `Jc/Jmin/Jmax`, `S1/S2` | handshake completed, **4/4 pings, 0% loss**, tx 1051 / rx 692 bytes |
| **v3.1** | the above plus `I1` special junk, `content_padding_addition=10-100`, `rekey_after_time=100-120`, `max_handshake_attempts=15-20`, `random_trailers=on`, `disable_cookies=on` | handshake completed, **4/4 pings, 0% loss**, tx 1285 / rx 904 bytes |

The v3.1 profile uses the exact defaults the client writes when it provisions an AmneziaWG
container on a server (`client/core/utils/constants/protocolConstants.h`), so it exercises
the configuration a fresh install actually produces.

### How the client decides which version a configuration is

Worth knowing, because "version" is **not a stored field** — it is derived from which
parameters are present (`client/core/models/protocols/awgProtocolConfig.cpp`):

| Present | Reported as |
|---|---|
| `J1`–`J3`, `Itime`, `RandomTrailers` or `DisableCookies` | **3.1** |
| `S3`/`S4`, or a range (containing `-`) in `H1`–`H4` | **2** |
| only `I1`–`I5` | **1.5** |
| none of the above | plain WireGuard |

So a configuration is "version 2" because of what it contains. The client cannot be made to
speak v2 by a setting; the server has to offer those parameters.

---

## Real tunnel against a real server

Verified with a live AmneziaWG v2 profile migrated from a Windows client
(see [MIGRATION.md](MIGRATION.md)):

| Check | Observation |
|---|---|
| Public address before connecting | the ISP address |
| Public address while connected | **the VPN server's address**, agreed by `api.ipify.org`, `ifconfig.me` and `ipinfo.io` independently |
| Tunnel interface | `amn0`, address and MTU exactly as in the profile |
| Split tunnelling, excluded host | routed via the LAN gateway, outside the tunnel |
| Split tunnelling, ordinary host | routed via `amn0` |
| Server endpoint itself | excluded from the tunnel, as it must be to avoid a routing loop |
| DNS (after patch `0003`) | tunnel interface carries the configured resolvers; route to them goes through `amn0` |
| Graceful Disconnect | interface, 98 firewall rules and every added route removed; route metrics restored |

---

## The privilege gate

After installing with patch `0002`, connecting to the service's control socket as an
unrelated local user should be refused:

```bash
# as a user that is NOT in the amnvpn group
python3 - <<'PY'
import socket
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.settimeout(3)
s.connect("/tmp/local:AmneziaVpnIpcInterface")
s.sendall(b"\x00" * 8)
print("received:", s.recv(256)[:32])
PY
```

Expected: `ConnectionResetError` before any protocol exchange, and in the service log

```
IPC: rejecting unauthorized peer uid <n>
```

An authorised user gets a QtRemoteObjects handshake (a ~140-byte reply beginning with a
`QtRO` banner) instead. Before the patch, `nobody` got that handshake.

---

## Build sanity

```bash
file ~/.cache/demenzia/amnezia-client/build/client/AmneziaVPN      # -> ARM aarch64
/opt/AmneziaVPN/bin/amneziawg-go --version                         # -> ... for linux-arm64
```

Grep the build log for architecture-portability warnings — there should be none:

```bash
grep -iE "cast-align|pointer-to-int|int-to-pointer|narrowing|strict-aliasing" build.log
```

---

## Operational warning

**Do not kill the client process.** The kill switch (a set of `amnvpn.*` iptables chains)
and the split-tunnel routes are removed only by a graceful Disconnect. A forced kill leaves
the rules in place, blocking everything that is not the now-nonexistent tunnel — the machine
appears to lose its internet connection while the LAN still works.

Recovery:

```bash
sudo ./scripts/firewall-cleanup.sh
```

A graceful disconnect was measured to restore the machine exactly, including route metrics.
