"""Tests for drawing, saving and comparing regions, run on the sample data and a small synthetic file."""
import json
import sys
import tkinter as tk
from pathlib import Path

import numpy as np
import pytest
from matplotlib.backend_bases import MouseEvent
from pyimzml.ImzMLWriter import ImzMLWriter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import msiview
import msiview_regions

SIZE = 12


@pytest.fixture
def errors(monkeypatch):
    found = []
    monkeypatch.setattr(msiview.messagebox, "showerror", lambda title, text: found.append(text))
    monkeypatch.setattr(msiview.messagebox, "showinfo", lambda *args: None)
    return found


@pytest.fixture
def path(tmp_path):
    """m/z 200 is only in the left half, 300 is the same everywhere, 400 is random, 500 is in one corner pixel."""
    rng = np.random.default_rng(3)
    path = tmp_path / "halves.imzML"
    with ImzMLWriter(str(path), mode="processed") as writer:
        for y in range(1, SIZE + 1):
            for x in range(1, SIZE + 1):
                peaks = {300.0: 50.0, 400.0: rng.uniform(1, 100)}
                if x <= SIZE // 2:
                    peaks[200.0] = 100.0
                if (x, y) == (SIZE, SIZE):
                    peaks[500.0] = 200.0
                mz = np.array(sorted(peaks))
                writer.addSpectrum(mz, np.array([peaks[m] for m in mz]), (x, y, 1))
    return str(path)


@pytest.fixture
def app(path, errors):
    try:
        app = msiview.MSIVisualizerTkinter()
    except tk.TclError as error:
        pytest.skip(f"no display: {error}")

    def report(kind, error, trace):
        errors.append(repr(error))
    app.root.report_callback_exception = report
    app.open_file(path)
    app.root.update()
    yield app
    app.root.update()
    app.root.destroy()
    assert not errors


def box(left, right, top, bottom):
    return [(left - 0.4, top - 0.4), (right + 0.4, top - 0.4), (right + 0.4, bottom + 0.4), (left - 0.4, bottom + 0.4)]


def drag(app, points):
    """Move the mouse over the ion image with the button held down."""
    axes = app.fig_msi.axes[0]
    names = ["button_press_event"] + ["motion_notify_event"] * (len(points) - 1) + ["button_release_event"]
    for name, point in zip(names, [*points, points[-1]]):
        x, y = axes.transData.transform(point)
        held = {"buttons": [1]} if name == "motion_notify_event" else {"button": 1}
        app.canvas_msi.callbacks.process(name, MouseEvent(name, app.canvas_msi, x, y, **held))
    app.root.update()


def covered(app, index=0):
    x, y = app.pixel_positions()
    mask = app.regions[index]["mask"]
    return set(zip(x[mask].tolist(), y[mask].tolist()))


def expected(left, right, top, bottom):
    return {(x, y) for x in range(left, right + 1) for y in range(top, bottom + 1)}


@pytest.mark.parametrize("shape, points", [
    ("rectangle", [(1.6, 2.6), (3, 4), (4.4, 6.4)]),
    ("freehand", [(1.6, 2.6), (4.4, 2.6), (4.4, 6.4), (1.6, 6.4), (1.6, 2.6)])])
def test_drawing_covers_the_pixels_inside(app, shape, points):
    app.on_draw_region(shape)
    drag(app, points)
    assert covered(app) == expected(2, 4, 3, 6)
    # The outline is on the visible picture, not only in the list
    assert any(line.get_color() == app.regions[0]["colour"] for line in app.fig_msi.axes[0].lines)
    shown = np.asarray(app.canvas_msi.buffer_rgba())[:, :, :3].reshape(-1, 3)
    red = np.array([int(app.regions[0]["colour"][i:i + 2], 16) for i in (1, 3, 5)])
    assert (np.abs(shown.astype(int) - red).max(axis=1) < 8).sum() > 50
    # Drawing stops after one region
    drag(app, points)
    assert len(app.regions) == 1


def test_drawing_on_a_rotated_image(app):
    app.on_rotation_change(90)
    corners = np.array(box(2, 4, 3, 6))
    x, y = msiview_regions.rotate_points(*corners.T, 90, app.image_centre())
    app.on_draw_region("freehand")
    drag(app, [*zip(x, y), (x[0], y[0])])
    assert covered(app) == expected(2, 4, 3, 6)


def test_changing_the_image_keeps_drawing_and_regions(app):
    app.add_region("Left", box(1, 6, 1, 12))
    app.on_draw_region("rectangle")
    app.set_current_mz(200.0)
    limits = app.fig_msi.axes[0].get_xlim()
    drag(app, [(6.6, 0.6), (8, 5), (12.4, 12.4)])
    assert [region["name"] for region in app.regions] == ["Left", "Region 1"]
    assert app.region_tree.set("0", "mean") == "100"
    assert app.region_tree.set("1", "mean") == "0"
    assert app.fig_msi.axes[0].get_xlim() == limits


def test_an_empty_shape_is_explained(app):
    app.finish_region([(2.1, 2.1), (2.3, 2.1), (2.3, 2.3)])
    assert app.regions == [] and "No pixels" in app.region_status_var.get()


