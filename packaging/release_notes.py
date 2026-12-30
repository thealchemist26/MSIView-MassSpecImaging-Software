"""Prints the text for the release page: how to install, then the README's list of changes for this version."""
import re
import sys
from pathlib import Path

NOTES = """**This is a beta version.** Check important results before you rely on them.

- **`{app}-Setup.exe`** is the one to download for Windows. Python and an administrator password are not needed.
- `{app}-portable.zip` is for computers where you cannot install software. Unzip it, then open `{app}.exe`.

Windows may warn you, because the app is not signed yet. [What to do about the warning]({page}#windows-warning)

"""


def changes(readme, version):
    match = re.search(rf"^#+[^\n]*What's new in v{re.escape(version)}\s*\n(.*?)(?=^#+[^\n]*What('s| was) new in|^#+[^\n]*Version history)",
                      readme, re.S | re.M)
    if not match:
        raise SystemExit(f"The README has no \"What's new in v{version}\" section")
    return match[1].strip()


if __name__ == "__main__":
    app, version, repository = sys.argv[1:]
    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(NOTES.format(app=app, page=f"https://github.com/{repository}") + "## What's new\n\n" + changes(readme, version))
