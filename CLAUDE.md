# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repository is

A **patch and build kit**, not an application. The code that actually gets compiled —
[amnezia-vpn/amnezia-client](https://github.com/amnezia-vpn/amnezia-client) — is **not in this
repository and never should be**. `scripts/build.sh` clones it at a pinned tag into
`DEMENZIA_WORK` (default `~/.cache/demenzia`), applies `patches/*.patch`, and builds there.
Nothing is ever written inside the repo by the scripts.

Consequences worth internalising before changing anything:

- To read the code a patch modifies, look in `$DEMENZIA_WORK/amnezia-client`, not here.
- `AMNEZIA_TAG` in `scripts/common.sh` is the coupling point for the whole project. The patches
  are written against exactly that tag; changing it will eventually break them.
- Everything runs on **aarch64 Linux**. It cannot be built or tested on x86 or Windows — only the
  syntax/patch/secret checks run anywhere.

## Commands

```bash
sudo ./scripts/install-deps.sh    # Ubuntu 24.04 arm64 system packages
./scripts/fetch-qt.sh             # Qt 6.10.1 arm64, each archive verified against an
                                  #   out-of-band digest (see docs/QT-BOOTSTRAP.md)
./scripts/build.sh                # clone upstream at the pinned tag, patch, compile
./scripts/build.sh 5.0.2.0        # ...a different tag (patches may need rebasing)
sudo ./scripts/install.sh         # install to /opt/AmneziaVPN, enable the systemd service
```

Every setting is an environment variable read by `scripts/common.sh`: `AMNEZIA_TAG`,
`AMNEZIA_REPO`, `QT_VERSION`, `CONAN_VERSION`, `DEMENZIA_WORK`, `AMNEZIA_IPC_GROUP`,
`INSTALL_PREFIX`.

### Tests

Requires root (creates network namespaces and TUN devices) and an installed `amneziawg-go`:

```bash
sudo ./tests/awg-e2e.py --profile both    # AmneziaWG v2 and v3.1
sudo ./tests/awg-e2e.py --profile v2      # a single profile
sudo ./tests/awg-e2e.py --binary /path/to/amneziawg-go
```

### Checks that CI also runs

```bash
for f in scripts/*.sh; do bash -n "$f"; done
shellcheck -e SC1091 scripts/*.sh
python3 -m py_compile tools/*.py tests/*.py

# every patch must apply to a clean checkout of the pinned tag
git clone --branch 5.0.1.5 --depth 1 \
    https://github.com/amnezia-vpn/amnezia-client.git /tmp/patchcheck
cd /tmp/patchcheck && for p in "$OLDPWD"/patches/*.patch; do git apply --check "$p"; done
```

### Recovery

```bash
sudo ./scripts/firewall-cleanup.sh
```

The client's kill switch (`amnvpn.*` iptables chains) and split-tunnel routes are removed only by
a graceful Disconnect. Killing the process leaves the machine with no internet until this runs.
Relevant whenever a test or debugging session touches a live tunnel.

## Architecture

### `scripts/common.sh` is the contract

Sourced (never executed) by every other script. It sets `set -euo pipefail`, defines all tunables
as `: "${VAR:=default}"`, derives `SRC_DIR` / `QT_ROOT` / `STAGE_DIR` / `REPO_ROOT`, and provides
`info` / `step` / `warn` / `die`. It also resolves the *invoking* user's home when running under
sudo, because `install.sh` needs the build that `build.sh` produced in the user's home rather than
root's. New scripts should source it rather than re-deriving paths.

### The three patches are not interchangeable

`docs/PATCHES.md` and `docs/SECURITY.md` carry the full reasoning; the short version:

| | |
|---|---|
| `0001` | Build-integrity policy. Droppable if you *want* vendor prebuilt binaries. |
| `0002` | **Security fix.** Upstream's root service accepts commands from any local uid. Skipping it produces a build with a local root escalation. |
| `0003` | Bug fix: the client restarted `systemd-resolved` after configuring the tunnel's DNS, discarding it and leaking DNS. |

`build.sh` **hard-fails** when a patch does not apply, rather than continuing without it. Preserve
that behaviour — the failure mode it prevents is silently shipping a vulnerable build.

### Duplication invariant

`src/ipc/peerauth.h` is a standalone copy of the file `patches/0002` adds. The two must stay
identical; `docs/PATCHES.md` documents regenerating the patch from a checkout. Verify with:

```bash
sed -n '/^+++ b\/ipc\/peerauth.h/,/^diff --git/p' patches/0002-ipc-peer-authentication.patch \
  | grep '^+' | grep -v '^+++' | sed 's/^+//' | diff - src/ipc/peerauth.h
```

### CI cannot build, so local verification is the real gate

`.github/workflows/checks.yml` runs on x86 runners and only checks shell/Python syntax, that every
patch still applies to the pinned tag, and secret hygiene. A change that compiles is *not*
established by green CI — run `./scripts/build.sh` and the end-to-end test on an ARM64 machine and
report what was observed.

### Migration tooling is a separate pipeline

`tools/` moves a profile from the Windows client to Linux and is independent of the build:
`extract-windows-config.ps1` (Windows, reads the registry and Credential Manager read-only) →
`build-backup.py` (+ `qvariant.py`) → `settings-writer.cpp`. `docs/MIGRATION.md` explains the two
encoding traps — QSettings' `@ByteArray(...)`/`@Variant(...)` UTF-16 wrapping, and the fact that
the encrypted and plain values use different QDataStream versions.

## Repository conventions

**Everything in English**, including code comments and commit messages. CI fails on any non-Latin
character in a tracked file.

**`.temp/` is git-ignored and contains live private material** — VPN configs with real keys, and
personal notes. Never `git add -f` anything from it. CI fails if a tracked path starts with
`.temp/`, and separately if a 43-character base64 string (the shape of a Curve25519 key) appears
outside `scripts/qt-sha1.txt`.

**Claims are tied to evidence.** The docs state how something was checked and what was observed;
where a claim is unverified they say so. When adding to them, keep that — it is the main reason
they are worth reading. A new patch needs a section in `docs/PATCHES.md` covering what upstream
does, why it is a problem, what changes, and how the effect was verified.

**Branches:** `main` (reviewed, buildable), `dev` (integration), feature branches off `dev`.

## Licence

GPL-3.0-or-later, matching upstream, because the patches and `src/ipc/peerauth.h` are derivative
works of the client. Contributions carry the same licence.
