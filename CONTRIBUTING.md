# Contributing

Contributions are welcome, particularly from anyone building this on other ARM64 hardware
or distributions.

## What fits here

- Support for other ARM64 distributions, or newer upstream tags
- Fixes to the build scripts, the Qt bootstrap or the tests
- Additional verification: more protocols, more platforms, better evidence
- Corrections to the security review — including "this finding is wrong, and here is why"

## What belongs upstream instead

Changes to the client's own behaviour — UI, protocols, features — belong in
[`amnezia-vpn/amnezia-client`](https://github.com/amnezia-vpn/amnezia-client). The patches
here exist only because a build on this platform is otherwise broken or unsafe; each one
should be small, justified, and ideally temporary. See [docs/FORKING.md](docs/FORKING.md).

## Ground rules

**Everything in English** — documentation, code comments, commit messages.

**No secrets, ever.** No server addresses, keys, credentials, personal LAN topology or
site lists in code, docs, examples or commit history. Examples use placeholders. The
`.temp/` directory is git-ignored for local scratch work; do not force-add anything from it.

**Claims are backed by evidence.** If you state that something works, say how it was
checked and what was observed. If a claim is unverified, say so plainly. The existing docs
follow this and it is the main reason they are useful.

**Patches stay minimal and explained.** A patch needs a section in
[docs/PATCHES.md](docs/PATCHES.md) covering what upstream does, why it is a problem, what
the patch changes, and how the effect was verified.

## Practical notes

Before opening a pull request:

```bash
bash -n scripts/*.sh                       # shell syntax
python3 -m py_compile tools/*.py tests/*.py

# every patch must still apply to a clean checkout of the pinned tag
git clone --branch 5.0.1.5 --depth 1 \
    https://github.com/amnezia-vpn/amnezia-client.git /tmp/patchcheck
cd /tmp/patchcheck && for p in /path/to/demenzia/patches/*.patch; do
    git apply --check "$p" && echo "ok $(basename "$p")"
done
```

If a change affects the built client, run `sudo ./tests/awg-e2e.py --profile both` and put
the result in the pull request.

## Branches

- `main` — reviewed, buildable
- `develop` — integration branch for work in progress
- feature branches off `develop`, named `feature/...` or `fix/...`

## Licence

By contributing you agree that your work is licensed under **GPL-3.0-or-later**, matching
upstream AmneziaVPN.