def test_comparison_values(app):
    app.add_region("Left", box(1, 6, 1, 12))
    app.on_compare()
    table = app.comparison["table"]
    assert table.mz.tolist()[0] == pytest.approx(200, abs=0.001)
    assert sorted(table.mz) == pytest.approx([200, 300, 400, 500], abs=0.002)
    row = {round(r.mz): r for r in table.itertuples()}
    assert (row[200].brighter, row[200].mean_a, row[200].mean_b) == (100, 100, 0)
    assert np.isinf(row[200].ratio) and row[200].signal_b == 0
    assert (row[300].brighter, row[300].ratio) == (50, 1)
    assert 35 < row[400].brighter < 65
    assert row[500].brighter == pytest.approx(50 - 50 / 72)
    assert app.compare_tree.set(app.compare_tree.get_children()[0], "ratio") == "only in A"
    # Averages of m/z 400 against the raw spectra
    left = [app.parser.getspectrum(i)[1][-1] for i, (x, y, _) in enumerate(app.parser.coordinates) if x <= 6]
    assert row[400].mean_a == pytest.approx(np.mean(left), rel=1e-5)


def test_an_ion_in_a_small_region_is_found(app, monkeypatch):
    """The ion is 1 of 144 pixels, and the peak limit is lower than the number of peaks."""
    app.add_region("Corner", box(12, 12, 12, 12))
    find = app.find_peaks_in_pixels
    monkeypatch.setattr(app, "find_peaks_in_pixels", lambda pixels, weights: find(pixels, weights, max_peaks=3))
    app.on_compare()
    assert 500 in app.comparison["table"].mz.round().tolist()


def test_shared_pixels_are_left_out(app):
    app.add_region("A", box(1, 6, 1, 12))
    app.add_region("B", box(5, 12, 1, 12))
    app.region_b.set("B")
    app.on_compare()
    assert app.comparison["sizes"] == (48, 72)
    assert "24 pixels in both" in app.compare_status_var.get()


def test_comparison_follows_settings(app):
    app.add_region("Left", box(1, 6, 1, 12))
    app.on_compare()
    app.normalize.set(True)
    app.on_norm_change()
    assert app.comparison is None and not app.compare_tree.get_children()
    app.on_compare()
    row = {round(r.mz): r for r in app.comparison["table"].itertuples()}
    left = [app.parser.getspectrum(i)[1] for i, (x, y, _) in enumerate(app.parser.coordinates) if x <= 6]
    assert row[200].mean_a == pytest.approx(np.mean([100 / s.sum() for s in left]), rel=1e-5)
    app.on_delete_region()
    assert app.comparison is None and app.region_a.get() == ""


def test_save_and_load(app, path, tmp_path, monkeypatch):
    saved = tmp_path / "regions.json"
    monkeypatch.setattr(msiview_regions.filedialog, "asksaveasfilename", lambda **options: str(saved))
    monkeypatch.setattr(msiview_regions.filedialog, "askopenfilename", lambda **options: str(saved))
    app.add_region("Müller", box(2, 4, 3, 6))
    app.save_regions()
    assert app.regions_saved
    app.open_file(path)
    assert app.regions == []
    app.load_regions()
    assert app.regions[0]["name"] == "Müller" and covered(app) == expected(2, 4, 3, 6)
    app.load_regions()
    assert app.regions[1]["name"] == "Müller (2)"


def test_a_wrong_file_is_refused(app, errors, tmp_path, monkeypatch):
    wrong = tmp_path / "wrong.json"
    monkeypatch.setattr(msiview_regions.filedialog, "askopenfilename", lambda **options: str(wrong))
    for text in ("not json", "[]", '{"regions": [{"name": "a", "outline": [[1, 2]]}]}'):
        wrong.write_text(text, encoding="utf-8")
        app.load_regions()
    assert len(errors) == 3 and app.regions == []
    errors.clear()


def test_unsaved_regions_are_not_lost_silently(app, path, monkeypatch):
    app.add_region("Left", box(1, 6, 1, 12))
    monkeypatch.setattr(msiview.messagebox, "askyesno", lambda *args: False)
    app.open_file(path)
    assert len(app.regions) == 1
    monkeypatch.setattr(msiview.messagebox, "askyesno", lambda *args: True)
    app.open_file(path)
    assert app.regions == []


def test_rename(app, errors, monkeypatch):
    app.add_region("Region 1", box(1, 6, 1, 12))
    app.add_region("Region 2", box(7, 12, 1, 12))
    app.update_plot()
    app.region_tree.selection_set("0")
    monkeypatch.setattr(msiview_regions.simpledialog, "askstring", lambda *args, **options: "Ridge")
    app.on_rename_region()
    assert app.regions[0]["name"] == "Ridge" == app.region_a.get()
    app.region_tree.selection_set("1")
    app.on_rename_region()
    assert app.regions[1]["name"] == "Region 2" and "already used" in errors.pop()


def test_csv_and_opening_an_ion(app, tmp_path, monkeypatch):
    saved = tmp_path / "comparison.csv"
    monkeypatch.setattr(msiview_regions.filedialog, "asksaveasfilename", lambda **options: str(saved))
    app.add_region("Left", box(1, 6, 1, 12))
    app.on_compare()
    app.on_compare_heading_click("mz")
    first = app.compare_tree.get_children()[0]
    assert app.compare_tree.set(first, "mz").startswith("200.0")
    app.compare_tree.selection_set(first)
    app.on_compare_row_open()
    assert app.current_mz == pytest.approx(200, abs=0.001)
    app.save_comparison()
    table = msiview.pd.read_csv(saved)
    assert table["Region A"][0] == "Left" and table["Pixels in B"][0] == 72 and len(table) == 4
