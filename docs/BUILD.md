# Building AmneziaVPN for Linux ARM64

## Requirements

- Ubuntu 24.04 (or a derivative) on `aarch64`
- ~6 GB free disk: ~1.6 GB Qt, ~2.6 GB Conan cache, ~1 GB build tree
- Several GB of RAM free during the build; parallelism is bounded by memory, not cores
- Network access to GitHub, a Qt mirror, `go.dev` and Conan Center

Everything is written under `~/.cache/demenzia` by default. Nothing is written inside the
repository. Override with `DEMENZIA_WORK`.

## Steps

```bash
sudo ./scripts/install-deps.sh   # system packages
./scripts/fetch-qt.sh            # Qt 6.10.1 arm64, every archive verified
./scripts/build.sh               # fetch upstream, patch, compile
sudo ./scripts/install.sh        # install to /opt/AmneziaVPN, enable the service
```

The first build takes a while: with the vendor's prebuilt-binary remote removed by patch
`0001`, Conan compiles OpenSSL, libssh, `amneziawg-go`, `tun2socks`, the Xray bindings,
OpenVPN and a long tail of build tools (`bison`, `m4`, `flex`, `meson`, ...) from source.
Subsequent builds reuse the Conan cache and take minutes.

## Configuration

All settings are environment variables read by `scripts/common.sh`:

| Variable | Default | Meaning |
|---|---|---|
| `AMNEZIA_TAG` | `5.0.1.5` | Upstream release to build |
| `QT_VERSION` | `6.10.1` | Qt version (must match what the tag expects) |
| `CONAN_VERSION` | `2.28.0` | Conan version upstream pins |
| `DEMENZIA_WORK` | `~/.cache/demenzia` | Where sources, Qt and build output live |
| `AMNEZIA_IPC_GROUP` | `amnvpn` | Group allowed to talk to the privileged service |
| `INSTALL_PREFIX` | `/opt/AmneziaVPN` | Install location |

```bash
AMNEZIA_TAG=5.0.2.0 ./scripts/build.sh          # or: ./scripts/build.sh 5.0.2.0
DEMENZIA_WORK=/data/amnezia ./scripts/build.sh
```

## What gets built

| Binary | Purpose |
|---|---|
| `client/AmneziaVPN` | Qt Quick GUI, runs as the desktop user |
| `service/server/AmneziaVPN-service` | Privileged daemon; Xray is statically linked in, hence its size |
| `service/server/amneziawg-go` | Userspace AmneziaWG — no kernel module needed |
| `service/server/openvpn`, `tun2socks` | Other protocols |

Install output is self-contained: Qt libraries, QML modules, plugins and translations are
bundled into `/opt/AmneziaVPN`, so the build-time Qt is not needed at runtime.

## Notes and pitfalls

**The application source needs no changes.** All 42 compiler warnings are pre-existing
upstream style issues, identical on any platform. No architecture-portability warnings
(alignment, `char` signedness, pointer size) are produced at all.

**ICU placement after extracting Qt.** The ICU shared libraries land at the Qt prefix root,
but `libQt6Core` has `RUNPATH=$ORIGIN` and looks for them beside itself. `fetch-qt.sh`
moves them into `lib/`; if you extract Qt by hand you must do the same or Qt will not start.

**Do not skip patch `0002`.** Without it the privileged service accepts commands from any
local user. `build.sh` refuses to continue if a patch fails to apply rather than silently
producing a vulnerable build.

**Group membership.** `install.sh` creates the `amnvpn` group and adds the invoking user.
The peer check resolves membership from the group database, so no logout is needed.

## Verifying the result

```bash
sudo ./tests/awg-e2e.py --profile both
```

See [TESTING.md](TESTING.md). To confirm the privilege gate is active, connect to the
service socket as an unrelated user — it should be reset immediately, and the service
should log `IPC: rejecting unauthorized peer uid ...`.

## Uninstalling

```bash
sudo systemctl disable --now AmneziaVPN
sudo rm -f /etc/systemd/system/AmneziaVPN.service /usr/local/bin/AmneziaVPN \
           /usr/share/applications/AmneziaVPN.desktop /usr/share/pixmaps/AmneziaVPN.png
sudo systemctl daemon-reload
sudo chmod -R u+w /opt/AmneziaVPN && sudo rm -rf /opt/AmneziaVPN
sudo groupdel amnvpn          # optional
rm -rf ~/.cache/demenzia ~/.config/AmneziaVPN.ORG   # sources and settings
```
