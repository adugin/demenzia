"""Read-only desktop preview from an uninstalled source checkout."""

from pathlib import Path
import sys

if not sys.flags.isolated:
    raise SystemExit("Use python3 -I scripts/preview.py")
root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "clients/ubuntu"), str(root / "shared/linux")]
import gui

if __name__ == "__main__":
    gui.show(preview=True)
