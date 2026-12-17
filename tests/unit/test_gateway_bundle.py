"""Portable tests for the source bundle, also runnable from a Windows checkout."""

import io
from pathlib import Path
import tarfile

import pytest

import gateway_bundle


def test_gateway_from_checkout_omits_machine_and_client_files():
    root = Path(__file__).resolve().parents[2]
    with tarfile.open(fileobj=io.BytesIO(gateway_bundle.bundle(root))) as archive:
        paths = set(archive.getnames())
        assert len(paths) == len(archive.getmembers())
        assert {"server/ubuntu/bootstrap.sh", "scripts/compile.sh", "server/ubuntu/upgrade.py"} <= paths
        for member in archive:
            assert member.isfile()
            assert member.name == "LICENSE" or member.name.startswith(
                ("scripts/", "shared/", "server/ubuntu/")
            )
            assert not set(member.name.split("/")) & {"", ".", "..", "build", ".env"}
            assert member.name == "LICENSE" or Path(member.name).suffix in {
                ".c",
                ".cnf",
                ".h",
                ".py",
                ".service",
                ".sh",
            }


@pytest.mark.parametrize("problem", ["missing", "directory"])
def test_gateway_rejects_incomplete_source_tree(tmp_path, problem):
    for path in gateway_bundle.FILES:
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.touch()
    entry = tmp_path / "shared/native/transport.c"
    entry.unlink()
    if problem == "directory":
        entry.mkdir()
    with pytest.raises(ValueError, match="transport[.]c"):
        gateway_bundle.bundle(tmp_path)
