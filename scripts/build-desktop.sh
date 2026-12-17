#!/bin/bash
# Local ARM64 build or x86-64 offscreen QA. Installation is still ARM64 only.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID != 0 && $(uname -m) =~ ^(aarch64|x86_64)$ ]]
/usr/bin/python3 -IB -c 'import sys, yaml, paramiko, jsonschema, cryptography, PIL; assert sys.version_info[:2] == (3, 12)'
bash scripts/build-python.sh router
bash scripts/build-python.sh qtlib
bash scripts/check-desktop.sh
