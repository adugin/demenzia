"""Validate packaging and policy generation without any service or network I/O."""
import ast
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
for folder in ("clients/ubuntu", "server/ubuntu", "shared/linux", "scripts", "checks"):
    for file in (root / folder).glob("*.py"):
        ast.parse(file.read_bytes(), filename=str(file))
sys.path.insert(0, str(root / "shared/linux"))
from profiles import PROFILES, GUEST_CHANNELS, guest_name, public_ip
from network import gateway_rules, guard_rules, server_rules

assert len({p.port for p in PROFILES.values()}) == len(PROFILES)
assert len({p.client for p in PROFILES.values()}) == len(PROFILES)
assert tuple(PROFILES) == ("kuz", "magma", "p1024", "x768")
assert [(p.port, p.group) for p in PROFILES.values() if p.group != "-"] == [
    (46403, "SecP384r1MLKEM1024"), (46401, "X25519MLKEM768")]
assert "экспериментальный" in PROFILES["x768"].title
assert all(p.slot != 2 for p in PROFILES.values())
assert {p.suite for p in PROFILES.values() if p.group == "-"} == {
    "GOST2012-KUZNYECHIK-KUZNYECHIKOMAC", "GOST2012-MAGMA-MAGMAOMAC"}
for bad in ("", "localhost", "::1", "10.0.0.42", "127.0.0.1", "224.0.0.1",
            "169.254.169.254", "1.1.1.1\nflush ruleset"):
    try:
        public_ip(bad)
    except ValueError:
        continue
    raise AssertionError(bad)

for p in PROFILES.values():
    out = guard_rules("9.9.9.9", p.port, "1.1.1.1")
    assert out.count("policy drop") == 2
    assert "meta nfproto ipv6 drop" in out
    assert f"ip daddr 9.9.9.9 tcp dport {p.port} accept" in out
    assert "meta mark" in out and "established" not in out
    assert out.index("ip daddr 1.1.1.1") < out.index("53, 853") < out.index('oifname "dmzvpn0" accept')
    incoming = server_rules(p, "eth0")
    assert 'oifname "eth0" ip saddr' in incoming and 'iifname "eth0" oifname' in incoming
    assert f"ip saddr {p.client} masquerade" in incoming
    assert "169.254.0.0/16" in incoming and "ct state established,related" in incoming
    assert (root / "shared/native" / Path(p.env["OPENSSL_CONF"]).name).is_file()

gateway = gateway_rules()
assert "*" not in gateway and "dmzs2\"" not in gateway
for channel in GUEST_CHANNELS:
    guest = PROFILES["kuz"].guest(channel)
    assert guest.slot == 4 and guest.link == channel
    assert guest.port == 46400 + channel and guest.port not in {p.port for p in PROFILES.values()}
    assert f'iifname "dmzs{channel}" ip saddr {guest.client} accept' in gateway
    assert f'oifname "dmzs{channel}" ip daddr {guest.client} ct state' in gateway
    rules = server_rules(guest, "eth0")
    assert f'create table inet demenzia_s{channel}\n' in rules
    assert f'iifname "dmzs{channel}" oifname "eth0" ip saddr {guest.client} masquerade' in rules
for invalid in (None, False, 4, 15, 32, 16.0, "16", "../kuz"):
    try:
        guest_name(invalid)
    except ValueError:
        continue
    raise AssertionError("Unsafe guest registration")

for unit in root.glob("*/ubuntu/*.service"):
    assert "[Install]" not in unit.read_text()
for name in ("build", "compile", "bootstrap", "install"):
    folder = "server/ubuntu" if name == "bootstrap" else "scripts"
    script = (root / folder / (name + ".sh")).read_text()
    assert not any(word in script for word in ("systemctl start", "systemctl enable",
                                               "/dev/net/tun", "nft -f", "ip route"))
print("Offline checks passed")
