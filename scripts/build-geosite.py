"""Build the local GeoSite catalog from a pinned community release, without root."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys
import urllib.request

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "clients/ubuntu"), str(ROOT / "shared/linux")]
import policy

VERSION = "20261216140025"
URL = "https://github.com/v2fly/domain-list-community/releases/download/" + VERSION + "/dlc.dat_plain.yml"
SHA = "2122b434977bb1fd0235b7d4d17057128a1e8a45cf80c74c21e82f4cd0672a54"


def build(source, output):
    if not source.exists():
        source.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(URL, timeout=60) as response:
            raw = response.read(16000000)
    else:
        raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("Контрольная сумма GeoSite не совпала")
    if not source.exists():
        source.write_bytes(raw)
    if hasattr(yaml, "CSafeLoader"):
        obj = yaml.load(raw, Loader=yaml.CSafeLoader)
    else:
        obj = yaml.safe_load(raw)
    groups = {}
    for group in obj["lists"]:
        name = group["name"]
        if (not policy.GEO.fullmatch(name) or name in groups or
                len(group["rules"]) != group["length"]):
            raise ValueError("Некорректная группа GeoSite")
        policy.Matcher(["geosite:" + name], {name: group["rules"]})
        groups[name] = group["rules"]
    data = json.dumps({"version": VERSION, "groups": groups}, separators=(",", ":")).encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(".tmp")
    temp.write_bytes(gzip.compress(data, mtime=0))
    temp.replace(output)
    print("GeoSite", VERSION, len(groups), "groups", sum(map(len, groups.values())), "rules")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=ROOT / "build/filters/geosite.yml")
    parser.add_argument("--output", type=Path, default=ROOT / "build/desktop/geosite.json.gz")
    args = parser.parse_args()
    build(args.source, args.output)
