"""Check build cache trust boundaries without fetching resources."""

import hashlib
import runpy
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

BUILD_UI = Path(__file__).resolve().parents[2] / "scripts/build-ui.py"
DATA = b"fixture"
SHA = hashlib.sha256(DATA).hexdigest()


@pytest.fixture
def fetch(tmp_path, monkeypatch):
    loader = runpy.run_path(str(BUILD_UI))["fetch"]
    monkeypatch.setitem(loader.__globals__, "ASSETS", tmp_path)
    return loader


def test_bad_cached_asset_is_not_used_or_overwritten(fetch, tmp_path):
    target = tmp_path / "asset.svg"
    target.write_bytes(b"bad")
    with patch("urllib.request.urlopen") as request, pytest.raises(ValueError, match="checksum"):
        fetch(target.name, "https://example.org/asset", SHA)
    request.assert_not_called()
    assert target.read_bytes() == b"bad"


def test_insecure_source_rejected_before_open(fetch):
    with patch("urllib.request.urlopen") as request, pytest.raises(ValueError, match="HTTPS"):
        fetch("asset.svg", "file:///example.svg", SHA)
    request.assert_not_called()


@pytest.mark.parametrize("redirect", [True, False])
def test_untrusted_download_never_enters_cache(fetch, tmp_path, redirect):
    reply = MagicMock()
    reply.geturl.return_value = "http://example.org/asset" if redirect else "https://example.org/asset"
    reply.read.return_value = DATA if redirect else b"bad"
    with patch("urllib.request.urlopen") as request:
        request.return_value.__enter__.return_value = reply
        with pytest.raises(ValueError, match="redirect|checksum"):
            fetch("asset.svg", "https://example.org/asset", SHA)
    assert not (tmp_path / "asset.svg").exists()
