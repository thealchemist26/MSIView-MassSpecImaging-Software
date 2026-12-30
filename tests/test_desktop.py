"""Checks for the downloadable app: messages, menus, the update bar, and the text for the release page."""
import io
import json
import sys
import tkinter as tk
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "packaging")]
import msiview
import msiview_desktop as desktop
import release_notes


@pytest.fixture
def app():
    try:
        app = msiview.MSIVisualizerTkinter()
    except tk.TclError as error:
        pytest.skip(f"no display: {error}")
    yield app
    app.root.destroy()


@pytest.mark.parametrize("tag, expected", [
    ("v1.5", None), ("v1.5.0", None), ("v1.4", None), ("v1.10", "v1.10"), ("v2.0", "v2.0"), ("nightly", None)])
def test_newer_version(tag, expected):
    def github(request, timeout):
        return io.BytesIO(json.dumps({"tag_name": tag}).encode())
    assert desktop.newer_version("1.5", github) == expected


def test_no_connection_is_not_an_error():
    def offline(request, timeout):
        raise OSError("no connection")
    assert desktop.newer_version("1.5", offline) is None


def test_update_bar_and_small_screen(app):
    app.root.after(100, lambda: desktop.check_for_update(app, "1.5", lambda current: "v9.0"))
    app.root.after(1500, app.root.quit)
    app.root.mainloop()
    assert app.update_bar.winfo_ismapped()
    assert app.root.winfo_width() <= app.root.winfo_screenwidth()
    assert app.root.winfo_height() <= app.root.winfo_screenheight()


def test_a_missing_ibd_file_is_explained(app, tmp_path, monkeypatch):
    errors = []
    monkeypatch.setattr(msiview.messagebox, "showerror", lambda title, text: errors.append(text))
    (tmp_path / "alone.imzml").write_bytes(Path(desktop.sample_file()).read_bytes())
    app.open_file(str(tmp_path / "alone.imzml"))
    assert len(errors) == 1 and ".ibd file is missing" in errors[0]
    assert not app.progress_bar.winfo_ismapped()
    app.open_file("")  # Cancelling the file window does nothing
    assert len(errors) == 1


def test_readme_describes_this_version():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"v{msiview.__version__}" in readme.splitlines()[0]
    assert len(release_notes.changes(readme, msiview.__version__)) > 50
