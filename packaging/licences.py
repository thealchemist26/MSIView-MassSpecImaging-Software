"""Collects the licences of everything packed into the download, because most of them ask to be passed on."""
import sys
from importlib.metadata import distributions
from pathlib import Path

BUILD_ONLY = {"pip", "setuptools", "wheel", "pytest", "pluggy", "iniconfig", "pygments", "colorama", "altgraph",
              "pefile", "pywin32-ctypes", "pyinstaller-hooks-contrib"}


def collect():
    parts = ["This download includes the software listed below, under the licences that follow.\n"
             "It was packed with PyInstaller. Tcl/Tk is included under the licence at https://www.tcl-lang.org/software/tcltk/license.html"]
    for package in sorted(distributions(), key=lambda d: d.metadata["Name"].lower()):
        name = package.metadata["Name"]
        if name.lower() in BUILD_ONLY:
            continue
        texts = [Path(file.locate()).read_text(encoding="utf-8", errors="replace") for file in package.files or ()
                 if ".dist-info" in str(file) and any(word in file.name.lower() for word in ("licen", "copying", "notice"))]
        stated = package.metadata.get("License-Expression") or package.metadata.get("License") or ""
        parts.append("\n\n".join([f"{'=' * 80}\n{name} {package.version}\n{stated[:200]}", *texts]))
    python = Path(sys.base_prefix) / "LICENSE.txt"
    if python.exists():
        parts.append(f"{'=' * 80}\nPython {sys.version.split()[0]}\n\n{python.read_text(encoding='utf-8', errors='replace')}")
    return "\n\n".join(parts)


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(collect(), encoding="utf-8")
