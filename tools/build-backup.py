#!/usr/bin/env python3
"""Assemble an AmneziaVPN backup-format file from a Windows extraction.

Takes the output of tools/extract-windows-config.ps1 and produces the JSON that
SecureQSettings::restoreAppConfig understands -- a flat object of
{"Conf/<key>": value, "Servers/<key>": value} -- which tools/settings-writer
then writes into the Linux client's settings.

By default the SSH management credentials stored alongside each server are
dropped. On Linux SecureQSettings does not encrypt at all
(encryptionRequired() returns false unconditionally there), so a server password
carried across would sit in cleartext in ~/.config. Connecting does not need it;
only managing the server from the app does. Pass --keep-credentials if you
accept that trade-off.

Usage:
    ./build-backup.py --input  /path/to/extraction \\
                      --output backup.json \\
                      [--server "My Server"] [--all-servers] [--keep-credentials]
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qvariant import load as load_qvariant  # noqa: E402

# Fields that exist only so the app can manage the server over SSH.
CREDENTIAL_FIELDS = ("userName", "password", "privateKey", "port")


def as_bool(value):
    return str(value).strip().lower() == "true"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", required=True,
                    help="directory produced by extract-windows-config.ps1")
    ap.add_argument("--output", required=True, help="backup JSON to write")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--server", help='keep only the server with this description, '
                                        'e.g. "My Server"')
    group.add_argument("--all-servers", action="store_true",
                       help="keep every server (the default if --server is not given)")
    ap.add_argument("--keep-credentials", action="store_true",
                    help="carry SSH user/password across (stored in cleartext on Linux)")
    args = ap.parse_args()

    src = args.input
    servers_raw = load_qvariant(os.path.join(src, "serverslist.qvariant"))
    servers = json.loads(servers_raw)

    def optional(name):
        path = os.path.join(src, name)
        return load_qvariant(path) if os.path.exists(path) else {}

    except_sites = optional("ExceptSites.qvariant")
    forward_sites = optional("ForwardSites.qvariant")

    with open(os.path.join(src, "conf.json"), encoding="utf-8-sig") as fh:
        conf = json.load(fh)

    # ------------------------------------------------------------- server list
    kept = []
    for server in servers:
        description = server.get("description")
        if args.server and description != args.server:
            print(f"  skipped {description!r} ({server.get('hostName')})")
            continue
        entry = server if args.keep_credentials else {
            k: v for k, v in server.items() if k not in CREDENTIAL_FIELDS
        }
        kept.append(entry)
        containers = [c.get("container") for c in entry.get("containers", [])]
        print(f"  kept    {description!r} ({server.get('hostName')}) "
              f"default={entry.get('defaultContainer')} containers={containers}")

    if not kept:
        sys.exit("no servers selected -- check --server against the descriptions above")
    if args.server and len(kept) != 1:
        sys.exit(f"expected exactly one server named {args.server!r}, got {len(kept)}")

    # The index must point inside the list that is actually being written.
    default_index = 0
    if not args.server:
        try:
            default_index = int(conf.get("defaultServerIndex", 0))
        except (TypeError, ValueError):
            default_index = 0
        default_index = min(default_index, len(kept) - 1)

    backup = {
        "Servers/serversList": json.dumps(kept, indent=4),
        "Servers/defaultServerIndex": default_index,

        # Split tunnelling. routeMode 0 = everything through the VPN,
        # 1 = only the forward list, 2 = everything except the exception list.
        "Conf/routeMode": int(conf["routeMode"]),
        "Conf/appsRouteMode": int(conf["appsRouteMode"]),
        "Conf/sitesSplitTunnelingEnabled": as_bool(conf["sitesSplitTunnelingEnabled"]),
        "Conf/appsSplitTunnelingEnabled": as_bool(conf["appsSplitTunnelingEnabled"]),
        "Conf/ExceptSites": except_sites,
        "Conf/ForwardSites": forward_sites,

        # The embedded native config refers to these as $PRIMARY_DNS/$SECONDARY_DNS.
        "Conf/primaryDns": conf["primaryDns"],
        "Conf/secondaryDns": conf["secondaryDns"],
        "Conf/useAmneziaDns": as_bool(conf["useAmneziaDns"]),
    }

    with open(args.output, "w", encoding="utf-8") as fh:
        json.dump(backup, fh, ensure_ascii=False, indent=2)
    os.chmod(args.output, 0o600)

    print()
    print(f"  servers      : {len(kept)}")
    print(f"  ExceptSites  : {len(except_sites)} entries")
    print(f"  ForwardSites : {len(forward_sites)} entries")
    print(f"  routeMode    : {backup['Conf/routeMode']}")
    print(f"  credentials  : {'kept' if args.keep_credentials else 'dropped'}")
    print(f"\nwrote {args.output} (mode 0600 -- it contains private keys)")


if __name__ == "__main__":
    main()
