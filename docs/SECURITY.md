# Security review

Before running a VPN client that installs a root daemon, it is worth knowing what that
daemon does. This is what an audit of AmneziaVPN 5.0.1.5 found, what was fixed here, and
what deliberately was not.

Two independent passes were made: one over the build infrastructure (Conan recipes, CMake,
download pinning) and one over the application and service source. Findings were verified
by reading the code paths end to end, and the two critical ones were additionally
**confirmed by measurement on a running install**.

---

## Bottom line

**No backdoor was found.** No hardcoded credentials, no obfuscated blobs, no hidden
kill-switches, no covert exfiltration of keys or configurations. Specifically checked and
clean:

- TLS certificate validation is never weakened anywhere in the tree.
- No `eval`, `Function()`, `Qt.createQmlObject`, `WebView` or `XMLHttpRequest` in the QML.
- No embedded private or public keys, no long encoded blobs, no magic unlock values.
- No crash-reporting or analytics SDK exists in the source.
- Passwords, private keys and passphrases are never written to logs.
- Randomness uses OpenSSL `RAND_bytes` (return value checked) and
  `QRandomGenerator::system()`.

What *was* found is weak privilege-boundary design and one ordering bug — upstream defects,
not malice. Two were serious enough to fix here.

---

## Fixed: local privilege escalation to root (patch `0002`)

**Severity: critical. Affects every Linux install of this version, not only ARM64.**

The privileged service exposes a QtRemoteObjects control interface over a unix socket. Two
facts combine badly:

1. The socket is created with `QLocalServer::WorldAccessOption` — mode `0666` — at
   `service/server/localserver.cpp`, `ipc/ipcserver.cpp` and
   `client/daemon/daemonlocalserver.cpp`.
2. **Nothing checks who connects.** A search for `SO_PEERCRED`, `getpeereid`,
   `struct ucred` or `getsockopt` across `ipc/`, `service/` and `client/daemon/` returns
   nothing at all.

Every slot on that interface is therefore callable by any local uid. Among them is a
"start this permitted process" call whose argument allow-list for OpenVPN accepts any
non-empty `--config` path, and an OpenVPN configuration can load an arbitrary shared
library via `plugin` — which is not gated by `script-security`. The service runs as root
with no `User=` in its unit file. The result is arbitrary code execution as root by any
local user, with no prompt and no user interaction.

The second daemon socket is worse in one respect: `/var/run/amneziavpn` was created mode
`0777` with no sticky bit, and the daemon unlinks and recreates its socket on startup. Any
local user could unlink it, bind their own socket in its place, and capture the VPN private
key the next time the client connected.

**Measured before the fix**, on a real install: an unprivileged account (`nobody`) connected
to the root service's socket and received a full QtRemoteObjects protocol handshake.

### What the patch does

Adds `src/ipc/peerauth.h`, a gate that reads the peer's uid with `SO_PEERCRED` and admits
only `root` and members of a dedicated group (`amnvpn` by default), applied at all three
accept sites. It fails closed: anything unexpected is a rejection. The daemon directory is
tightened from `0777` to `0755`, and — unlike upstream — the permissions are enforced even
when the directory already exists, so a directory left behind by an older install does not
stay world-writable forever.

Authorisation is by **group database membership**, not by the caller's supplementary
groups, so adding a user to the group takes effect without logging out.

**Measured after the fix:**

```
user in the amnvpn group  ->  full QtRemoteObjects handshake
user 'nobody'             ->  connection reset before any protocol exchange
user 'nobody' unlink      ->  Permission denied
```

and the service logs `IPC: rejecting unauthorized peer uid 65534`.

---

## Fixed: DNS leaked outside the tunnel (patch `0003`)

**Severity: moderate. Affects every Linux install.**

While all other traffic went through the tunnel, DNS queries kept going to the LAN
resolver. The cause is an ordering bug rather than a missing feature:

`RouterLinux::flushDns()` runs `systemctl restart systemd-resolved`. It is called from
`VpnConnection::onConnectionStateChanged` on `Connected` — that is, **after** the daemon has
already configured the tunnel's DNS over D-Bus with `SetLinkDNS`. Restarting the service
discards all per-link DNS configuration, including the configuration set moments earlier.

Visible directly in the service log:

```
DnsUtilsLinux : Adding DNS resolver 1.1.1.1 via amn0
Restarting systemd-resolved.service          <- the setting is lost here
DnsUtilsLinux : Error received from the DBus service
```

Calling `SetLinkDNS` by hand on the same interface worked perfectly, which confirms the
mechanism is sound and the client was simply undoing its own work.

