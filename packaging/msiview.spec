# Packs MSIView with Python into one folder. Run from the repository folder:
#   pyinstaller packaging/msiview.spec
from pathlib import Path

root = Path(SPECPATH).parent

a = Analysis(
    [str(root / "msiview.py")],
    pathex=[str(root)],
    datas=[(str(root / "examples" / "sample_fingermark.zip"), "examples"), (str(root / "packaging" / "icon.png"), "packaging"),
           (str(root / "LICENSE"), ".")],
    hiddenimports=["PIL._tkinter_finder"],
    excludes=["pytest", "IPython", "PyQt5", "PyQt6", "PySide6"],
)
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="MSIView", console=False, upx=False,
          icon=str(root / "packaging" / "icon.ico"))
COLLECT(exe, a.binaries, a.datas, name="MSIView", upx=False)
