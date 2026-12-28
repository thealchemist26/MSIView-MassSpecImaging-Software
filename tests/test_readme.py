"""Checks that the README's example images are shown as images, not as code."""
import re
from pathlib import Path

README = Path(__file__).resolve().parent.parent / "README.md"


def test_images_are_outside_code_blocks():
    in_code, shown = False, 0
    for number, line in enumerate(README.read_text(encoding="utf-8").splitlines(), 1):
        if re.match(r"\s*```", line):
            # A fence with a language can only open a block, so one inside a block is an error.
            assert not (in_code and line.strip() != "```"), f"line {number}: the block above is not closed"
            in_code = not in_code
        elif "```" in line:
            raise AssertionError(f"line {number}: a code block must start on its own line")
        elif line.lstrip().startswith("!["):
            assert not in_code, f"line {number}: this image is inside a code block"
            shown += 1
    assert not in_code
    assert shown >= 8


def test_local_links_exist():
    links = re.findall(r"\]\((?!http|#)([^)\s]+)\)", README.read_text(encoding="utf-8"))
    assert "docs/msiview-demo.gif" in links
    assert [link for link in links if not (README.parent / link).exists()] == []
