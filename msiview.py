"""MSIView v1.6: a viewer for mass spectrometry imaging files (imzML)."""
import sys
import webbrowser
from pathlib import Path

import matplotlib
matplotlib.use('tkagg')
from pyimzml.ImzMLParser import ImzMLParser
import numpy as np
import os
from scipy.signal import find_peaks
import pandas as pd
import tkinter as tk
from tkinter import filedialog, ttk, messagebox
import time
from scipy.ndimage import gaussian_filter1d, rotate
from scipy.signal import savgol_filter, detrend
from matplotlib.collections import PolyCollection
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

from msiview_desktop import (DOWNLOAD_PAGE, FOLDER, HELP_PAGE, PACKAGED, check_for_update, sample_file, self_test,
                             show_errors)
from msiview_regions import RegionTools, rotate_points

__version__ = "1.6"


def find_common_peaks(spectra, profile, max_peaks):
    """Return the m/z and mean intensity of the strongest peaks over all pixels, and how many were found.

    spectra is a function that returns a fresh iterator over (m/z, intensity) arrays.
    """
    # Smooth over at least 8 ppm, and over the point spacing of coarser profile data,
    # so that one peak does not count as several.
    smoothing_ppm = 8.0
    if profile:
        spacings = [np.percentile(np.diff(mz) / mz[1:], 25) * 1e6 for mz, _ in spectra() if mz.size > 1]
        if spacings:
            smoothing_ppm = float(np.clip(np.median(spacings), 8.0, 200.0))
    step = np.log1p(smoothing_ppm * 1e-6 / 4)
    lowest, highest, count = np.inf, 0.0, 0
    for mz, _ in spectra():
        count += 1
        positive = mz[mz > 0]
        if positive.size:
            lowest, highest = min(lowest, positive.min()), max(highest, positive.max())
    if not highest:
        return np.zeros(0), np.zeros(0), 0
    padding = 20
    first = int(np.floor(np.log(lowest) / step)) - padding
    total = np.zeros(int(np.floor(np.log(highest) / step)) - first + 1 + padding)
    mz_weighted = np.zeros(total.size)
    for mz, intensity in spectra():
        keep = mz > 0
        mz, intensity = mz[keep], intensity[keep]
        bins = np.floor(np.log(mz) / step).astype(np.int64) - first
        np.add.at(total, bins, intensity)
        np.add.at(mz_weighted, bins, intensity * mz)
    smooth = gaussian_filter1d(total / count, 4)
    apexes = find_peaks(smooth, distance=8)[0]
    # The m/z of a peak is the intensity-weighted centre around its apex.
    window = apexes[:, None] + np.arange(-6, 7)
    window = np.clip(window, 0, total.size - 1)
    strength = total[window].sum(axis=1)
    centres = mz_weighted[window].sum(axis=1)
    centres, strength = centres[strength > 0] / strength[strength > 0], strength[strength > 0]
    strongest = np.sort(np.argsort(strength)[::-1][:max_peaks])
    return centres[strongest], strength[strongest] / count, strength.size


def neighbour_pairs(x, y):
    """Return index pairs of pixels that touch horizontally, and of pixels that touch vertically."""
    index = {position: i for i, position in enumerate(zip(x.tolist(), y.tolist()))}
    pairs = []
    for dx, dy in ((1, 0), (0, 1)):
        found = [(i, index[(px + dx, py + dy)]) for (px, py), i in index.items() if (px + dx, py + dy) in index]
        pairs.append(np.array(found, dtype=np.int64).reshape(-1, 2))
    return pairs


def spatial_structure(images, pairs):
    """Score how much each image (one per column) has a pattern: about 0 for random noise, up to 1.

    This is Moran's I, the correlation between neighbouring pixels. It is calculated
    along rows and along columns, and the lower value is kept, so that stripes from
    single scan lines do not count as a pattern.
    """
    scores = np.zeros(images.shape[1])
    for column in range(images.shape[1]):
        image = images[:, column].astype(float)
        if not image.any():
            continue
        image = np.minimum(image, np.percentile(image[image > 0], 99))
        image -= image.mean()
        variance = np.mean(image ** 2)
        if variance > 0:
            scores[column] = min((np.mean(image[p[:, 0]] * image[p[:, 1]]) / variance
                                  for p in pairs if len(p)), default=0.0)
    return scores


def image_similarity(images, reference):
    """Compare each image (one per column) with a reference image, from 0 to 1.

    This is the cosine similarity after setting pixels below each image's median to
    zero, which agreed well with expert rankings in Ovchinnikova et al. 2020
    (doi:10.1093/bioinformatics/btaa085).
    """
    def above_median(image):
        image = image.astype(float)
        return np.where(image >= np.median(image), image, 0.0)

    reference = above_median(reference)
    scores = np.zeros(images.shape[1])
    for column in range(images.shape[1]):
        image = above_median(images[:, column])
        size = np.linalg.norm(image) * np.linalg.norm(reference)
        scores[column] = image @ reference / size if size > 0 else 0.0
    return scores


