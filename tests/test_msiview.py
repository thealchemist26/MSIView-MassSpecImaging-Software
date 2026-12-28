"""Tests for MSIView1.4.ipynb, run on a small synthetic imzML file.

Run with `python -m pytest tests`. Needs pyimzml, numpy, scipy, matplotlib, plotly,
pandas, pytest and a display (on a headless Linux machine, use `xvfb-run`).
"""
import json
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from pyimzml.ImzMLWriter import ImzMLWriter

NOTEBOOK = Path(__file__).resolve().parent.parent / "MSIView1.4.ipynb"
SIZE = 6
PEAK_MZ = 327.14
MZ_AXIS = np.append(np.linspace(100, 1000, 200), PEAK_MZ)
MZ_AXIS.sort()
PEAK = int(np.argmin(np.abs(MZ_AXIS - PEAK_MZ)))


def write_imzml(path, shift_ppm=0.0):
    """The peak is 5000 in the right half of the image and absent from the left half."""
    rng = np.random.default_rng(0)
    with ImzMLWriter(str(path), mode="processed") as writer:
        for y in range(1, SIZE + 1):
            for x in range(1, SIZE + 1):
                shifts = rng.uniform(-shift_ppm, shift_ppm, MZ_AXIS.size)
                mz = MZ_AXIS * (1 + shifts * 1e-6)
                intensity = np.full(MZ_AXIS.size, 10.0)
                intensity[PEAK] = 5000.0
                if x <= SIZE // 2:
                    mz, intensity = np.delete(mz, PEAK), np.delete(intensity, PEAK)
                writer.addSpectrum(mz, intensity, (x, y, 1))
    return str(path)


