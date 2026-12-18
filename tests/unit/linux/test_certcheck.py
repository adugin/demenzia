"""The certificate checker drops privileges before parsing peer input."""

from unittest.mock import patch

import pytest

from profiles import PROFILES


@pytest.mark.parametrize("uid", [0, 1000])
def test_certcheck_permissions(uid):
    with patch("profiles.os.geteuid", return_value=uid), patch("profiles.subprocess.run") as run:
        run.return_value.returncode = 0
        PROFILES["kuz"].validate_cert("fixture", "server")
    options = run.call_args.kwargs
    assert options["cwd"] == "/"
    assert options["user"] == options["group"] == ("demenzia" if uid == 0 else None)
    assert options["extra_groups"] == ([] if uid == 0 else None)
    assert options["input"] == b"fixture"