The patch replaces the restart with `resolvectl flush-caches`, which flushes the cache — the
stated intent — without destroying configuration. After it, a connected tunnel shows the
configured resolvers on the tunnel interface, and the route to them goes through the tunnel.

---

## Not fixed, and why

These are real weaknesses, but fixing them changes application behaviour in ways a port
should not decide unilaterally. Know about them.

### Imported OpenVPN configurations are warned about, never filtered

`ImportController` scans an imported OpenVPN config for dangerous directives and builds a
warning string — but it never rejects or strips anything, and the UI shows the warning as
ordinary text next to a normal continue button. The list also **omits `plugin`**, which
loads an arbitrary shared library as root and, unlike `up`/`down`, does not require
`script-security`. Worse, on Linux the client itself appends `script-security 2` plus its
own `up`/`down` scripts, so script execution is enabled regardless of what the imported
file asked for.

**Do not import `.ovpn` files or `vpn://` links from untrusted sources.** This does not
affect AmneziaWG.

### SSH host keys are never verified

`client/core/utils/selfhosted/sshClient.cpp` calls `ssh_connect()` and goes straight to
authentication. There is no `ssh_session_is_known_server()`, no `known_hosts` handling
anywhere in the repository — and libssh leaves that entirely to the application. An active
attacker on the path to your server captures the root password or private key on the first
setup connection, and can then serve back a configuration of their choosing.

Provision servers from a trusted network.

### Settings are not encrypted at all on Linux

`SecureQSettings::encryptionRequired()` returns `false` unconditionally on Linux, with the
comment "QtKeyChain failing on Linux". Everything the class stores — including self-hosted
server SSH usernames and passwords, and all VPN keys — is written in cleartext to
`~/.config/AmneziaVPN.ORG/AmneziaVPN.conf`. File permissions (`0600`) are the only
protection. The class name promises something the Linux build does not deliver.

This is why `tools/build-backup.py` drops SSH credentials by default when migrating a
profile from Windows, where they *are* encrypted.

### Startup telemetry

The client contacts `gw.amnezia.org` on every launch with a persistent `installation_uuid`
plus OS, application version, language and distribution. There is no setting to disable it,
and the UUID deliberately survives a settings reset. The request body is encrypted, and the
transport is plain HTTP.

In a from-source build this is inert: the gateway public key is injected from CI secrets
and is empty locally, so the API subsystem fails closed. That is also why a locally built
client logs `loadPublicKeyFromPem ... unsupported` and `Gateway request failed, error code:
1105` at startup — both are expected and harmless here.

### Updater

The in-app updater downloads a `.run` installer and executes it with **no signature or hash
verification**. Irrelevant for this port — a locally built client cannot update itself, and
the base URL comes from a gateway that is not configured — but do not re-enable it.

---

## Supply chain

`patches/0001` addresses the one supply-chain concern worth acting on: upstream's
`cmake/recipes_bootstrap.cmake` unconditionally registers `artifactory.amnezia.org` as a
Conan remote (a silent mutation of the user's global Conan configuration, re-applied on
every reconfigure), and `conan install` then runs with `--build=missing` and no remote
restriction. A vendor-built binary can therefore replace a component you meant to compile.

Everything else is properly pinned. For the Linux ARM64 dependency graph, every source
archive is fetched at a `sha256`-pinned URL, the Go toolchain is `sha256`-pinned, Go modules
are covered by `go.sum` inside those pinned archives, and submodules are pinned by commit.
Two `.dat` routing-data files are prebuilt rather than built from source, but are
`sha256`-pinned.

Four Conan recipes clone from a **mutable ref** (a branch or a tag, with no commit hash):
`openvpnadapter`, `openvpn-pt-android`, `awg-android` and `hev-socks5-tunnel`. None of them
is in the Linux dependency graph, so they do not affect this build — but they are worth
knowing about if you build for Apple or Android platforms.

---

## Reporting upstream

The two patched defects are upstream bugs affecting all Linux users and neither can be
worked around by configuration. If you use this port, please consider reporting them at
<https://github.com/amnezia-vpn/amnezia-client/issues> — or check whether they are already
fixed in a newer release before applying `0002` and `0003`.

Minimal suggested fixes, in upstream terms:

1. Replace `WorldAccessOption` with an explicit peer-uid check on accept, and move the
   socket out of `/tmp` into a root-owned directory. Constrain the OpenVPN `--config`
   argument to paths under the application's own configuration directory.
2. Call `resolvectl flush-caches` instead of restarting `systemd-resolved`, or move the
   flush before DNS configuration.