@pytest.fixture(scope="session")
def app_module():
    source = "".join(json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"][0]["source"])
    namespace = {"__name__": "msiview"}
    exec(compile(source, str(NOTEBOOK), "exec"), namespace)
    return namespace


@pytest.fixture
def load(app_module, monkeypatch):
    """Return a function that opens a file in a new window. Any GUI error fails the test."""
    windows, errors = [], []
    monkeypatch.setattr(app_module["messagebox"], "showerror", lambda *args: errors.append(args))

    def _load(path):
        try:
            app = app_module["MSIVisualizerTkinter"]()
        except tk.TclError as error:
            pytest.skip(f"no display: {error}")
        windows.append(app)
        app.root.report_callback_exception = lambda *args: errors.append(args)
        monkeypatch.setattr(app_module["filedialog"], "askopenfilename", lambda **kwargs: path)
        app.load_file()
        app.root.update()
        assert not errors
        return app

    yield _load
    for app in windows:
        app.root.update()
        app.root.destroy()
    assert not errors


@pytest.fixture
def app(load, tmp_path):
    return load(write_imzml(tmp_path / "sample.imzML"))


def type_mz(app, mz):
    app.mz_entry.delete(0, tk.END)
    app.mz_entry.insert(0, str(mz))
    app.on_mz_change(None)
    app.root.update()


def image(app):
    return app.fig_msi.axes[0].collections[0]


def labels(app):
    return [text.get_text() for text in app.fig_spectrum.axes[0].texts]


@pytest.mark.parametrize("shift_ppm", [0.0, 3.0])
def test_average_counts_every_pixel(load, tmp_path, shift_ppm):
    app = load(write_imzml(tmp_path / "sample.imzML", shift_ppm))
    near = np.abs(app.full_mz - PEAK_MZ) < 0.01
    assert app.avg_intensity[near] == pytest.approx([2500])
    assert app.full_mz[near][0] == pytest.approx(PEAK_MZ, rel=3e-6)
    assert app.full_mz.size == MZ_AXIS.size


def test_average_keeps_a_shared_axis(load, tmp_path):
    path = tmp_path / "shared.imzML"
    with ImzMLWriter(str(path), mode="continuous") as writer:
        for x in range(1, 5):
            writer.addSpectrum(MZ_AXIS, np.full(MZ_AXIS.size, float(x)), (x, 1, 1))
    app = load(str(path))
    assert np.allclose(app.full_mz, MZ_AXIS)
    assert np.allclose(app.avg_intensity, 2.5)


def test_starts_on_strongest_peak(app):
    assert app.current_mz == pytest.approx(PEAK_MZ, abs=1e-3)
    assert app.intensity_range[1] == pytest.approx(5000, rel=0.01)


def test_mz_range_covers_every_pixel(load, tmp_path):
    path = tmp_path / "ranges.imzML"
    with ImzMLWriter(str(path), mode="processed") as writer:
        writer.addSpectrum(np.array([200.0, 300.0]), np.array([5.0, 5.0]), (1, 1, 1))
        writer.addSpectrum(np.array([150.0, 900.0]), np.array([5.0, 9.0]), (2, 1, 1))
    app = load(str(path))
    assert (app.mz_min, app.mz_max) == pytest.approx((150, 900))
    type_mz(app, 900.0)
    assert list(image(app).get_array()) == [0, 9]


def test_pixels_do_not_overlap_and_missing_pixels_stay_empty(load, tmp_path):
    path = tmp_path / "gap.imzML"
    with ImzMLWriter(str(path), mode="processed") as writer:
        for x, y in [(1, 1), (2, 1), (1, 2)]:
            writer.addSpectrum(np.array([200.0, 300.0]), np.array([5.0, 9.0]), (x, y, 1))
    shown = image(load(str(path)))
    corners = [p.vertices for p in shown.get_paths()]
    centres = {tuple(c[:4].mean(axis=0)) for c in corners}
    assert centres == {(1, 1), (2, 1), (1, 2)}
    assert all(np.ptp(c, axis=0) == pytest.approx([1, 1]) for c in corners)


def test_first_row_is_at_the_top(app):
    bottom, top = app.fig_msi.axes[0].get_ylim()
    assert top < 1 < SIZE < bottom


def test_typed_mz_is_not_rounded_to_slider_step(app):
    type_mz(app, PEAK_MZ)
    assert app.current_mz == PEAK_MZ
    assert image(app).get_array().max() == pytest.approx(5000)


def test_slider_still_changes_mz(app):
    app.mz_slider.set(700)
    app.root.update()
    assert app.current_mz == pytest.approx(700, abs=1)


def test_intensity_range_follows_mz(app):
    type_mz(app, PEAK_MZ)
    assert app.intensity_range[1] == pytest.approx(5000, rel=0.01)


def test_lower_maximum_keeps_bright_pixels(app):
    type_mz(app, PEAK_MZ)
    app.intensity_upper_scale.set(3000)
    app.root.update()
    shown = image(app)
    assert shown.get_clim()[1] == pytest.approx(3000, rel=0.02)
    colours = shown.to_rgba(shown.get_array())
    brightest = shown.get_cmap()(1.0)
    assert np.sum(np.all(np.isclose(colours, brightest), axis=1)) == SIZE * SIZE // 2


def test_tic_normalization(app):
    type_mz(app, PEAK_MZ)
    app.normalize.set(True)
    app.on_norm_change()
    app.root.update()
    assert image(app).get_array().max() == pytest.approx(5000 / (5000 + 10 * (MZ_AXIS.size - 1)), rel=1e-3)


def test_peak_label_controls(app):
    app.show_labels.set(True)
    app.on_label_toggle()
    assert labels(app) == ["m/z: 327.14"]
    app.peak_properties.set("m/z + intensity")
    app.on_peak_label_change()
    assert labels(app) == ["m/z: 327.14\nIntensity: 2.50e+03"]
    app.tab_control.select(app.spectrum_tab)  # Tk runs a slider's command only while it is visible.
    app.root.update()
    app.label_fontsize_scale.set(18)
    app.root.update()
    assert app.fig_spectrum.axes[0].texts[0].get_fontsize() == 18
    app.show_labels.set(False)
    app.on_label_toggle()
    assert labels(app) == []


def test_all_listed_colormaps_work(app):
    for name in app.colormap_combo["values"]:
        app.current_colormap.set(name)
        app.on_colormap_change()


def test_spectrum_click_selects_peak(app):
    axes = app.fig_spectrum.axes[0]
    x, y = axes.transData.transform((PEAK_MZ, 1000))
    from matplotlib.backend_bases import MouseEvent

    def click():
        event = MouseEvent("button_press_event", app.canvas_spectrum, x, y, button=1)
        app.canvas_spectrum.callbacks.process("button_press_event", event)
        app.root.update()

    app.set_current_mz(500.0)
    start = app.current_mz
    app.toolbar_spectrum.zoom()
    click()
    assert app.current_mz == start
    app.toolbar_spectrum.zoom()
    click()
    assert app.current_mz == pytest.approx(PEAK_MZ, abs=1e-3)


def test_click_beside_a_peak_selects_the_peak(app):
    from matplotlib.backend_bases import MouseEvent
    app.set_current_mz(500.0)
    x, y = app.fig_spectrum.axes[0].transData.transform((PEAK_MZ, 1000))
    event = MouseEvent("button_press_event", app.canvas_spectrum, x + 3, y, button=1)
    app.canvas_spectrum.callbacks.process("button_press_event", event)
    assert app.current_mz == pytest.approx(PEAK_MZ, abs=1e-3)


def test_rotation_and_colour_do_not_reread_file(app, monkeypatch):
    reads = []
    monkeypatch.setattr(app, "parser", SimpleNamespace(
        coordinates=app.parser.coordinates, getspectrum=lambda i: reads.append(i)))
    app.on_rotation_change(30)
    app.current_colormap.set("hot")
    app.on_colormap_change()
    assert reads == []


GRID = 12


def write_patterns(path, mode="processed"):
    """m/z 200 and 300 share a pattern, 400 is random, 500 is one bright scan line, 600 has one hot pixel."""
    rng = np.random.default_rng(1)
    mz = np.array([200.0, 300.0, 300.05, 400.0, 500.0, 600.0])
    with ImzMLWriter(str(path), mode=mode) as writer:
        for y in range(1, GRID + 1):
            for x in range(1, GRID + 1):
                left = 100.0 if x <= GRID // 2 else 1.0
                hot = 10000.0 if (x, y) == (3, 3) else 10.0
                writer.addSpectrum(mz, np.array([left, 2 * left, 50.0, rng.uniform(1, 100),
                                                 100.0 if y == 5 else 1.0, hot]), (x, y, 1))
    return str(path)


@pytest.fixture(params=["processed", "continuous"])
def patterns(load, tmp_path, request):
    app = load(write_patterns(tmp_path / "patterns.imzML", request.param))
    set_window(app, 0.02)
    return app


def set_window(app, window):
    app.mz_window_entry.delete(0, tk.END)
    app.mz_window_entry.insert(0, str(window))
    app.on_window_change()
    app.root.update()


def peak(app, mz):
    return app.peak_table[np.isclose(app.peak_table.mz, mz, atol=0.005)].iloc[0]


def test_window_width_and_unit(patterns):
    app = patterns
    type_mz(app, 300)
    assert image(app).get_array().max() == pytest.approx(200)
    set_window(app, 0.1)
    assert image(app).get_array().max() == pytest.approx(250)
    app.mz_window_unit.set("ppm")
    app.on_window_unit_change()
    assert app.mz_window == pytest.approx(1e6 * 0.1 / 300, rel=1e-3)
    assert image(app).get_array().max() == pytest.approx(250)
    set_window(app, 50)
    assert image(app).get_array().max() == pytest.approx(200)
    for invalid in ("", "abc", "0", "-1", "nan"):
        set_window(app, invalid)
        assert app.mz_window == 50


def test_hot_pixel_is_clipped_and_marked(patterns):
    app = patterns
    type_mz(app, 600)
    assert image(app).get_clim()[1] < 1000
    assert app.fig_msi.axes[0].collections[0].colorbar.extend == "max"
    app.clip_percent.set("0")
    app.on_clip_change()
    assert image(app).get_clim()[1] == pytest.approx(10000)
    assert app.fig_msi.axes[0].collections[0].colorbar.extend == "neither"


def test_peak_table_ranks_patterns_above_noise_and_stripes(patterns):
    app = patterns
    app.on_find_peaks()
    assert sorted(app.peak_table.mz) == pytest.approx([200, 300, 300.05, 400, 500, 600], abs=0.002)
    assert set(app.peak_table.mz.round()[:2]) == {200, 300}
    assert peak(app, 200).structure > 0.7
    assert abs(peak(app, 400).structure) < 0.25
    assert peak(app, 500).structure < 0.1
    assert peak(app, 200)["mean"] == pytest.approx(50.5)
    assert peak(app, 200).pixels == 100
    assert peak(app, 300).peaks == 1
    set_window(app, 0.1)
    assert not app.peak_tree.get_children()
    app.on_find_peaks()
    assert peak(app, 300).peaks == 2


def test_similar_images(patterns):
    app = patterns
    type_mz(app, 200)
    app.on_find_peaks()
    app.on_find_similar()
    assert set(app.peak_table.mz.round()[:2]) == {200, 300}
    assert peak(app, 300).similarity == pytest.approx(1)
    assert peak(app, 400).similarity < 0.9


def test_peak_table_sorts_opens_images_and_saves(patterns, tmp_path, monkeypatch, app_module):
    app = patterns
    app.on_find_peaks()
    app.on_peak_heading_click("mz")
    rows = app.peak_tree.get_children()
    assert app.peak_tree.set(rows[0], "mz") == "200.0000"
    app.on_peak_heading_click("mz")
    rows = app.peak_tree.get_children()
    assert float(app.peak_tree.set(rows[0], "mz")) == pytest.approx(600, abs=0.002)
    app.peak_tree.selection_set(rows[0])
    app.on_peak_row_open()
    app.root.update()
    assert app.current_mz == pytest.approx(600, abs=0.002)
    assert image(app).get_array().max() == pytest.approx(10000)
    saved = tmp_path / "peaks.csv"
    monkeypatch.setattr(app_module["filedialog"], "asksaveasfilename", lambda **kwargs: str(saved))
    monkeypatch.setattr(app_module["messagebox"], "showinfo", lambda *args: None)
    app.save_peak_table()
    table = app_module["pd"].read_csv(saved)
    assert len(table) == 6
    assert table["m/z window"][0] == "±0.02 Da"


def test_images_match_a_direct_sum(load, tmp_path):
    app = load(write_imzml(tmp_path / "sample.imzML", 3.0))
    targets = [150.0, PEAK_MZ, 900.0]
    images = app.generate_images(targets)
    for i in range(SIZE * SIZE):
        mz, intensity = app.parser.getspectrum(i)
        assert images[i] == pytest.approx([intensity[np.abs(mz - t) <= 0.1].sum() for t in targets])


def test_sample_data_shows_ridges_and_contaminant(load, tmp_path):
    import zipfile
    zipfile.ZipFile(NOTEBOOK.parent / "examples" / "sample_fingermark.zip").extractall(tmp_path)
    app = load(str(tmp_path / "sample_fingermark.imzml"))
    type_mz(app, 283.264)
    app.on_find_peaks()
    app.on_find_similar()
    assert sorted(app.peak_table.mz[:4]) == pytest.approx([255.233, 281.249, 283.264, 311.296], abs=0.002)
    assert peak(app, 205.123).structure > 0.7
