# Sources

Every upstream project and artefact this port depends on, with links and the exact
versions that were used. Nothing here is vendored: the build scripts fetch each item at
the pinned version and verify it where a digest is available.

---

## The client itself

| | |
|---|---|
| Project | [amnezia-vpn/amnezia-client](https://github.com/amnezia-vpn/amnezia-client) |
| Release built | **5.0.1.5**, commit `7d4f3e0f5090b74903609179653d1f669d2ad08a` |
| Tag | <https://github.com/amnezia-vpn/amnezia-client/releases/tag/5.0.1.5> |
| Licence | GPL-3.0-or-later |
| Homepage | <https://amnezia.org/> · docs: <https://docs.amnezia.org/> |

Upstream release assets for 5.0.1.5 cover `linux_x64`, `macos_x64`, Windows and Android
(arm64-v8a, armeabi-v7a, x86, x86_64). **There is no Linux ARM64 asset**, which is the
reason this repository exists.

### Git submodules (pinned by commit in the upstream tree)

| Submodule | Upstream | Commit at tag 5.0.1.5 |
|---|---|---|
| `client/3rd/qtkeychain` | [frankosterfeld/qtkeychain](https://github.com/frankosterfeld/qtkeychain) | `7460df6a978669290de5b56c2d98b199b61c3f88` |
| `client/3rd/SortFilterProxyModel` | [mitchcurtis/SortFilterProxyModel](https://github.com/mitchcurtis/SortFilterProxyModel) | `f2881493e42bd7b7d5b7abe804dad084dd610b71` |
| `client/3rd/amneziawg-apple` | [amnezia-vpn/amneziawg-apple](https://github.com/amnezia-vpn/amneziawg-apple) | `bdaf0b337b85c815e1dc462505455155b6cdfe79` |
| `client/3rd/qtgamepad` | [amnezia-vpn/qtgamepad](https://github.com/amnezia-vpn/qtgamepad) | `f72b3e0c6229d1622b6bc7f6a5ec5ccff83460eb` |

---

## Qt

| | |
|---|---|
| Version | **6.10.1**, the version upstream CI uses for this tag (`.github/workflows/deploy.yml`) |
| Target | `linux_arm64` / `linux_gcc_arm64`, packages built for Ubuntu 24.04 AARCH64 |
| Modules | base package (qtbase, qtdeclarative, qtsvg, qttools, qttranslations, qtwayland, ICU) plus `qtremoteobjects`, `qt5compat`, `qtshadertools` |
| Official host | <https://download.qt.io/online/qtsdkrepository/linux_arm64/desktop/> |
| Mirrors used | <https://ftp.fau.de/qtproject> · <https://mirrors.ocf.berkeley.edu/qt> |
| Licence | LGPL-3.0 / GPL-3.0 (open-source builds) — <https://www.qt.io/licensing/> |

Qt publishes official `linux_arm64` desktop builds, so no cross-compilation or
self-compiled Qt is involved. How integrity is established when the official host is
unreachable is described in [QT-BOOTSTRAP.md](QT-BOOTSTRAP.md).

The community installer [`aqtinstall`](https://github.com/miurahr/aqtinstall) is a
reasonable alternative when `download.qt.io` is reachable; `scripts/fetch-qt.sh` exists
because it is not always.

---

## Components the build compiles from source

These are declared in upstream's `conanfile.py` and built by local Conan recipes in
`recipes/`. Each recipe pins its source archive by `sha256`. Versions below are those
required at tag 5.0.1.5.

| Component | Upstream source | Version | Role on Linux |
|---|---|---|---|
| **amneziawg-go** | [amnezia-vpn/amneziawg-go](https://github.com/amnezia-vpn/amneziawg-go) | `3.1.20260814` | Userspace AmneziaWG implementation. **This is what makes AWG work without a kernel module.** |
| amnezia-xray-bindings | [amnezia-vpn/amnezia-xray-bindings](https://github.com/amnezia-vpn/amnezia-xray-bindings) | `1.3.0` | Xray/VLESS support, linked into the service |
| tun2socks | [xjasonlyu/tun2socks](https://github.com/xjasonlyu/tun2socks) | `2.6.0` | TUN-to-SOCKS bridge |
| OpenVPN | [OpenVPN/openvpn](https://github.com/OpenVPN/openvpn) | `2.7.0` | OpenVPN protocol |
| OpenSSL | [openssl/openssl](https://github.com/openssl/openssl) | `3.6.2` | Crypto for the above |
| libssh | [libssh.org](https://www.libssh.org/files/0.11/) | `0.11.3` | SSH to the user's own server for provisioning |
| libcap-ng | [stevegrubb/libcap-ng](https://github.com/stevegrubb/libcap-ng) | `0.9.2` | OpenVPN dependency |
| Go toolchain | [go.dev/dl](https://go.dev/dl/) | `1.26.0` (`linux-arm64`) | Build tool for the Go components |
| v2ray-rules-dat | [Loyalsoldier/v2ray-rules-dat](https://github.com/Loyalsoldier/v2ray-rules-dat) | `202603162227` | `geoip.dat` / `geosite.dat` routing data (prebuilt data files, `sha256`-pinned) |

Additional dependencies (`zlib`, `lz4`, `lzo`, `libnl`, `pkgconf`, `automake`, `libtool`)
come from [Conan Center](https://conan.io/center). On aarch64 most have no prebuilt
package and are compiled from source.

### Build tooling

| | |
|---|---|
| Conan | **2.28.0**, the version upstream CI pins — <https://conan.io/> |
| CMake | ≥ 3.25 (project requirement); 3.28 used |
| Compiler | GCC 13.3.0, `aarch64-unknown-linux-gnu` |
| Generator | Ninja |

---

## Protocol references

| | |
|---|---|
| AmneziaWG | <https://docs.amnezia.org/documentation/amnezia-wg/> |
| AmneziaWG kernel module (not used here) | [amnezia-vpn/amneziawg-linux-kernel-module](https://github.com/amnezia-vpn/amneziawg-linux-kernel-module) |
| WireGuard | <https://www.wireguard.com/protocol/> |

On Linux the client runs AmneziaWG **in userspace** via the `amneziawg-go` binary, which
the privileged service launches. No kernel module is required — see
`service/server/CMakeLists.txt`, which links `amnezia::awg-go` on every non-Windows target.
That matters on machines with vendor kernels where building an out-of-tree module is
impractical.

---

## Platform this was built and verified on

| | |
|---|---|
| Machine | NVIDIA DGX Spark (GB10 Grace-Blackwell) |
| OS | DGX OS 7.2.3, based on Ubuntu 24.04.4 LTS |
| Kernel | `6.17.0-1031-nvidia`, aarch64 |
| Compiler | GCC 13.3.0 |
| Desktop | GNOME on Xorg |

Nothing in the scripts is specific to this hardware. The only platform-dependent choice is
Qt's `Ubuntu_24_04-AARCH64` package flavour, which matches any Ubuntu 24.04 arm64 system.

---

## Attribution

AmneziaVPN is © Amnezia VPN and contributors, released under GPL-3.0. This repository is an
independent, unaffiliated effort and is not endorsed by the Amnezia project. The patches in
`patches/` and the new source file `src/ipc/peerauth.h` are derivative works of the client
and are therefore also GPL-3.0-or-later.
