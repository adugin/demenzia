"""Uninstalled read-only desktop preview, optionally with a local Tk package."""
from pathlib import Path
import sys

if not sys.flags.isolated:
    raise SystemExit("Use python3 -I scripts/preview.py")
root = Path(__file__).resolve().parents[1]
tk = root / "build/desktop/usr/lib" / f"python{sys.version_info.major}.{sys.version_info.minor}"
if tk.is_dir():
    sys.path.extend([str(tk), str(tk / "lib-dynload")])
sys.path.insert(0, str(root / "src"))
import gui

if __name__ == "__main__":
    gui.show(preview=True)
