# Security policy

## Where to report

**Vulnerabilities in the AmneziaVPN client itself** belong upstream, at
<https://github.com/amnezia-vpn/amnezia-client>. This repository only patches and builds it;
a flaw in the client affects every platform, not just ARM64.

**Problems with this port** — the patches, build scripts, tests or migration tooling — can
be reported as an issue here. If a report would itself expose a user's keys or
infrastructure, open an issue asking for a private channel first and leave the details out.

## What is already known

[`docs/SECURITY.md`](../docs/SECURITY.md) documents an audit of AmneziaVPN 5.0.1.5,
including:

- two upstream defects fixed here by patches `0002` (local privilege escalation to root)
  and `0003` (DNS leaking outside the tunnel);
- three weaknesses deliberately **not** patched, because fixing them changes application
  behaviour: unfiltered OpenVPN config import, unverified SSH host keys, and settings stored
  in cleartext on Linux.

Please read it before reporting — a finding may already be there, with the reasoning for
why it was or was not acted on.

## Scope

In scope: anything in this repository that could weaken a user's security when they follow
its instructions — a patch that does not do what it claims, a script that widens
permissions, a test that reports success without testing anything, documentation that gives
unsafe advice.

Out of scope: the security of the upstream client's design; the security of a VPN server you
operate; the two known-unfixed items above, unless you have new information about them.

## Handling secrets

This repository must never contain server addresses, keys, credentials or personal network
topology. If you find any in the tree or in the commit history, treat it as a security
report and say so — do not open a public issue quoting the value.
