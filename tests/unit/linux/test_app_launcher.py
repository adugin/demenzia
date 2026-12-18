"""Check imports in a new interpreter, just as the systemd user scope does."""

from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("layout", ["checkout", "installed"])
def test_isolated_app_launcher_imports(layout, tmp_path):
    launcher = ROOT / "clients/ubuntu/applications.py"
    shared = ROOT / "shared/linux"
    if layout == "installed":
        target = tmp_path / "opt/demenzia"
        target.mkdir(parents=True)
        launcher = Path(shutil.copy(launcher, target))
        for name in ("network.py", "profiles.py"):
            shutil.copy(shared / name, target)
        shared = target

    (tmp_path / "network.py").write_text("raise RuntimeError('unexpected working-directory import')")
    probe = """
from pathlib import Path
import runpy, sys
runpy.run_path(sys.argv[1])
for name in ("network", "profiles"):
    print(Path(sys.modules[name].__file__).resolve())
"""
    result = subprocess.run(
        ["/usr/bin/python3", "-IB", "-c", probe, launcher],
        cwd=tmp_path,
        env={"PYTHONPATH": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [str(shared / name) for name in ("network.py", "profiles.py")]
