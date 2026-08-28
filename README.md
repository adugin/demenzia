# demenzia — AmneziaVPN for Linux ARM64

Build the [AmneziaVPN](https://amnezia.org/) desktop client from source for **64-bit ARM
Linux**, for which upstream publishes no binaries, plus the patches, tests and tooling that
were needed to make it correct and safe to run there.

Everything here was produced and verified on an **NVIDIA DGX Spark** (GB10 Grace-Blackwell,
DGX OS 7.2.3 / Ubuntu 24.04.4, kernel `6.17.0-1031-nvidia`, aarch64). Nothing is specific to
that machine except where explicitly noted — any Ubuntu 24.04 arm64 system should work.

> **Status:** AmneziaVPN **5.0.1.5** builds, installs and runs natively on aarch64.
> AmneziaWG **version 2** and **3.1** are verified end-to-end with real handshakes and
> traffic, not merely "present in the code". See [docs/TESTING.md](docs/TESTING.md).

---

## Why this exists

Upstream ships Linux binaries for `x86_64` only. ARM64 exists solely in the Android builds.
That is a packaging gap, not a portability problem: **the application source needed no
changes at all** to compile for aarch64 — no alignment, `char` signedness or pointer-size
warnings were produced by the compiler.

What did need work was everything around the build:

1. Obtaining Qt 6.10.1 for `linux_arm64` **with a verifiable chain of trust** when the
   official download host is unreachable — see [docs/QT-BOOTSTRAP.md](docs/QT-BOOTSTRAP.md).
2. Stopping the build from silently substituting vendor-built binaries for locally
   compiled ones — patch `0001`.
3. Fixing two real defects found while auditing and testing the result — patches `0002`
   (local root escalation) and `0003` (DNS leak). Both are upstream bugs that affect **all**
   Linux users, not only ARM64.

---

## What is in here

| Path | Contents |
|---|---|
| [`patches/`](patches/) | Three patches against upstream `5.0.1.5`, with rationale in [docs/PATCHES.md](docs/PATCHES.md) |
| [`src/ipc/peerauth.h`](src/ipc/peerauth.h) | New source file introduced by patch `0002` (also embedded in the patch) |
| [`scripts/`](scripts/) | Qt bootstrap with integrity verification, build/install, emergency firewall cleanup |
| [`tests/`](tests/) | End-to-end AmneziaWG v2 / v3.1 tunnel tests in isolated network namespaces |
| [`tools/`](tools/) | Migrating an existing profile from the Windows client to Linux |
| [`docs/`](docs/) | Build guide, security audit, test results, migration guide, source references |

This repository does **not** vendor the AmneziaVPN source. It fetches upstream at a pinned
tag and applies the patches. See [Fork or patches?](#fork-or-patches) below.

---

## Quick start

Requires Ubuntu 24.04 arm64 (or similar), ~6 GB of disk and a working `git`, `python3`,
`cmake` ≥ 3.25 and GCC 13.

```bash
git clone https://github.com/adugin/demenzia.git
cd demenzia

# 1. system build dependencies
sudo ./scripts/install-deps.sh

# 2. Qt 6.10.1 for linux_arm64, every archive checked against digests
#    published by download.qt.io and fetched out of band
./scripts/fetch-qt.sh

# 3. fetch upstream at the pinned tag, apply patches, compile
./scripts/build.sh

# 4. install to /opt/AmneziaVPN, register the systemd service and desktop entry
sudo ./scripts/install.sh
```

Then launch **AmneziaVPN** from the applications menu, or `AmneziaVPN` from a terminal.

Full detail, including how to build a different upstream tag, is in
[docs/BUILD.md](docs/BUILD.md).

---

## The three patches

Each is small, self-contained and independently justified. Read
[docs/PATCHES.md](docs/PATCHES.md) for the full reasoning and
[docs/SECURITY.md](docs/SECURITY.md) for how `0002` and `0003` were found.

### `0001` — do not substitute vendor binaries for a local build

`cmake/recipes_bootstrap.cmake` unconditionally adds `artifactory.amnezia.org` as a Conan
remote, and `conan install` then runs with `--build=missing` and no remote restriction. A
prebuilt binary from the vendor can therefore silently replace a component you intended to
compile yourself. Removing that line leaves `conancenter` as the only remote, and every
Amnezia component is built from its own `sha256`-pinned source.

### `0002` — close a local privilege escalation to root

**This is a genuine vulnerability in upstream and affects every Linux install, not just
ARM64.** The privileged service creates its QtRemoteObjects control socket with
`QLocalServer::WorldAccessOption` (mode `0666`) and performs **no check on who connects** —
there is no `SO_PEERCRED` anywhere in `ipc/`, `service/` or `client/daemon/`. Any local user
could therefore ask the root service to run OpenVPN with an arbitrary `--config`, and an
OpenVPN configuration can load an arbitrary shared library. Separately,
`/var/run/amneziavpn` was created mode `0777`, letting any local user unlink the daemon
socket and bind their own in its place to harvest the VPN private key.

The patch adds an `SO_PEERCRED` gate at all three accept sites, admitting only `root` and
members of a dedicated `amnvpn` group, and tightens the directory to `0755` — enforcing it
even when the directory already exists, which upstream skipped.

### `0003` — stop DNS from leaking out of the tunnel

`RouterLinux::flushDns()` runs `systemctl restart systemd-resolved`, and it is called
*after* the daemon has configured the tunnel's DNS over D-Bus. The restart discards that
configuration, so DNS queries keep going to the LAN resolver while all other traffic is
tunnelled. Replaced with `resolvectl flush-caches`, which achieves the stated intent without
destroying the configuration.

> These findings are worth reporting upstream; none can be fixed by configuration.
> See [docs/SECURITY.md](docs/SECURITY.md#reporting-upstream).

---

## Fork or patches?

This repository is a **build and verification kit**, not a fork. That keeps it small and
keeps the documentation and tests in the foreground.

If you intend to develop the client itself — rather than just build it — a real fork of
[`amnezia-vpn/amnezia-client`](https://github.com/amnezia-vpn/amnezia-client) is the better
home for the code, because it gives you upstream history, one-click upstream sync and the
ability to open pull requests upstream. The two work well together: keep code changes as
commits in the fork, and keep this kit for the ARM64 bootstrap, tests and docs.

[docs/FORKING.md](docs/FORKING.md) explains exactly how to set that up, including how to
turn the three patches into a clean branch of commits.

---

## Security note

Read [docs/SECURITY.md](docs/SECURITY.md) before running this as your VPN client. Two
upstream weaknesses are documented there and are **not** patched, because fixing them
changes application behaviour:

- Imported OpenVPN configurations are only *warned* about, never filtered, and the warning
  list omits `plugin`. Do not import `.ovpn` files or `vpn://` links from untrusted sources.
- **SSH host keys are never verified** in the "configure your own server" flow.

Also note that on Linux `SecureQSettings` does not encrypt at all — `encryptionRequired()`
returns `false` unconditionally there — so anything the client stores, including server SSH
credentials, sits in cleartext in `~/.config/AmneziaVPN.ORG/AmneziaVPN.conf`.

---

## Licence

**GPL-3.0-or-later**, the same licence as the upstream AmneziaVPN client, because the
patches and `src/ipc/peerauth.h` are derivative works of it. The full text is in
[LICENSE](LICENSE).

Upstream AmneziaVPN is © Amnezia VPN and contributors. This repository is an independent,
unaffiliated port effort. See [docs/SOURCES.md](docs/SOURCES.md) for every upstream project
and artefact used, with links and pinned versions.
