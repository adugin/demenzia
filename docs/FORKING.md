# Working with a fork instead of patches

This repository ships **patches** rather than a copy of the AmneziaVPN source. That keeps it
small, keeps the documentation and tests in the foreground, and makes every change reviewable
in one place.

For sustained development on the client itself, a real fork of
[`amnezia-vpn/amnezia-client`](https://github.com/amnezia-vpn/amnezia-client) is the better
home for the code. The two are complementary, not alternatives.

## Which to use

| | Patches (this repo) | Fork of amnezia-client |
|---|---|---|
| Repository size | a few hundred KB | full history and submodules |
| Reviewing changes | `patches/*.patch`, self-contained | `git diff upstream/dev` |
| Following upstream | rebase patches when they stop applying | `git fetch upstream` + rebase or merge; GitHub's "Sync fork" button |
| Sending fixes upstream | copy the change into a fork first | open a pull request directly |
| Building | one extra `git apply` step | `cmake` straight from the tree |
| GPL-3.0 distribution | patches alone are fine | the whole modified source ships with it, which is the cleanest form |

Rule of thumb: **patches to reproduce a build, a fork to develop the client.** If you plan
to report the two security fixes upstream — and they are worth reporting — you will need a
fork anyway, because pull requests come from forks.

## Setting up a fork

```bash
# 1. Fork on GitHub (button on the upstream page), or with the gh CLI:
gh repo fork amnezia-vpn/amnezia-client --clone=false

# 2. Clone your fork and add upstream as a second remote
git clone https://github.com/<you>/amnezia-client.git
cd amnezia-client
git remote add upstream https://github.com/amnezia-vpn/amnezia-client.git
git fetch upstream --tags
git submodule update --init --recursive --depth 1
```

## Turning the patches into a branch of commits

Branch from the tag the patches were written against, then apply each one as its own commit
so the history explains itself:

```bash
git checkout -b arm64-linux 5.0.1.5

for p in /path/to/demenzia/patches/*.patch; do
    git apply "$p"
    git add -A
    git commit -m "$(basename "$p" .patch | cut -d- -f2- | tr '-' ' ')"
done

git push -u origin arm64-linux
```

Better still, commit them individually with real messages, because each addresses a
different concern — build integrity, a privilege-boundary bug, and a DNS ordering bug. Only
the last two are candidates for an upstream pull request; `0001` is a local policy choice.

## Building from the fork

`scripts/build.sh` clones upstream at a pinned tag. To build your fork instead:

```bash
AMNEZIA_REPO=https://github.com/<you>/amnezia-client.git \
AMNEZIA_TAG=arm64-linux \
./scripts/build.sh
```

The patch step then reports "already applied" for every patch, because the commits already
contain them, and continues.

Alternatively point `DEMENZIA_WORK` at a directory whose `amnezia-client` is a checkout you
manage yourself; `build.sh` reuses an existing clone rather than re-cloning.

## Keeping up with upstream

```bash
git fetch upstream --tags
git rebase upstream/dev arm64-linux     # or: git rebase 5.0.2.0 arm64-linux
```

If a rebase conflicts, the corresponding patch in this repository needs updating too — see
[PATCHES.md](PATCHES.md#working-on-the-patches) for regenerating it from a checkout.

## A note on repository naming

A GitHub repository can only *be* a fork if it was created through the fork mechanism; you
cannot convert an existing standalone repository into one afterwards. You can, however,
rename a fork freely — so a fork of `amnezia-client` can be called anything you like while
keeping the upstream relationship, the sync button and the ability to open pull requests
upstream.

If you want that relationship for a repository that already exists as a standalone one, the
only route is to delete it and fork afresh, then rename. Whether that is worth it depends on
whether you intend to send changes upstream.
