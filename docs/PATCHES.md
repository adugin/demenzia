# Patches

Three patches against upstream `5.0.1.5` (`7d4f3e0f`). All three apply cleanly to a fresh
clone of that tag. None of them touches VPN protocol logic.

`scripts/build.sh` applies them, detects the already-applied case, and **refuses to
continue** if one fails rather than silently producing a build without it.

| Patch | Kind | Files touched |
|---|---|---|
| [`0001-no-prebuilt-binary-remote.patch`](../patches/0001-no-prebuilt-binary-remote.patch) | Build integrity | `cmake/recipes_bootstrap.cmake` |
| [`0002-ipc-peer-authentication.patch`](../patches/0002-ipc-peer-authentication.patch) | Security fix | `ipc/peerauth.h` (new), `ipc/ipcserver.cpp`, `service/server/localserver.cpp`, `client/daemon/daemonlocalserver.cpp` |
| [`0003-dns-flush-not-restart.patch`](../patches/0003-dns-flush-not-restart.patch) | Bug fix | `service/server/router_linux.cpp` |

---

## 0001 — do not substitute vendor binaries for a local build

**What upstream does.** `cmake/recipes_bootstrap.cmake` ends with an unconditional

```cmake
conan remote add amnezia "https://artifactory.amnezia.org/.../client-prebuilts" --force
```

This mutates the user's *global* Conan configuration, silently, at configure time, and is
re-applied on every reconfigure. `cmake/conan_provider.cmake` then runs `conan install`
with `--build=missing` and **no `-r` restriction**, so Conan will happily fetch a matching
prebuilt binary package from that remote instead of building the recipe.

**Why it matters.** Removing the remote is the difference between "we built this from
pinned source" and "we built whatever had no binary available". In practice the vendor bakes
binaries only for x86_64, so an ARM64 build compiles almost everything anyway — but that is
luck, not policy.

**What the patch does.** Comments out the `remote add`. `conancenter` remains the only
remote; every Amnezia component is then built from its own `sha256`-pinned source archive.
`build.sh` warns if a remote named `amnezia` is configured anyway.

**If you want the opposite**, drop this patch — nothing else depends on it.

---

## 0002 — authenticate IPC peers

**Severity: critical.** Full analysis in [SECURITY.md](SECURITY.md#fixed-local-privilege-escalation-to-root-patch-0002).

In short: three unix sockets belonging to the root service are created world-writable
(`QLocalServer::WorldAccessOption`, mode `0666`) and **no code anywhere checks who
connects**. Any local user can drive the root daemon, including asking it to launch OpenVPN
with an arbitrary configuration — which can load an arbitrary shared library as root.

The patch adds `ipc/peerauth.h`:

```cpp
inline bool peerAuthorized(QLocalSocket *socket);   // SO_PEERCRED; root or group members
inline void rejectPeer(QLocalSocket *socket);       // abort + deleteLater
```

and calls it at each of the three accept sites before the connection is handed to
QtRemoteObjects. It fails closed. It also lowers `/var/run/amneziavpn` from `0777` to
`0755`, and applies that even when the directory already exists — upstream sets permissions
only at creation, so a directory left by an older install stayed world-writable forever.

**Group.** `AMNEZIA_IPC_GROUP` in `ipc/peerauth.h` defaults to `amnvpn`, created by
`scripts/install.sh`, which also adds the installing user. Membership is resolved from the
group database rather than the caller's supplementary groups, so it takes effect
immediately without logging out. To grant another user access:

```bash
sudo usermod -aG amnvpn someone
```

**Non-Linux platforms** fall through to `return true`, so the patch is a no-op there.

The standalone copy at [`src/ipc/peerauth.h`](../src/ipc/peerauth.h) is provided for
reading and reuse; it is identical to the file the patch adds.

---

## 0003 — flush the DNS cache instead of restarting the resolver

**Severity: moderate.** Full analysis in [SECURITY.md](SECURITY.md#fixed-dns-leaked-outside-the-tunnel-patch-0003).

`RouterLinux::flushDns()` runs `systemctl restart systemd-resolved`, and it is called
*after* the daemon has configured the tunnel's DNS with `SetLinkDNS` over D-Bus. The restart
discards every per-link DNS setting, so DNS keeps going to the LAN resolver while all other
traffic is tunnelled — a leak, and a behaviour difference from the Windows client.

The patch calls `resolvectl flush-caches` instead: the cache is flushed, the configuration
survives.

`resolvectl` ships with `systemd-resolved` itself, so it is present wherever the branch it
replaces would have run. The `nscd` branch is untouched.

---

## Working on the patches

To edit a patch, apply it to a checkout, change the code, and regenerate:

```bash
cd ~/.cache/demenzia/amnezia-client
# ... edit ...
git add -N ipc/peerauth.h        # so new files appear in the diff
git diff ipc/peerauth.h ipc/ipcserver.cpp service/server/localserver.cpp \
         client/daemon/daemonlocalserver.cpp \
    > /path/to/demenzia/patches/0002-ipc-peer-authentication.patch
```

Then check it still applies to a clean tree:

```bash
git clone --branch 5.0.1.5 --depth 1 \
    https://github.com/amnezia-vpn/amnezia-client.git /tmp/check
cd /tmp/check && for p in /path/to/demenzia/patches/*.patch; do
    git apply --check "$p" && echo "ok $(basename "$p")"
done
```

If you would rather work with commits than patches — the better option for sustained
development — see [FORKING.md](FORKING.md).
