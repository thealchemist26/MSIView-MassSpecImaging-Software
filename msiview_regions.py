"""Regions of interest: draw them on the ion image, and compare the ions in two of them."""
import json
import tkinter as tk
from pathlib import Path as FilePath
from tkinter import filedialog, messagebox, simpledialog, ttk

import numpy as np
import pandas as pd
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from matplotlib.patheffects import withStroke
from matplotlib.path import Path
from matplotlib.widgets import LassoSelector, RectangleSelector
from scipy.stats import rankdata

EVERYTHING_ELSE = "Everything else"
COLOURS = ("#ff4d4d", "#00e5ff", "#ff66ff", "#ffa31a", "#ffffff", "#66ff66")


def rotate_points(x, y, degrees, centre):
    """Rotate points around a centre. A negative angle undoes the rotation."""
    angle = np.radians(degrees)
    dx, dy = np.asarray(x) - centre[0], np.asarray(y) - centre[1]
    return dx * np.cos(angle) - dy * np.sin(angle) + centre[0], dx * np.sin(angle) + dy * np.cos(angle) + centre[1]


def compare_images(a, b):
    """Compare each ion image (one per column) between the pixels of region A and region B.

    'brighter' is the chance, in percent, that a random pixel of A is brighter than a
    random pixel of B, counting ties as half: 50 means no difference. It is the area
    under the ROC curve. There is no p-value on purpose: neighbouring pixels are not
    independent samples, so a p-value from pixels would look far too good
    (Cassese et al. 2016, doi:10.1021/acs.analchem.6b00672).
    """
    ranks = rankdata(np.concatenate([a, b]), axis=0)[:len(a)].sum(axis=0)
    brighter = 100 * (ranks - len(a) * (len(a) + 1) / 2) / (len(a) * len(b))
    mean_a, mean_b = a.mean(axis=0, dtype=float), b.mean(axis=0, dtype=float)
    with np.errstate(divide='ignore', invalid='ignore'):
        ratio = mean_a / mean_b  # Infinite if the ion is only in A, and empty if it is in neither
    return pd.DataFrame({'brighter': brighter, 'ratio': ratio, 'mean_a': mean_a, 'mean_b': mean_b,
                         'signal_a': 100 * np.mean(a > 0, axis=0), 'signal_b': 100 * np.mean(b > 0, axis=0)})