class MSIVisualizerTkinter(RegionTools):
    PEAK_COLUMNS = (('mz', 'm/z'), ('mean', 'Mean intensity'), ('pixels', 'Pixels with signal (%)'),
                    ('structure', 'Spatial structure'), ('peaks', 'Peaks in window'),
                    ('similarity', 'Similarity'))

    def __init__(self):
        """Initialize the visualizer with GUI file selection and peak threshold control using Tkinter."""
        self.root = tk.Tk()
        self.root.title(f"MSIView v{__version__} (beta)")
        # Leave room for the taskbar on small screens
        width, height = min(1100, self.root.winfo_screenwidth() - 20), min(950, self.root.winfo_screenheight() - 100)
        self.root.geometry(f"{width}x{height}+5+5")
        self.icon = tk.PhotoImage(master=self.root, file=FOLDER / "packaging" / "icon.png")
        self.root.iconphoto(True, self.icon)

        self.file_path = None
        self.parser = None
        self.full_mz = None
        self.avg_intensity = None
        self.original_avg_intensity = None
        self.mz_min = 0
        self.mz_max = 0
        self.current_mz = 0
        self.normalize = tk.BooleanVar(value=False)
        self.show_labels = tk.BooleanVar(value=False)
        self.intensity_range = [0, 1000]
        self._image_cache = None
        self.mz_window = 0.1
        self.mz_window_unit = tk.StringVar(value='Da')
        self._last_window_unit = 'Da'
        self.clip_percent = tk.StringVar(value='1')
        self.peak_table = None
        self.peak_images = None
        self.peak_sort = ('structure', True)
        self.peak_threshold_value = 1.0e3
        self.spectrum_plot_type = tk.StringVar(value='line')
        self.current_colormap = tk.StringVar(value='viridis')
        self.current_rotation_angle = tk.DoubleVar(value=0)
        self.label_color = tk.StringVar(value='black')
        self.label_fontsize = tk.IntVar(value=12)
        self.peak_properties = tk.StringVar(value='m/z')
        self.baseline_correction = tk.StringVar(value='None')
        self.noise_reduction = tk.StringVar(value='None')

        self.progress_var = tk.DoubleVar(value=0.0)
        self.progress_label_var = tk.StringVar(value="Initializing...")

        self.fig_msi = None
        self.canvas_msi = None
        self.fig_spectrum = None
        self.canvas_spectrum = None

        self.create_widgets()

    def format_file_size(self, size_bytes):
        """Formats file size in human-readable units."""
        if size_bytes < 1024:
            return f"{size_bytes} bytes"
        elif size_bytes < 1024**2:
            return f"{size_bytes / 1024:.2f} KB"
        elif size_bytes < 1024**3:
            return f"{size_bytes / 1024**2:.2f} MB"
        else:
            return f"{size_bytes / 1024**3:.2f} GB"

    def update_progress(self, value=None, description=None):
        """Update the progress bar and status."""
        if value is not None:
            self.progress_var.set(value)
        if description is not None:
            self.progress_label_var.set(description)
        self.root.update_idletasks()

    def calculate_average_spectrum_with_progress(self, tolerance_ppm=10.0, pixels=None, normalize=False):
        """Calculate the mean spectrum over all pixels, or the given ones, with progress tracking.

        If every spectrum shares one m/z axis, that axis is kept. Otherwise, m/z
        values within tolerance_ppm of each other are grouped, so that small
        shifts between pixels do not split a peak. A pixel without a signal
        counts as zero.
        """
        # Intensities are collected in bins of a tenth of the tolerance, so the
        # memory needed does not grow with the number of spectra.
        fine_step = np.log1p(tolerance_ppm * 1e-6) / 10
        bin_intensity = np.zeros(0)
        bin_mz_offset = np.zeros(0)
        shared_mz = None
        shared_sum = None
        same_axis = True
        spectra_read = 0

        if pixels is None:
            pixels = range(len(self.parser.coordinates))
        total_spectra = len(pixels)
        update_interval = max(1, total_spectra // 20)

        def add_to_bins(mz_values, intensities):
            nonlocal bin_intensity, bin_mz_offset
            keep = (mz_values > 0) & (intensities > 0)
            mz_values, intensities = mz_values[keep], intensities[keep]
            if not mz_values.size:
                return
            bins = np.floor(np.log(mz_values) / fine_step).astype(np.int64)
            missing = bins.max() + 1 - bin_intensity.size
            if missing > 0:
                bin_intensity = np.concatenate([bin_intensity, np.zeros(missing)])
                bin_mz_offset = np.concatenate([bin_mz_offset, np.zeros(missing)])
            np.add.at(bin_intensity, bins, intensities)
            np.add.at(bin_mz_offset, bins, intensities * (mz_values - np.exp(bins * fine_step)))

        for done, i in enumerate(pixels):
            if done % update_interval == 0:
                self.update_progress(value=(done + 1) / total_spectra,
                                     description=f"Processing spectrum {done + 1}/{total_spectra}")
            try:
                mz_values, intensities = self.parser.getspectrum(i)
            except Exception as e:
                print(f"Warning: Skipping spectrum {i} due to error: {str(e)}")
                continue

            mz_values = np.asarray(mz_values, dtype=float)
            intensities = np.asarray(intensities, dtype=float)
            if normalize and intensities.sum() > 0:
                intensities = intensities / intensities.sum()
            spectra_read += 1

            if shared_mz is None:
                shared_mz, shared_sum = mz_values, np.zeros(mz_values.size)
            if same_axis and np.array_equal(mz_values, shared_mz):
                shared_sum += intensities
                continue
            if same_axis:
                # First spectrum on a different axis: move the running sum to bins.
                same_axis = False
                add_to_bins(shared_mz, shared_sum)
            add_to_bins(mz_values, intensities)

        if spectra_read == 0:
            raise RuntimeError("No spectra could be read from the file.")

        self.update_progress(value=1.0, description="Spectrum processing complete!")
        if same_axis:
            return shared_mz, shared_sum / spectra_read

        occupied = np.flatnonzero(bin_intensity)
        if not occupied.size:
            return shared_mz, np.zeros(shared_mz.size)
        starts = []
        position = 0
        while position < occupied.size:
            starts.append(position)
            position = np.searchsorted(occupied, occupied[position] + 10)
        summed = np.add.reduceat(bin_intensity[occupied], starts)
        weighted_mz = np.add.reduceat(
            bin_intensity[occupied] * np.exp(occupied * fine_step) + bin_mz_offset[occupied], starts)
        return weighted_mz / summed, summed / spectra_read

    def window_half_width(self, mz_value):
        """Return the half-width of the m/z window in Da at this m/z."""
        if self.mz_window_unit.get() == 'ppm':
            return mz_value * self.mz_window * 1e-6
        return self.mz_window

    def read_spectra(self, pixels=None):
        """Yield the m/z and intensity arrays of every pixel, or the given ones. An unreadable pixel is empty."""
        for i in range(len(self.parser.coordinates)) if pixels is None else pixels:
            try:
                mz_values, intensities = self.parser.getspectrum(i)
                yield np.asarray(mz_values, dtype=float), np.asarray(intensities, dtype=float)
            except Exception as e:
                print(f"Warning: Skipping spectrum {i} due to error: {str(e)}")
                yield np.zeros(0), np.zeros(0)

    def generate_images(self, mz_values, normalize=False, pixels=None):
        """Return one ion image per m/z value, as an array of pixels x m/z values, in one pass over the file."""
        mz_values = np.asarray(mz_values, dtype=float)
        half_width = self.window_half_width(mz_values)
        images = np.zeros((len(self.parser.coordinates) if pixels is None else len(pixels), mz_values.size), dtype=np.float32)
        for i, (mz, intensity) in enumerate(self.read_spectra(pixels)):
            if not mz.size:
                continue
            if np.any(mz[1:] < mz[:-1]):
                order = np.argsort(mz)
                mz, intensity = mz[order], intensity[order]
            running_sum = np.concatenate([[0.0], np.cumsum(intensity)])
            low = np.searchsorted(mz, mz_values - half_width, side='left')
            high = np.searchsorted(mz, mz_values + half_width, side='right')
            images[i] = running_sum[high] - running_sum[low]
            if normalize:
                tic = running_sum[-1]
                images[i] = images[i] / tic if tic > 0 else 0
        return images

    def pixel_positions(self):
        """Return the x and y coordinates of every pixel."""
        x, y = zip(*[(x, y) for x, y, _ in self.parser.coordinates])
        return np.array(x), np.array(y)

    def get_image_data(self):
        """Return the current ion image, reading the file only when m/z, window or normalization changes."""
        key = (self.current_mz, self.normalize.get(), self.mz_window, self.mz_window_unit.get())
        if self._image_cache is None or self._image_cache[0] != key:
            image = self.generate_images([self.current_mz], self.normalize.get())[:, 0]
            self._image_cache = (key, (*self.pixel_positions(), image))
        return self._image_cache[1]

    def update_plot(self):
        """Update the MSI image visualization."""
        if self.parser is None:
            return

        if self.fig_msi:
            self.fig_msi.clf()
        else:
            self.fig_msi = Figure(figsize=(8, 6), dpi=100)
            self.canvas_msi = FigureCanvasTkAgg(self.fig_msi, master=self.msi_frame)
            self.canvas_msi.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        ax = self.fig_msi.add_subplot(111)
        x, y, intensity = self.get_image_data()

        # One square per measured pixel, so pixels do not cover each other and
        # positions missing from the file stay empty.
        corner_x = x[:, None] + np.array([-0.5, 0.5, 0.5, -0.5])
        corner_y = y[:, None] + np.array([-0.5, -0.5, 0.5, 0.5])
        rotated_x, rotated_y = rotate_points(corner_x, corner_y, self.current_rotation_angle.get(), self.image_centre())

        min_intensity, max_intensity = self.intensity_range
        pixels = PolyCollection(np.stack([rotated_x, rotated_y], axis=-1), array=intensity,
                                cmap=self.current_colormap.get(), edgecolors='none', antialiaseds=False)
        pixels.set_clim(min_intensity, max_intensity)
        ax.add_collection(pixels)
        ax.autoscale_view()
        ax.set_aspect('equal')
        ax.set_title(f'MSI Image for m/z {self.current_mz:.4f} ± {self.mz_window:g} {self.mz_window_unit.get()}')
        ax.set_xlabel('X Coordinate')
        ax.set_ylabel('Y Coordinate')
        ax.invert_yaxis()  # The first row (y = 1) is at the top, as in the imzML file.
        # A pointed end on the colour bar shows that brighter pixels are clipped.
        clipped = intensity.size > 0 and np.max(intensity) > max_intensity * (1 + 1e-6)
        self.fig_msi.colorbar(pixels, ax=ax, label='Intensity', extend='max' if clipped else 'neither')
        self.draw_regions(ax, intensity)
        self.start_selector()
        self.canvas_msi.draw()

    def update_spectrum_plot(self):
        """Updates the spectrum visualization based on selected plot type and preprocessing."""
        if self.full_mz is None or self.avg_intensity is None:
            return

        processed_intensity = self.apply_spectrum_preprocessing(self.original_avg_intensity.copy())

        if self.fig_spectrum:
            self.fig_spectrum.clf()
        else:
            self.fig_spectrum = Figure(figsize=(8, 6), dpi=100)
            self.canvas_spectrum = FigureCanvasTkAgg(self.fig_spectrum, master=self.spectrum_frame)
            self.canvas_spectrum.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=True)
            self.toolbar_spectrum = NavigationToolbar2Tk(self.canvas_spectrum, self.spectrum_frame)
            self.toolbar_spectrum.update()
            self.canvas_spectrum.mpl_connect('button_press_event', self.on_spectrum_peak_click_handler)
            self.canvas_spectrum._tkcanvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        ax = self.fig_spectrum.add_subplot(111)
        plot_type = self.spectrum_plot_type.get()

        if plot_type == 'line':
            ax.plot(self.full_mz, processed_intensity)
        elif plot_type == 'area':
            ax.fill_between(self.full_mz, processed_intensity)
        elif plot_type == 'centroid':
            for mz, intensity in zip(self.full_mz, processed_intensity):
                ax.vlines(mz, 0, intensity, colors='blue', linewidth=1)

        ax.set_title('Average Mass Spectrum')
        ax.set_xlabel('m/z')
        ax.set_ylabel('Intensity')
        ax.ticklabel_format(style='sci', axis='y', scilimits=(0, 0))
        self.canvas_spectrum.draw()
        self.on_peak_labels_change()

    def apply_spectrum_preprocessing(self, intensity_data):
        """Applies selected preprocessing steps to the spectrum intensity data."""
        processed_intensity = intensity_data.copy()

        baseline_method = self.baseline_correction.get()
        if baseline_method == 'Detrend':
            processed_intensity = detrend(processed_intensity)

        noise_reduction_method = self.noise_reduction.get()
        if noise_reduction_method == 'Savitzky-Golay':
            try:
                processed_intensity = savgol_filter(processed_intensity, window_length=5, polyorder=3)
            except Exception as e:
                print(f"Warning: Savitzky-Golay filter failed: {e}. Skipping noise reduction.")

        return processed_intensity

    def update_intensity_range_slider(self):
        """Updates the range of the intensity slider based on current image."""
        if self.parser is None:
            return
        x, y, intensity = self.get_image_data()
        max_intensity = np.max(intensity) if intensity.size > 0 else 1000
        self.intensity_lower_scale.config(to=max_intensity, resolution=max_intensity / 100 if max_intensity > 0 else 10)
        self.intensity_upper_scale.config(to=max_intensity, resolution=max_intensity / 100 if max_intensity > 0 else 10)
        # A few very bright pixels would make the rest of the image dark, so the scale
        # stops below them. The percentage is of the pixels that have a signal.
        with_signal = intensity[intensity > 0]
        upper = max_intensity
        if with_signal.size:
            upper = float(np.percentile(with_signal, 100 - float(self.clip_percent.get())))
        self.intensity_range = [0, upper]
        self.intensity_lower_scale.set(0)
        self.intensity_upper_scale.set(upper)

    def set_current_mz(self, mz_value):
        """Select an m/z value, sync its controls and redraw the image."""
        self.current_mz = mz_value
        self.mz_entry.delete(0, tk.END)
        self.mz_entry.insert(0, f"{self.current_mz:.4f}")
        self.mz_slider.set(self.current_mz)
        self.update_intensity_range_slider()
        self.update_plot()

    def on_mz_change(self, event):
        """Handles m/z slider and text input changes."""
        try:
            new_mz_value = float(self.mz_entry.get())
            if self.mz_min <= new_mz_value <= self.mz_max:
                self.set_current_mz(new_mz_value)
        except ValueError:
            pass

    def on_mz_slider_change(self, value):
        """Handles m/z slider changes."""
        try:
            slider_mz = float(value)
            # Tk also calls this after a typed or clicked m/z moves the slider.
            # Keep that exact value instead of rounding it to the slider step.
            if abs(slider_mz - self.current_mz) <= 0.501 * float(self.mz_slider.cget('resolution')):
                return
            self.set_current_mz(slider_mz)
        except ValueError:
            pass

    def on_window_change(self, event=None):
        """Handles changes to the m/z window and its unit."""
        try:
            window = float(self.mz_window_entry.get())
        except ValueError:
            window = 0
        if not (np.isfinite(window) and window > 0):
            self.mz_window_entry.delete(0, tk.END)
            self.mz_window_entry.insert(0, f"{self.mz_window:g}")
            return
        self.mz_window = window
        self.clear_peak_table("The m/z window changed. Click Find peaks to update the table.")
        self.clear_comparison("The m/z window changed. Click Compare to update the comparison.")
        if self.parser is not None:
            self.update_intensity_range_slider()
            self.update_plot()

    def on_window_unit_change(self, event=None):
        """Convert the m/z window to the chosen unit, so that its width at the current m/z stays the same."""
        unit = self.mz_window_unit.get()
        if unit != self._last_window_unit and self.current_mz > 0:
            factor = 1e6 / self.current_mz if unit == 'ppm' else self.current_mz / 1e6
            self.mz_window_entry.delete(0, tk.END)
            self.mz_window_entry.insert(0, f"{self.mz_window * factor:.4g}")
        self._last_window_unit = unit
        self.on_window_change()

    def on_clip_change(self, event=None):
        """Handles changes to the percentage of bright pixels to clip."""
        if self.parser is not None:
            self.update_intensity_range_slider()
            self.update_plot()

    def on_norm_change(self):
        """Handles TIC normalization toggle."""
        self.clear_peak_table("Normalization changed. Click Find peaks to update the table.")
        self.clear_comparison("Normalization changed. Click Compare to update the comparison.")
        self.update_intensity_range_slider()
        self.update_plot()

    def on_intensity_range_change(self, event):
        """Handles intensity range slider changes."""
        lower = self.intensity_lower_scale.get()
        upper = self.intensity_upper_scale.get()
        if lower > upper:
            lower, upper = upper, lower
            self.intensity_lower_scale.set(lower)
            self.intensity_upper_scale.set(upper)
        self.intensity_range = [lower, upper]
        self.update_plot()

    def on_colormap_change(self, *args):
        """Handles colormap dropdown changes."""
        self.update_plot()

    def on_rotation_change(self, value):
        """Handles rotation slider changes."""
        try:
            self.current_rotation_angle.set(float(value))
            self.update_plot()
        except ValueError:
            pass

    def on_label_toggle(self):
        """Handles label toggle button click."""
        self.on_peak_labels_change()

    def on_peak_threshold_change(self, value):
        """Handles peak threshold slider changes."""
        try:
            self.peak_threshold_value = float(value)
            self.on_peak_labels_change()
        except ValueError:
            pass

    def on_spectrum_plot_type_change(self, *args):
        """Handles spectrum plot type dropdown change."""
        self.update_spectrum_plot()

    def on_reset_zoom_clicked(self):
        """Handles reset zoom button click."""
        if self.fig_spectrum and self.full_mz is not None:
            ax = self.fig_spectrum.axes[0]
            ax.set_xlim(min(self.full_mz), max(self.full_mz))
            self.canvas_spectrum.draw()

    def on_peak_label_change(self, *args):
        """Handles changes to peak label customization widgets."""
        self.on_peak_labels_change()

    def on_label_fontsize_change(self, value):
        """Handles label size slider changes."""
        self.label_fontsize.set(int(value))
        self.on_peak_labels_change()

    def on_preprocess_change(self, *args):
        """Handles changes to spectrum preprocessing dropdowns."""
        self.update_spectrum_plot()

    def on_peak_labels_change(self):
        """Updates peak labels on the spectrum plot."""
        if self.fig_spectrum and self.full_mz is not None and self.avg_intensity is not None:
            ax = self.fig_spectrum.axes[0]
            for annotation in list(ax.texts):
                if annotation.get_text().startswith("m/z:"):
                    annotation.remove()

            if self.show_labels.get():
                xlim = ax.get_xlim()
                mask = (self.full_mz >= xlim[0]) & (self.full_mz <= xlim[1])
                mz_in_view = self.full_mz[mask]
                intensity_in_view = self.apply_spectrum_preprocessing(self.original_avg_intensity[mask])

                if not mz_in_view.size:
                    return

                peak_indices = find_peaks(intensity_in_view, height=self.peak_threshold_value)[0]

                for index in peak_indices:
                    peak_mz = mz_in_view[index]
                    peak_intensity = intensity_in_view[index]
                    label_text = f"m/z: {peak_mz:.2f}"
                    if "intensity" in self.peak_properties.get():
                        label_text += f"\nIntensity: {peak_intensity:.2e}"
                    ax.text(peak_mz, peak_intensity, label_text, color=self.label_color.get(), fontsize=self.label_fontsize.get(), ha='center', va='bottom')
            self.canvas_spectrum.draw()

    def find_peaks_in_view(self):
        """Finds peaks in the average spectrum that are within the current x-axis range."""
        if self.fig_spectrum and self.full_mz is not None and self.avg_intensity is not None:
            ax = self.fig_spectrum.axes[0]
            xlim = ax.get_xlim()
            mask = (self.full_mz >= xlim[0]) & (self.full_mz <= xlim[1])
            mz_in_view = self.full_mz[mask]
            intensity_in_view = self.apply_spectrum_preprocessing(self.original_avg_intensity[mask])

            if not mz_in_view.size:
                return []

            peak_indices = find_peaks(intensity_in_view, height=self.peak_threshold_value)[0]

            peaks = []
            for index in peak_indices:
                peak_mz = mz_in_view[index]
                peak_intensity = intensity_in_view[index]
                peaks.append((peak_mz, peak_intensity))
            return peaks
        return []

    def on_spectrum_peak_click_handler(self, event):
        """Handles clicks on peaks in the spectrum plot."""
        if self.toolbar_spectrum.mode:
            return  # The click belongs to the zoom or pan tool.
        if event.inaxes == self.fig_spectrum.axes[0]:
            try:
                x, y = event.xdata, event.ydata
                if self.full_mz is not None:
                    # When zoomed out, one screen pixel covers several m/z values, so
                    # take the tallest point within 5 screen pixels of the click.
                    to_data = event.inaxes.transData.inverted()
                    low = to_data.transform((event.x - 5, event.y))[0]
                    high = to_data.transform((event.x + 5, event.y))[0]
                    nearby = np.flatnonzero((self.full_mz >= low) & (self.full_mz <= high))
                    if nearby.size:
                        clicked_index = nearby[np.argmax(self.original_avg_intensity[nearby])]
                    else:
                        clicked_index = np.argmin(np.abs(self.full_mz - x))
                    self.set_current_mz(self.full_mz[clicked_index])
            except TypeError:
                pass

    def clear_peak_table(self, message):
        """Empty the peak table, because its values no longer match the settings."""
        if self.peak_table is None:
            return
        self.peak_table = self.peak_images = None
        self.peak_tree.delete(*self.peak_tree.get_children())
        self.peak_status_var.set(message)

    def find_peaks_in_pixels(self, pixels, weights, max_peaks=500):
        """Return the m/z of the strongest peaks in some pixels, which can count more or less than others."""
        def spectra():
            for (mz, intensity), weight in zip(self.read_spectra(pixels), weights):
                total = intensity.sum() if self.normalize.get() else 1.0
                yield mz, intensity * weight / (total if total > 0 else 1.0)

        profile = getattr(self.parser, 'spectrum_mode', None) == 'profile'
        # Keep the images of all peaks within about 500 MB.
        return find_common_peaks(spectra, profile, max(1, min(max_peaks, int(500e6 / (4 * len(pixels))))))[0]

    def on_find_peaks(self):
        """Find peaks in the whole file and measure the image of each one."""
        if self.parser is None:
            messagebox.showerror("Error", "Open an imzML file first.")
            return
        try:
            wanted = max(1, int(self.max_peaks_entry.get()))
        except ValueError:
            messagebox.showerror("Error", "The number of peaks must be a whole number.")
            return
        # Keep the images of all peaks within about 500 MB.
        allowed = max(1, int(500e6 / (4 * len(self.parser.coordinates))))
        self.peak_status_var.set("Finding peaks...")
        self.root.update_idletasks()
        profile = getattr(self.parser, 'spectrum_mode', None) == 'profile'
        mz, mean, found = find_common_peaks(self.read_spectra, profile, min(wanted, allowed))
        self.peak_status_var.set(f"Measuring the images of {mz.size} peaks...")
        self.root.update_idletasks()
        images = self.generate_images(mz, self.normalize.get())
        # Count peaks that share the window, ignoring any below 5% of the peak itself.
        half_width = self.window_half_width(mz)
        in_window = [int(np.sum((np.abs(mz - m) <= w) & (mean >= 0.05 * i))) for m, w, i in
                     zip(mz, np.broadcast_to(half_width, mz.shape), mean)]
        self.peak_images = images
        self.peak_table = pd.DataFrame({
            'mz': mz, 'mean': images.mean(axis=0, dtype=float), 'pixels': 100 * np.mean(images > 0, axis=0),
            'structure': spatial_structure(images, neighbour_pairs(*self.pixel_positions())),
            'peaks': in_window, 'similarity': np.nan})
        self.peak_sort = ('structure', True)
        self.fill_peak_table()
        limit = f" (limited to {allowed} by memory)" if allowed < wanted and allowed < found else ""
        self.peak_status_var.set(f"Showing the strongest {mz.size} of {found} peaks{limit}. "
                                 "Double-click a peak to see its image.")

    def on_find_similar(self):
        """Rank the peaks by how similar their images are to the current ion image."""
        if self.parser is None or self.peak_table is None:
            messagebox.showerror("Error", "Click Find peaks first.")
            return
        self.peak_table['similarity'] = pd.Series(
            image_similarity(self.peak_images, self.get_image_data()[2]))  # Matched by row index.
        self.peak_sort = ('similarity', True)
        self.fill_peak_table()
        self.peak_status_var.set(f"Similarity to the image of m/z {self.current_mz:.4f}. 1 means the same pattern.")

    def fill_peak_table(self):
        """Show the peak table in the chosen order."""
        column, descending = self.peak_sort
        self.peak_table = self.peak_table.sort_values(column, ascending=not descending, kind='stable')
        self.peak_tree.delete(*self.peak_tree.get_children())
        for row in self.peak_table.itertuples():
            similarity = '' if np.isnan(row.similarity) else f"{row.similarity:.3f}"
            self.peak_tree.insert('', tk.END, iid=str(row.Index), values=(
                f"{row.mz:.4f}", f"{row.mean:.4g}", f"{row.pixels:.1f}", f"{row.structure:.3f}",
                row.peaks, similarity))

    def on_peak_heading_click(self, column):
        """Sort the peak table by a column. A second click reverses the order."""
        if self.peak_table is None:
            return
        descending = not self.peak_sort[1] if self.peak_sort[0] == column else column != 'mz'
        self.peak_sort = (column, descending)
        self.fill_peak_table()

    def on_peak_row_open(self, event=None):
        """Show the image of the selected peak."""
        selected = self.peak_tree.selection()
        if selected and self.peak_table is not None:
            self.set_current_mz(float(self.peak_table.loc[int(selected[0]), 'mz']))
            self.tab_control.select(self.msi_tab)

    def save_peak_table(self):
        """Save the peak table as a CSV file."""
        if self.peak_table is None:
            messagebox.showerror("Error", "Click Find peaks first.")
            return
        filepath = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            title="Save Peak Table As"
        )
        if filepath:
            try:
                table = self.peak_table.rename(columns=dict(self.PEAK_COLUMNS))
                table['m/z window'] = f"±{self.mz_window:g} {self.mz_window_unit.get()}"
                table['TIC normalized'] = self.normalize.get()
                table.to_csv(filepath, index=False, encoding='utf-8-sig')
                messagebox.showinfo("Save Successful", f"Peak table saved to {filepath}")
            except Exception as e:
                messagebox.showerror("Save Error", f"Error saving peak table: {e}")

    def save_msi_image(self):
        """Save the MSI image as a PNG file."""
        if self.fig_msi:
            filepath = filedialog.asksaveasfilename(
                defaultextension=".png",
                filetypes=[("PNG files", "*.png"), ("All files", "*.*")],
                title="Save MSI Image As"
            )
            if filepath:
                try:
                    self.fig_msi.savefig(filepath)
                    messagebox.showinfo("Save Successful", f"MSI image saved to {filepath}")
                except Exception as e:
                    messagebox.showerror("Save Error", f"Error saving MSI image: {e}")
        else:
            messagebox.showerror("Error", "No MSI image to save.")

    def save_spectrum(self):
        """Save the mass spectrum as a PNG file."""
        if self.fig_spectrum:
            filepath = filedialog.asksaveasfilename(
                defaultextension=".png",
                filetypes=[("PNG files", "*.png"), ("All files", "*.*")],
                title="Save Spectrum As"
            )
            if filepath:
                try:
                    self.fig_spectrum.savefig(filepath)
                    messagebox.showinfo("Save Successful", f"Mass spectrum saved to {filepath}")
                except Exception as e:
                    messagebox.showerror("Save Error", f"Error saving mass spectrum: {e}")
        else:
            messagebox.showerror("Error", "No mass spectrum to save.")

    def load_file(self):
        """Choose an imzML file and open it."""
        self.open_file(filedialog.askopenfilename(
            title="Select imzML file",
            filetypes=[("imzML files", "*.imzml *.imzML"), ("All files", "*.*")]
        ))

    def load_sample(self):
        """Open the simulated fingermark that comes with MSIView."""
        try:
            path = sample_file()
        except Exception as e:
            messagebox.showerror("Error", f"The sample data could not be opened: {e}")
            return
        self.open_file(path)

    def open_file(self, path):
        """Load the imzML file and initialize data."""
        if path and not any(other.stem == Path(path).stem and other.suffix.lower() == ".ibd"
                            for other in Path(path).parent.iterdir()):
            messagebox.showerror("Error", (
                f"The .ibd file is missing. An imaging file has two parts, and {Path(path).name} is only the first. "
                f"Put {Path(path).stem}.ibd in the same folder, then open the .imzML file again."))
            return
        if path and not self.regions_saved and not messagebox.askyesno(
                "Unsaved regions", "The regions you drew have not been saved. Open the other file anyway?"):
            return
        self.file_path = path or self.file_path
        if path:
            try:
                self.progress_bar.pack(pady=10)
                self.progress_label.pack()
                self.root.update_idletasks()

                file_size_bytes = os.path.getsize(self.file_path)
                file_size_formatted = self.format_file_size(file_size_bytes)
                print(f"File size: {file_size_formatted}")

                self.update_progress(description="Loading imzML file...")
                self.parser = ImzMLParser(self.file_path)
                self._image_cache = None
                self.clear_peak_table("Click Find peaks to list the peaks in this file.")
                self.clear_regions()
                coord_count = len(self.parser.coordinates)
                print(f"Number of spectra: {coord_count}")

                self.update_progress(description="Loading spectra coordinates...")
                time.sleep(0.1)

                self.update_progress(description="Calculating average spectrum...")
                self.full_mz, self.avg_intensity = self.calculate_average_spectrum_with_progress()
                self.original_avg_intensity = self.avg_intensity.copy()

                # Pixels can cover different m/z ranges, so use the range of all of them.
                self.mz_min, self.mz_max = float(self.full_mz.min()), float(self.full_mz.max())
                self.mz_slider.config(from_=self.mz_min, to=self.mz_max,
                                      resolution=min(0.1, (self.mz_max - self.mz_min) / 1000))
                self.peak_threshold_slider.config(to=max(10000, float(self.avg_intensity.max())))

                # Start on the strongest peak, so that the first image is not empty.
                self.current_mz = float(self.full_mz[np.argmax(self.avg_intensity)])
                self.mz_slider.set(self.current_mz)
                self.mz_entry.delete(0, tk.END)
                self.mz_entry.insert(0, f"{self.current_mz:.4f}")

                self.update_intensity_range_slider()
                self.update_plot()
                self.update_spectrum_plot()

            except Exception as e:
                messagebox.showerror("Error", f"Failed to load file: {e}")
            finally:
                self.progress_bar.pack_forget()
                self.progress_label.pack_forget()

    def create_widgets(self):
        """Create the Tkinter widgets."""
        # Progress Bar
        self.progress_var = tk.DoubleVar(value=0.0)
        self.progress_bar = ttk.Progressbar(self.root, variable=self.progress_var, maximum=1.0)
        self.progress_label_var = tk.StringVar(value="Ready")
        self.progress_label = tk.Label(self.root, textvariable=self.progress_label_var)

        # Menu Bar
        menubar = tk.Menu(self.root)
        filemenu = tk.Menu(menubar, tearoff=0)
        filemenu.add_command(label="Open...", command=self.load_file)
        filemenu.add_command(label="Open Sample Data", command=self.load_sample)
        filemenu.add_command(label="Save MSI Image As...", command=self.save_msi_image)
        filemenu.add_command(label="Save Spectrum As...", command=self.save_spectrum)
        filemenu.add_command(label="Save Peak Table As...", command=self.save_peak_table)
        filemenu.add_command(label="Save Regions As...", command=self.save_regions)
        filemenu.add_command(label="Load Regions...", command=self.load_regions)
        filemenu.add_command(label="Save Comparison As...", command=self.save_comparison)
        filemenu.add_separator()
        filemenu.add_command(label="Exit", command=self.root.quit)
        menubar.add_cascade(label="File", menu=filemenu)
        helpmenu = tk.Menu(menubar, tearoff=0)
        helpmenu.add_command(label="Instructions", command=lambda: webbrowser.open(HELP_PAGE))
        helpmenu.add_command(label="Download Page", command=lambda: webbrowser.open(DOWNLOAD_PAGE))
        helpmenu.add_command(label="About", command=lambda: messagebox.showinfo(
            "About", f"MSIView v{__version__} (beta)\n\nFree and open source, MIT licence."))
        menubar.add_cascade(label="Help", menu=helpmenu)
        self.root.config(menu=menubar)

        # Main Tabbed Interface
        self.tab_control = ttk.Notebook(self.root)

        # MSI Image Tab
        self.msi_tab = ttk.Frame(self.tab_control)
        self.tab_control.add(self.msi_tab, text='MSI Image')
        self.msi_tab.grid_columnconfigure(0, weight=1)
        self.msi_tab.grid_rowconfigure(0, weight=1)
        self.msi_frame = ttk.Frame(self.msi_tab)
        self.msi_frame.grid(row=0, column=0, sticky="nsew")

        # The controls are beside the image, so that the image stays large on a small screen
        side_msi = ttk.Frame(self.msi_tab)
        side_msi.grid(row=0, column=1, padx=8, pady=4, sticky="ns")
        controls_frame_msi = ttk.LabelFrame(side_msi, text='MSI Image Controls')
        controls_frame_msi.pack(fill=tk.X)
        controls_frame_msi.grid_columnconfigure((1, 2), weight=1)

        def label(row, text):
            ttk.Label(controls_frame_msi, text=text).grid(row=row, column=0, padx=5, pady=2, sticky='w')

        def slider(parent, command, **options):
            return tk.Scale(parent, orient=tk.HORIZONTAL, command=command, width=11, sliderlength=22, **options)

        label(0, "m/z:")
        self.mz_entry = ttk.Entry(controls_frame_msi, width=10)
        self.mz_entry.grid(row=0, column=1, padx=5, pady=2, sticky='ew')
        self.mz_entry.bind('<Return>', self.on_mz_change)
        self.norm_checkbox_widget = ttk.Checkbutton(controls_frame_msi, text="TIC Normalization", variable=self.normalize, command=self.on_norm_change)
        self.norm_checkbox_widget.grid(row=0, column=2, padx=5, pady=2)
        self.mz_slider = slider(controls_frame_msi, self.on_mz_slider_change, from_=self.mz_min, to=self.mz_max)
        self.mz_slider.grid(row=1, column=0, columnspan=3, padx=5, sticky='ew')

        label(2, "m/z window ±")
        self.mz_window_entry = ttk.Entry(controls_frame_msi, width=8)
        self.mz_window_entry.insert(0, f"{self.mz_window:g}")
        self.mz_window_entry.grid(row=2, column=1, padx=5, pady=2, sticky='ew')
        self.mz_window_entry.bind('<Return>', self.on_window_change)
        self.mz_window_unit_combo = ttk.Combobox(controls_frame_msi, textvariable=self.mz_window_unit,
                                                 values=['Da', 'ppm'], width=5, state='readonly')
        self.mz_window_unit_combo.grid(row=2, column=2, padx=5, pady=2, sticky='ew')
        self.mz_window_unit_combo.bind("<<ComboboxSelected>>", self.on_window_unit_change)

        label(3, "Colormap:")
        self.colormap_combo = ttk.Combobox(controls_frame_msi, textvariable=self.current_colormap, width=10,
                                            values=['viridis', 'plasma', 'rainbow', 'magma', 'Greys', 'hot', 'cividis', 'jet'])
        self.colormap_combo.grid(row=3, column=1, columnspan=2, padx=5, pady=2, sticky='ew')
        self.colormap_combo.bind("<<ComboboxSelected>>", self.on_colormap_change)

        label(4, "Clip brightest (%):")
        self.clip_combo = ttk.Combobox(controls_frame_msi, textvariable=self.clip_percent,
                                       values=['0', '0.5', '1', '2', '5'], width=5, state='readonly')
        self.clip_combo.grid(row=4, column=1, columnspan=2, padx=5, pady=2, sticky='ew')
        self.clip_combo.bind("<<ComboboxSelected>>", self.on_clip_change)

        label(5, "Minimum:")
        self.intensity_lower_scale = slider(controls_frame_msi, self.on_intensity_range_change, from_=0, to=1000)
        self.intensity_lower_scale.grid(row=5, column=1, columnspan=2, padx=5, sticky='ew')
        label(6, "Maximum:")
        self.intensity_upper_scale = slider(controls_frame_msi, self.on_intensity_range_change, from_=0, to=1000)
        self.intensity_upper_scale.grid(row=6, column=1, columnspan=2, padx=5, sticky='ew')
        label(7, "Rotation (°):")
        self.rotation_slider = slider(controls_frame_msi, self.on_rotation_change, from_=0, to=360)
        self.rotation_slider.grid(row=7, column=1, columnspan=2, padx=5, sticky='ew')

        self.create_region_widgets(side_msi).pack(fill=tk.BOTH, expand=True, pady=(4, 0))

        # Spectrum Tab
        self.spectrum_tab = ttk.Frame(self.tab_control)
        self.tab_control.add(self.spectrum_tab, text='Mass Spectrum')
        self.spectrum_frame = ttk.Frame(self.spectrum_tab)

        # Spectrum Controls
        controls_frame_spectrum = ttk.LabelFrame(self.spectrum_tab, text='Spectrum Controls')
        # Placed before the plot, so that the controls stay visible in a small window
        controls_frame_spectrum.pack(side=tk.BOTTOM, padx=10, pady=10, fill=tk.X)
        self.spectrum_frame.pack(fill=tk.BOTH, expand=True)

        ttk.Checkbutton(controls_frame_spectrum, text="Show m/z Labels", variable=self.show_labels, command=self.on_label_toggle).grid(row=0, column=0, padx=5, pady=5)

        ttk.Label(controls_frame_spectrum, text="Peak Threshold:").grid(row=1, column=0, padx=5, pady=5)
        self.peak_threshold_slider = tk.Scale(controls_frame_spectrum, from_=0, to=10000, orient=tk.HORIZONTAL,
                                             label="Threshold", command=self.on_peak_threshold_change)
        self.peak_threshold_slider.grid(row=1, column=1, padx=5, pady=5, sticky='ew')
        self.peak_threshold_slider.set(self.peak_threshold_value)

        ttk.Label(controls_frame_spectrum, text="Plot Type:").grid(row=0, column=1, padx=5, pady=5)
        self.spectrum_plot_type_combo = ttk.Combobox(controls_frame_spectrum, textvariable=self.spectrum_plot_type,
                                                      values=['line', 'area', 'centroid'])
        self.spectrum_plot_type_combo.grid(row=0, column=2, padx=5, pady=5)
        self.spectrum_plot_type_combo.bind("<<ComboboxSelected>>", self.on_spectrum_plot_type_change)

        ttk.Button(controls_frame_spectrum, text="Reset Zoom", command=self.on_reset_zoom_clicked).grid(row=0, column=3, padx=5, pady=5)

        ttk.Label(controls_frame_spectrum, text="Label Color:").grid(row=2, column=0, padx=5, pady=5)
        self.label_color_combo = ttk.Combobox(controls_frame_spectrum, textvariable=self.label_color,
                                               values=['black', 'red', 'blue', 'green'])
        self.label_color_combo.grid(row=2, column=1, padx=5, pady=5)
        self.label_color_combo.bind("<<ComboboxSelected>>", self.on_peak_label_change)

        ttk.Label(controls_frame_spectrum, text="Label Size:").grid(row=2, column=2, padx=5, pady=5)
        self.label_fontsize_scale = tk.Scale(controls_frame_spectrum, from_=8, to=20, orient=tk.HORIZONTAL,
                                             label="Size", command=self.on_label_fontsize_change)
        self.label_fontsize_scale.grid(row=2, column=3, padx=5, pady=5, sticky='ew')
        self.label_fontsize_scale.set(self.label_fontsize.get())

        ttk.Label(controls_frame_spectrum, text="Label Props:").grid(row=3, column=0, padx=5, pady=5)
        self.peak_properties_combo = ttk.Combobox(controls_frame_spectrum, textvariable=self.peak_properties,
                                                  values=['m/z', 'm/z + intensity'])
        self.peak_properties_combo.grid(row=3, column=1, padx=5, pady=5)
        self.peak_properties_combo.bind("<<ComboboxSelected>>", self.on_peak_label_change)

        ttk.Label(controls_frame_spectrum, text="Baseline Corr:").grid(row=4, column=0, padx=5, pady=5)
        self.baseline_correction_combo = ttk.Combobox(controls_frame_spectrum, textvariable=self.baseline_correction,
                                                       values=['None', 'Detrend'])
        self.baseline_correction_combo.grid(row=4, column=1, padx=5, pady=5)
        self.baseline_correction_combo.bind("<<ComboboxSelected>>", self.on_preprocess_change)

        ttk.Label(controls_frame_spectrum, text="Noise Reduct:").grid(row=4, column=2, padx=5, pady=5)
        self.noise_reduction_combo = ttk.Combobox(controls_frame_spectrum, textvariable=self.noise_reduction,
                                                    values=['None', 'Savitzky-Golay'])
        self.noise_reduction_combo.grid(row=4, column=3, padx=5, pady=5)
        self.noise_reduction_combo.bind("<<ComboboxSelected>>", self.on_preprocess_change)

        # Peak Table Tab
        self.peak_table_tab = ttk.Frame(self.tab_control)
        self.tab_control.add(self.peak_table_tab, text='Peak Table')
        controls_frame_peaks = ttk.Frame(self.peak_table_tab)
        controls_frame_peaks.pack(padx=10, pady=10, fill=tk.X)
        ttk.Label(controls_frame_peaks, text="Peaks to list:").pack(side=tk.LEFT, padx=5)
        self.max_peaks_entry = ttk.Entry(controls_frame_peaks, width=7)
        self.max_peaks_entry.insert(0, "500")
        self.max_peaks_entry.pack(side=tk.LEFT, padx=5)
        for text, command in (("Find peaks", self.on_find_peaks),
                              ("Find similar to current image", self.on_find_similar),
                              ("Show image", self.on_peak_row_open), ("Save as CSV...", self.save_peak_table)):
            ttk.Button(controls_frame_peaks, text=text, command=command).pack(side=tk.LEFT, padx=5)
        self.peak_status_var = tk.StringVar(value="Click Find peaks to list the peaks in this file.")
        ttk.Label(self.peak_table_tab, textvariable=self.peak_status_var).pack(padx=10, anchor='w')
        tree_frame = ttk.Frame(self.peak_table_tab)
        tree_frame.pack(padx=10, pady=10, fill=tk.BOTH, expand=True)
        self.peak_tree = ttk.Treeview(tree_frame, columns=[key for key, _ in self.PEAK_COLUMNS], show='headings')
        for key, heading in self.PEAK_COLUMNS:
            self.peak_tree.heading(key, text=heading, command=lambda key=key: self.on_peak_heading_click(key))
            self.peak_tree.column(key, width=130, anchor='e')
        tree_scrollbar = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self.peak_tree.yview)
        self.peak_tree.configure(yscrollcommand=tree_scrollbar.set)
        tree_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.peak_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.peak_tree.bind('<Double-1>', self.on_peak_row_open)

        self.create_compare_tab()

        self.tab_control.pack(expand=1, fill="both")

    def run(self):
        """Run the Tkinter application."""
        self.root.mainloop()


def main():
    if sys.argv[1:2] == ["--self-test"]:
        sys.exit(self_test(MSIVisualizerTkinter, *sys.argv[2:]))
    visualizer = MSIVisualizerTkinter()
    if PACKAGED:
        show_errors(visualizer.root)
    check_for_update(visualizer, __version__)
    visualizer.run()


if __name__ == '__main__':
    main()
