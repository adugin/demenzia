"""Profile, trust boundary and generated firewall invariants. No I/O with services."""

from pathlib import Path

import pytest

from network import gateway_rules, guard_rules, server_rules
from profiles import GUEST_CHANNELS, PROFILES, guest_name, public_ip

ROOT = Path(__file__).resolve().parents[3]


def test_registry():
    assert len({p.port for p in PROFILES.values()}) == len(PROFILES)
    assert len({p.client for p in PROFILES.values()}) == len(PROFILES)
    assert tuple(PROFILES) == ("kuz", "magma", "p1024", "x768")
    assert [(p.port, p.group) for p in PROFILES.values() if p.group != "-"] == [
        (46403, "SecP384r1MLKEM1024"),
        (46401, "X25519MLKEM768"),
    ]
    assert "экспериментальный" in PROFILES["x768"].title
    assert all(p.slot != 2 for p in PROFILES.values())
    assert {p.suite for p in PROFILES.values() if p.group == "-"} == {
        "GOST2012-KUZNYECHIK-KUZNYECHIKOMAC",
        "GOST2012-MAGMA-MAGMAOMAC",
    }


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "localhost",
        "::1",
        "10.0.0.42",
        "127.0.0.1",
        "224.0.0.1",
        "169.254.169.254",
        "1.1.1.1\nflush ruleset",
    ],
)
def test_reject_unsafe_endpoint(bad):
    with pytest.raises(ValueError):
        public_ip(bad)


@pytest.mark.parametrize("p", PROFILES.values(), ids=PROFILES.keys())
def test_profile_network(p):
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
    assert (ROOT / "shared/native" / Path(p.env["OPENSSL_CONF"]).name).is_file()


@pytest.mark.parametrize("channel", GUEST_CHANNELS)
def test_guest_network(channel):
    gateway = gateway_rules()
    assert "*" not in gateway and 'dmzs2"' not in gateway
    guest = PROFILES["kuz"].guest(channel)
    assert guest.slot == 4 and guest.link == channel
    assert guest.port == 46400 + channel and guest.port not in {p.port for p in PROFILES.values()}
    assert f'iifname "dmzs{channel}" ip saddr {guest.client} accept' in gateway
    assert f'oifname "dmzs{channel}" ip daddr {guest.client} ct state' in gateway
    rules = server_rules(guest, "eth0")
    assert f"create table inet demenzia_s{channel}\n" in rules
    assert f'iifname "dmzs{channel}" oifname "eth0" ip saddr {guest.client} masquerade' in rules


@pytest.mark.parametrize("invalid", [None, False, 4, 15, 32, 16.0, "16", "../kuz"])
def test_reject_unsafe_guest(invalid):
    with pytest.raises(ValueError):
        guest_name(invalid)


def test_destination_nat_uses_a_portable_output_priority():
    def rules(rule):
        return guard_rules(
            "9.9.9.9", 46404, "1.1.1.1", policy={"mode": "exclude", "rules": [rule]}, wan="eth0"
        )

    assert "restore_ip { type nat hook output priority -100;" in rules("*.example.org")
    assert "restore_ip" not in rules("8.8.8.8")


def test_install_keeps_tunnels_inactive():
    units = list(ROOT.glob("*/ubuntu/*.service"))
    assert units
    for unit in units:
        assert "[Install]" not in unit.read_text(encoding="utf-8")
    for name in (
        "scripts/build.sh",
        "scripts/compile.sh",
        "scripts/install.sh",
        "server/ubuntu/bootstrap.sh",
    ):
        script = (ROOT / name).read_text(encoding="utf-8")
        assert not any(
            word in script
            for word in ("systemctl start", "systemctl enable", "/dev/net/tun", "nft -f", "ip route")
        )