class RegionTools:
    """The part of the main window that handles regions."""
    COMPARE_COLUMNS = (('mz', 'm/z'), ('brighter', 'A brighter than B (%)'), ('ratio', 'Ratio A / B'),
                       ('mean_a', 'Mean in A'), ('mean_b', 'Mean in B'),
                       ('signal_a', 'Signal in A (%)'), ('signal_b', 'Signal in B (%)'))

    def create_region_widgets(self, parent):
        """Create the region list beside the image."""
        self.regions = []  # Each has a name, a colour, an outline in pixel coordinates and a mask of its pixels
        self.regions_saved = True
        self.region_selector = None
        self.region_shape = None
        self.comparison = None

        frame = ttk.LabelFrame(parent, text='Regions')
        buttons = ttk.Frame(frame)
        buttons.pack(fill=tk.X, padx=5, pady=2)
        self.draw_buttons = {}
        for shape, text in (('freehand', 'Draw freehand'), ('rectangle', 'Draw rectangle')):
            self.draw_buttons[shape] = ttk.Button(buttons, text=text, command=lambda shape=shape: self.on_draw_region(shape))
            self.draw_buttons[shape].pack(side=tk.LEFT, expand=True, fill=tk.X)
        self.region_status_var = tk.StringVar(value="Draw a region on the image.")
        ttk.Label(frame, textvariable=self.region_status_var, wraplength=290).pack(fill=tk.X, padx=5)
        buttons = ttk.Frame(frame)
        buttons.pack(side=tk.BOTTOM, fill=tk.X, padx=5, pady=2)
        for text, command in (("Rename", self.on_rename_region), ("Delete", self.on_delete_region),
                              ("Save...", self.save_regions), ("Load...", self.load_regions)):
            ttk.Button(buttons, text=text, command=command, width=8).pack(side=tk.LEFT, expand=True, fill=tk.X)
        self.region_tree = ttk.Treeview(frame, columns=('name', 'pixels', 'mean'), show='headings', height=4)
        for key, heading, width in (('name', 'Name', 120), ('pixels', 'Pixels', 60), ('mean', 'Mean of this ion', 110)):
            self.region_tree.heading(key, text=heading)
            self.region_tree.column(key, width=width, anchor='w' if key == 'name' else 'e')
        self.region_tree.pack(fill=tk.BOTH, expand=True, padx=5, pady=2)
        self.region_tree.bind('<Double-1>', self.on_rename_region)
        return frame

    def create_compare_tab(self):
        """Create the tab that compares two regions."""
        self.compare_tab = ttk.Frame(self.tab_control)
        self.tab_control.add(self.compare_tab, text='Compare Regions')
        controls = ttk.Frame(self.compare_tab)
        controls.pack(padx=10, pady=5, fill=tk.X)
        self.region_a, self.region_b = tk.StringVar(), tk.StringVar(value=EVERYTHING_ELSE)
        self.region_combos = []
        for label, variable in (("A:", self.region_a), ("B:", self.region_b)):
            ttk.Label(controls, text=label).pack(side=tk.LEFT, padx=5)
            combo = ttk.Combobox(controls, textvariable=variable, state='readonly', width=20)
            combo.pack(side=tk.LEFT, padx=5)
            self.region_combos.append(combo)
        for text, command in (("Compare", self.on_compare), ("Show image", self.on_compare_row_open),
                              ("Save as CSV...", self.save_comparison)):
            ttk.Button(controls, text=text, command=command).pack(side=tk.LEFT, padx=5)
        self.compare_status_var = tk.StringVar(value="Draw a region on the MSI Image tab first.")
        ttk.Label(self.compare_tab, textvariable=self.compare_status_var, wraplength=1000).pack(padx=10, anchor='w')

        tree_frame = ttk.Frame(self.compare_tab)
        self.compare_tree = ttk.Treeview(tree_frame, columns=[key for key, _ in self.COMPARE_COLUMNS],
                                         show='headings', height=9)
        for key, heading in self.COMPARE_COLUMNS:
            self.compare_tree.heading(key, text=heading, command=lambda key=key: self.on_compare_heading_click(key))
            self.compare_tree.column(key, width=140, anchor='e')
        scrollbar = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self.compare_tree.yview)
        self.compare_tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.compare_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.compare_tree.bind('<Double-1>', self.on_compare_row_open)
        tree_frame.pack(side=tk.BOTTOM, padx=10, pady=5, fill=tk.X)

        self.fig_compare = Figure(figsize=(8, 3), dpi=100, layout='constrained')
        self.canvas_compare = FigureCanvasTkAgg(self.fig_compare, master=self.compare_tab)
        self.canvas_compare.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=10)

    # Drawing

    def image_centre(self):
        """Return the point that the image is rotated around."""
        x, y = self.pixel_positions()
        return (np.max(x) + np.min(x)) / 2, (np.max(y) + np.min(y)) / 2

    def on_draw_region(self, shape):
        """Start drawing a region. Clicking the same button again stops it."""
        if self.parser is None:
            messagebox.showerror("Error", "Open an imzML file first.")
            return
        self.region_shape = None if self.region_shape == shape else shape
        self.start_selector()

    def start_selector(self):
        """Attach the drawing tool to the current image. The image is redrawn often, which removes it."""
        if self.region_selector is not None:
            self.region_selector.set_active(False)
            self.region_selector.disconnect_events()
            self.region_selector = None
        axes = self.fig_msi.axes[0]
        style = dict(color='white', linewidth=2, path_effects=[withStroke(linewidth=4, foreground='black')])
        if self.region_shape == 'freehand':
            self.region_selector = LassoSelector(axes, self.finish_soon, props=style, button=1)
        elif self.region_shape == 'rectangle':
            def finish(press, release):
                left, right, low, high = self.region_selector.extents
                self.finish_soon([(left, low), (right, low), (right, high), (left, high)])
            self.region_selector = RectangleSelector(axes, finish, useblit=True, button=1,
                                                     props=dict(facecolor='none', edgecolor='white', linewidth=2))
        self.region_status_var.set({
            'freehand': "Hold the mouse button and draw around the region.",
            'rectangle': "Drag from one corner to the opposite corner.",
            None: "Draw a region on the image."}[self.region_shape])

    def finish_soon(self, points):
        """Finish once the drawing tool is done with the mouse event, because it restores the old image last."""
        self.root.after_idle(self.finish_region, points)

    def finish_region(self, points):
        """Turn a finished drawing into a region."""
        self.region_shape = None
        points = np.asarray(points, dtype=float)
        added = False
        if len(points) >= 3:
            outline = rotate_points(points[:, 0], points[:, 1], -self.current_rotation_angle.get(), self.image_centre())
            number = 1
            while any(region['name'] == f"Region {number}" for region in self.regions):
                number += 1
            added = self.add_region(f"Region {number}", np.column_stack(outline))
        self.update_plot()
        if not added:
            self.region_status_var.set("No pixels were inside that shape. Please draw it again.")

    def add_region(self, name, outline):
        """Add a region that covers every pixel whose centre is inside the outline. False if there are none."""
        mask = Path(outline).contains_points(np.column_stack(self.pixel_positions()))
        if not mask.any():
            return False
        used = [region['colour'] for region in self.regions]
        colour = min(COLOURS, key=used.count)  # The first colour that is used least
        self.regions.append({'name': name, 'colour': colour, 'outline': np.asarray(outline), 'mask': mask})
        self.regions_saved = False
        self.on_regions_changed()
        return True

    def draw_regions(self, axes, intensity):
        """Draw the outlines on the ion image, and update the mean of this ion in the list."""
        axes.autoscale(False)  # Keep the image the same size when an outline reaches past its edge
        selected = self.region_tree.selection()
        self.region_tree.delete(*self.region_tree.get_children())
        for index, region in enumerate(self.regions):
            x, y = rotate_points(*region['outline'].T, self.current_rotation_angle.get(), self.image_centre())
            outline = [withStroke(linewidth=4, foreground='black')]
            axes.plot(np.append(x, x[0]), np.append(y, y[0]), color=region['colour'], linewidth=2, path_effects=outline)
            axes.annotate(region['name'], (x[np.argmin(y)], y.min()), xytext=(0, 4), textcoords='offset points',
                          ha='center', color=region['colour'], fontweight='bold', path_effects=outline)
            self.region_tree.insert('', tk.END, iid=str(index), values=(
                region['name'], int(region['mask'].sum()), f"{intensity[region['mask']].mean(dtype=float):.4g}"))
        self.region_tree.selection_set([item for item in selected if int(item) < len(self.regions)])

    # The list of regions

    def on_regions_changed(self):
        """Update the choices for comparing, and drop a comparison that may no longer be true."""
        names = [region['name'] for region in self.regions]
        for combo, extra in zip(self.region_combos, ([], [EVERYTHING_ELSE])):
            combo['values'] = names + extra
        if self.region_a.get() not in names:
            self.region_a.set(names[0] if names else '')
        if self.region_b.get() not in names:
            self.region_b.set(EVERYTHING_ELSE)
        self.clear_comparison("Choose two regions, then click Compare." if names
                              else "Draw a region on the MSI Image tab first.")

    def clear_regions(self):
        self.regions = []
        self.regions_saved = True
        self.region_shape = None
        self.on_regions_changed()

    def selected_region(self):
        """Return the region that is selected in the list, or the only one."""
        selected = self.region_tree.selection()
        if selected:
            return self.regions[int(selected[0])]
        if len(self.regions) == 1:
            return self.regions[0]
        messagebox.showerror("Error", "Select a region in the list first.")
        return None

    def on_rename_region(self, event=None):
        """Ask for a new name for the selected region."""
        if event is not None and not self.region_tree.identify_row(event.y):
            return
        region = self.selected_region()
        if region is None:
            return
        name = (simpledialog.askstring("Rename region", "Name:", initialvalue=region['name'], parent=self.root) or '').strip()
        if not name or name == region['name']:
            return
        if name == EVERYTHING_ELSE or any(other['name'] == name for other in self.regions):
            messagebox.showerror("Error", f"The name \"{name}\" is already used.")
            return
        for variable in (self.region_a, self.region_b):
            if variable.get() == region['name']:
                variable.set(name)
        region['name'] = name
        self.regions_saved = False
        self.on_regions_changed()
        self.update_plot()

    def on_delete_region(self):
        """Delete the selected region."""
        region = self.selected_region()
        if region is not None:
            self.regions = [other for other in self.regions if other is not region]
            self.regions_saved = not self.regions
            self.on_regions_changed()
            self.region_tree.selection_set([])
            self.update_plot()

    def save_regions(self):
        """Save the outlines, so that the regions can be used again."""
        if not self.regions:
            messagebox.showerror("Error", "Draw a region first.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json", filetypes=[("MSIView regions", "*.json"), ("All files", "*.*")],
            initialfile=f"{FilePath(self.file_path).stem}_regions.json", title="Save Regions As")
        if not path:
            return
        content = {'file': FilePath(self.file_path).name, 'regions': [
            {'name': region['name'], 'outline': region['outline'].round(4).tolist()} for region in self.regions]}
        try:
            FilePath(path).write_text(json.dumps(content, indent=1, ensure_ascii=False), encoding='utf-8')
            self.regions_saved = True
            self.region_status_var.set(f"Saved {len(self.regions)} region(s).")
        except OSError as e:
            messagebox.showerror("Save Error", f"Error saving regions: {e}")

    def load_regions(self):
        """Add the regions from a file to the current image."""
        if self.parser is None:
            messagebox.showerror("Error", "Open an imzML file first.")
            return
        path = filedialog.askopenfilename(title="Load Regions",
                                          filetypes=[("MSIView regions", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            content = json.loads(FilePath(path).read_text(encoding='utf-8'))
            loaded = [(str(region['name']), np.array(region['outline'], dtype=float)) for region in content['regions']]
            if any(outline.ndim != 2 or outline.shape[1] != 2 or len(outline) < 3 or not np.isfinite(outline).all()
                   for _, outline in loaded):
                raise ValueError("an outline is damaged")
        except (OSError, ValueError, KeyError, TypeError) as e:
            messagebox.showerror("Error", f"This is not an MSIView regions file: {e}")
            return
        nothing_unsaved = self.regions_saved
        outside = 0
        for name, outline in loaded:
            unique, number = name, 2
            while unique == EVERYTHING_ELSE or any(region['name'] == unique for region in self.regions):
                unique, number = f"{name} ({number})", number + 1
            outside += not self.add_region(unique, outline)
        self.regions_saved = nothing_unsaved
        self.update_plot()
        message = f"Loaded {len(loaded) - outside} region(s)."
        if outside:
            message += f" {outside} did not fit on this image."
        if content.get('file') not in (None, FilePath(self.file_path).name):
            message += f" They were drawn on {content['file']}."
        self.region_status_var.set(message)

    # Comparing

    def clear_comparison(self, message):
        """Empty the comparison, because it no longer matches the regions or settings."""
        self.comparison = None
        self.compare_tree.delete(*self.compare_tree.get_children())
        self.compare_status_var.set(message)
        self.fig_compare.clf()
        self.canvas_compare.draw_idle()

    def on_compare(self):
        """Compare the average spectra and the ions of regions A and B."""
        masks = {region['name']: region['mask'] for region in self.regions}
        name_a, name_b = self.region_a.get(), self.region_b.get()
        if name_a not in masks:
            messagebox.showerror("Error", "Draw a region on the MSI Image tab first.")
            return
        if name_a == name_b:
            messagebox.showerror("Error", "Choose two different regions.")
            return
        a = masks[name_a]
        b = ~a if name_b == EVERYTHING_ELSE else masks[name_b]
        shared = a & b  # A pixel in both regions says nothing about how they differ
        a, b = np.flatnonzero(a & ~shared), np.flatnonzero(b & ~shared)
        if not a.size or not b.size:
            messagebox.showerror("Error", "One of the regions has no pixels of its own to compare.")
            return
        self.compare_status_var.set("Comparing...")
        self.root.update_idletasks()
        # Both regions count equally when finding peaks, so an ion that is only in a small region is not missed.
        pixels = np.concatenate([a, b])
        weights = np.concatenate([np.full(a.size, 1 / a.size), np.full(b.size, 1 / b.size)])
        mz = self.find_peaks_in_pixels(pixels, weights)
        if not mz.size:
            self.clear_comparison("There is no signal in these regions.")
            return
        images = self.generate_images(mz, self.normalize.get(), pixels)
        table = compare_images(images[:a.size], images[a.size:])
        table.insert(0, 'mz', mz)
        self.comparison = {'table': table, 'a': name_a, 'b': name_b, 'sizes': (a.size, b.size)}
        self.compare_sort = ('brighter', None)
        self.fill_compare_table()
        self.draw_comparison(a, b)
        note = f" {np.count_nonzero(shared)} pixels in both regions were left out." if shared.any() else ""
        self.compare_status_var.set(
            f"A: {name_a}, {a.size} pixels. B: {name_b}, {b.size} pixels.{note} The ions that differ most are first; "
            "50% means no difference. Double-click an ion to see its image.")

    def draw_comparison(self, a, b):
        """Draw the average spectrum of A upwards and that of B downwards."""
        self.fig_compare.clf()
        axes = self.fig_compare.add_subplot(111)
        for pixels, sign, colour, name in ((a, 1, '#1f77b4', f"A: {self.comparison['a']}"),
                                           (b, -1, '#d62728', f"B: {self.comparison['b']}")):
            mz, intensity = self.calculate_average_spectrum_with_progress(pixels=pixels, normalize=self.normalize.get())
            sticks = np.zeros((mz.size, 2, 2))
            sticks[:, :, 0] = mz[:, None]
            sticks[:, 1, 1] = sign * intensity
            axes.add_collection(LineCollection(sticks, colors=colour, linewidths=1, label=name))
        axes.autoscale_view()
        axes.axhline(0, color='black', linewidth=0.8)
        axes.yaxis.set_major_formatter(lambda value, position: f"{abs(value):.3g}")
        axes.set_xlabel('m/z')
        axes.set_ylabel('Share of total signal' if self.normalize.get() else 'Mean intensity')
        axes.legend(loc='upper right', fontsize=9)
        self.canvas_compare.draw()

    def fill_compare_table(self):
        """Show the comparison in the chosen order. At first, the largest differences in either direction come first."""
        column, descending = self.compare_sort
        table = self.comparison['table']
        if descending is None:
            table = table.iloc[np.argsort(-np.abs(table['brighter'].to_numpy() - 50), kind='stable')]
        else:
            table = table.sort_values(column, ascending=not descending, kind='stable')
        self.comparison['table'] = table
        self.compare_tree.delete(*self.compare_tree.get_children())
        for row in table.itertuples():
            ratio = 'only in A' if np.isinf(row.ratio) else '' if np.isnan(row.ratio) else f"{row.ratio:.3g}"
            self.compare_tree.insert('', tk.END, iid=str(row.Index), values=(
                f"{row.mz:.4f}", f"{row.brighter:.1f}", 'only in B' if row.ratio == 0 else ratio,
                f"{row.mean_a:.4g}", f"{row.mean_b:.4g}", f"{row.signal_a:.1f}", f"{row.signal_b:.1f}"))

    def on_compare_heading_click(self, column):
        """Sort by a column. A second click reverses the order."""
        if self.comparison is None:
            return
        same = self.compare_sort[0] == column and self.compare_sort[1] is not None
        self.compare_sort = (column, not self.compare_sort[1] if same else column != 'mz')
        self.fill_compare_table()

    def on_compare_row_open(self, event=None):
        """Show the image of the selected ion."""
        selected = self.compare_tree.selection()
        if selected and self.comparison is not None:
            self.set_current_mz(float(self.comparison['table'].loc[int(selected[0]), 'mz']))
            self.tab_control.select(self.msi_tab)

    def save_comparison(self):
        """Save the comparison as a CSV file, with the settings that produced it."""
        if self.comparison is None:
            messagebox.showerror("Error", "Click Compare first.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", title="Save Comparison As",
                                            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if not path:
            return
        table = self.comparison['table'].rename(columns=dict(self.COMPARE_COLUMNS))
        for letter, size in zip('ab', self.comparison['sizes']):
            table[f"Region {letter.upper()}"] = self.comparison[letter]
            table[f"Pixels in {letter.upper()}"] = size
        table['m/z window'] = f"±{self.mz_window:g} {self.mz_window_unit.get()}"
        table['TIC normalized'] = self.normalize.get()
        try:
            table.to_csv(path, index=False, encoding='utf-8-sig')
            messagebox.showinfo("Save Successful", f"Comparison saved to {path}")
        except OSError as e:
            messagebox.showerror("Save Error", f"Error saving comparison: {e}")
