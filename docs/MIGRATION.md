# Migrating a profile from the Windows client

Moving an existing AmneziaVPN profile — server, split-tunnelling mode and the list of sites
and subnets that bypass the VPN — from a Windows install to a Linux one, without touching
the running Windows client.

There is no export/import path that covers this: the app's "share" feature exports a single
server, and its backup file can only be restored through the GUI. The tools here read the
Windows client's storage directly, which is entirely read-only and safe to do while it runs.

> Everything below handles **your VPN private keys**. Use a trusted channel, and delete the
> intermediate files when you are done.

---

## How the Windows client stores its settings

Not in a file — in the registry, under `HKCU\Software\AmneziaVPN.ORG\AmneziaVPN`:

| Value | Encrypted? | Contents |
|---|---|---|
| `Servers\serversList` | **yes**, AES-256-CBC | every server, its containers and protocol parameters |
| `Servers\defaultServerIndex` | no | which server is selected |
| `Conf\ExceptSites` | **no** | sites and subnets that bypass the VPN |
| `Conf\ForwardSites` | **no** | sites routed *into* the VPN in the opposite mode |
| `Conf\routeMode` | no | `0` all through VPN · `1` only the forward list · `2` all except the exception list |
| `Conf\primaryDns`, `secondaryDns`, `useAmneziaDns` | no | DNS |

The encryption key and IV are in **Windows Credential Manager**, as the generic credentials
`settingsKeyTag` and `settingsIvTag` (32-byte key; the first 16 bytes of the stored IV are
used). `SecureQSettings::encryptedKeys` contains only `Servers/serversList`, which is why
the split-tunnelling lists are readable without any key at all.

Two encoding details that will cost you time if you meet them unprepared:

- QSettings stores non-native types in `REG_BINARY` as UTF-16LE **text** of the form
  `@ByteArray(<latin1 bytes>)` or `@Variant(<latin1 bytes>)`. Each code unit's low byte is
  the original byte.
- The two are serialised by **different QDataStream versions**. The encrypted value carries
  the `isNull` byte after the type id; the plain QSettings values do not.
  `tools/qvariant.py` detects which by trying both and checking that the stream is fully
  consumed.

---

## Procedure

### 1. On Windows — extract

```powershell
.\tools\extract-windows-config.ps1 -OutputDir C:\Temp\amnezia-export
```

Reads the registry and the credential store, decrypts the server list, and writes
`serverslist.qvariant`, `ExceptSites.qvariant`, `ForwardSites.qvariant` and `conf.json`.
Key material is never printed. The running client is not disturbed.

### 2. Copy to the Linux machine

```bash
scp -r C:/Temp/amnezia-export user@host:~/amnezia-export
chmod 700 ~/amnezia-export
```

### 3. Assemble a backup file

```bash
./tools/build-backup.py --input ~/amnezia-export --output ~/backup.json
```

Options:

- `--server "My Server"` — keep only that one server (matched on its description)
- `--all-servers` — keep every server (the default)
- `--keep-credentials` — carry the SSH user and password across

**SSH credentials are dropped by default and you should usually leave it that way.** On
Linux `SecureQSettings` does not encrypt at all, so a server password carried across would
sit in cleartext in `~/.config`. Connecting does not need it; only managing the server from
inside the app does.

### 4. Write it into the Linux client's settings

Build the small writer once. It uses Qt's own `QSettings`, so the on-disk encoding is
exactly what the client itself would produce — hand-crafting the INI escaping is not worth
attempting.

```bash
QT=~/.cache/demenzia/Qt/6.10.1/gcc_arm64
g++ -std=c++17 -fPIC tools/settings-writer.cpp -o settings-writer \
    -I$QT/include -I$QT/include/QtCore -L$QT/lib -lQt6Core -Wl,-rpath,$QT/lib
```

Then, **with the client closed** so it does not overwrite the file on exit:

```bash
pkill -x AmneziaVPN
cp ~/.config/AmneziaVPN.ORG/AmneziaVPN.conf ~/AmneziaVPN.conf.backup 2>/dev/null || true

./settings-writer ~/backup.json --dry-run     # review
./settings-writer ~/backup.json
```

If the previous settings referred to a server that no longer exists, remove the stale
pointer so the client falls back to the index (it self-heals anyway):

```bash
sed -i '/^defaultServerId=/d' ~/.config/AmneziaVPN.ORG/AmneziaVPN.conf
```

### 5. Check

Start the client. It should show the same server name, protocol line and split-tunnelling
state as the Windows client. Then verify with [TESTING.md](TESTING.md) — in particular that
your public address changes to the server's while connected.

### 6. Clean up

```bash
shred -u ~/amnezia-export/* ~/backup.json 2>/dev/null || rm -f ~/amnezia-export/* ~/backup.json
rmdir ~/amnezia-export
```

---

## Notes

**Only sites, not applications.** App-based split tunnelling on Windows keys on executable
paths, which do not carry across. `appsSplitTunnelingEnabled` is transferred, but the app
list is not.

**Hostname entries keep their resolved addresses.** `ExceptSites` maps each entry to the IP
it resolved to when it was added. The client installs routes from those stored addresses, so
exceptions keep working even before anything is re-resolved.

**Do not forget DNS.** Without patch `0003` the client silently fails to apply the tunnel's
DNS on Linux, so queries go to your LAN resolver while everything else is tunnelled. See
[SECURITY.md](SECURITY.md#fixed-dns-leaked-outside-the-tunnel-patch-0003).

**Going the other way**, or importing a single server, is much simpler: the client accepts a
server JSON object (anything containing `containers`), a native WireGuard/AmneziaWG `.conf`,
or a `vpn://` link on the command line:

```bash
AmneziaVPN --import "$(cat some-server.conf)"
```
