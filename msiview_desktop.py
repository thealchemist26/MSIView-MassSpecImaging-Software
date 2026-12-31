"""What the downloadable app needs: sample data, the update message and a self-test."""
import json
import re
import sys
import tempfile
import threading
import tkinter as tk
import traceback
import urllib.request
import webbrowser
import zipfile
from pathlib import Path
from tkinter import messagebox, ttk

REPOSITORY = "thealchemist26/MSIView-MassSpecImaging-Software"
LATEST_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
DOWNLOAD_PAGE = f"https://github.com/{REPOSITORY}/releases/latest"
HELP_PAGE = f"https://github.com/{REPOSITORY}#readme"
PACKAGED = getattr(sys, "frozen", False)  # True in the downloaded app, False when run with Python
FOLDER = Path(__file__).resolve().parent


def sample_file():
    """Unpack the simulated fingermark into the temporary folder and return the path of its imzML file."""
    folder = Path(tempfile.gettempdir()) / "MSIView-sample"
    with zipfile.ZipFile(FOLDER / "examples" / "sample_fingermark.zip") as archive:
        for item in archive.infolist():
            path = folder / item.filename
            # An unpacked file may be in use by another MSIView window, so keep it if it is complete.
            if not path.exists() or path.stat().st_size != item.file_size:
                archive.extract(item, folder)
    return str(folder / "sample_fingermark.imzml")


def version_number(text):
    """'v1.10.2' gives (1, 10, 2), so that 1.10 counts as newer than 1.9."""
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text.strip())
    if not match:
        raise ValueError(f"not a version: {text!r}")
    numbers = [int(part) for part in match[1].split(".")]
    while numbers and not numbers[-1]:
        numbers.pop()
    return tuple(numbers)


def newer_version(current, opener=urllib.request.urlopen):
    """Return the latest released version if it is newer than this one. Without a connection, return None."""
    try:
        request = urllib.request.Request(LATEST_URL, headers={"User-Agent": f"MSIView/{current}"})
        with opener(request, timeout=10) as response:
            latest = json.load(response)["tag_name"]
        return latest if version_number(latest) > version_number(current) else None
    except Exception:
        return None  # An update message is never worth an error


def check_for_update(app, current, find=newer_version):
    """Look for a newer version in the background, and show a link to it at the top of the window."""
    found = []
    thread = threading.Thread(target=lambda: found.append(find(current)), daemon=True)

    def show_when_ready():
        if thread.is_alive():
            app.root.after(500, show_when_ready)
        elif found and found[0]:
            bar = tk.Frame(app.root, bg="#fff4ce")
            tk.Label(bar, text=f"MSIView {found[0]} is available. You have v{current}.", bg="#fff4ce", fg="black").pack(
                side="left", padx=8, pady=4)
            ttk.Button(bar, text="Download", command=lambda: webbrowser.open(DOWNLOAD_PAGE)).pack(side="left")
            ttk.Button(bar, text="Later", command=bar.destroy).pack(side="left", padx=4)
            bar.pack(side="top", fill="x", before=app.tab_control)
            app.update_bar = bar

    thread.start()
    show_when_ready()


def show_errors(root):
    """The downloaded app has no terminal, so show unexpected errors in a window that can be copied from."""
    def report(kind, error, trace):
        details = "".join(traceback.format_exception(kind, error, trace))
        print(details)
        messagebox.showerror("Unexpected error", (
            f"Something went wrong. To report it, press Ctrl+C now and paste the text into an issue at "
            f"https://github.com/{REPOSITORY}/issues\n\n{details[-1500:]}"))
    root.report_callback_exception = report


def self_test(start, folder):
    """Open the sample data, find its matching ions and compare a region in the real window. Used to check each download.

    Writes result.txt, and a picture of each tab if the screen can be read. Returns 0 if all went well.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    log, failed = [], [True]
    messagebox.showerror = lambda title, text="", **options: log.append(f"error window: {title}: {text}")
    app = start()

    def fail(*args):
        log.append("FAILED\n" + "".join(traceback.format_exception(*args)))
        app.root.quit()

    app.root.report_callback_exception = fail

    def work():
        log.append(f"window: {app.root.winfo_width()} x {app.root.winfo_height()} on a screen of "
                   f"{app.root.winfo_screenwidth()} x {app.root.winfo_screenheight()}")
        app.load_sample()
        app.set_current_mz(283.264)
        app.on_find_peaks()
        app.on_find_similar()
        best = sorted(round(float(mz), 2) for mz in app.peak_table.mz[:4])
        log.append(f"{len(app.parser.coordinates)} pixels, ions with the same ridges: {best}")
        app.add_region("Contaminant", [(40, 15), (56, 15), (56, 30), (40, 30)])
        app.on_compare()
        differs = round(float(app.comparison["table"].mz.iloc[0]), 2)
        log.append(f"ion that differs most in the contaminated region: {differs}")
        failed[0] = best != [255.23, 281.25, 283.26, 311.3] or differs != 205.12 or any(line.startswith("error window") for line in log)
        app.root.after(300, picture, 0)

    def picture(tab):
        """Tabs are drawn when first shown, so give each one a moment."""
        if tab:
            try:
                from PIL import ImageGrab
                ImageGrab.grab().save(folder / f"tab{tab}.png")
            except Exception as error:
                log.append(f"no picture: {error}")
        if tab == len(app.tab_control.tabs()):
            app.root.quit()
            return
        app.tab_control.select(tab)
        app.root.after(1000, picture, tab + 1)

    app.root.after(500, work)
    app.root.after(120_000, app.root.quit)
    app.root.mainloop()
    (folder / "result.txt").write_text("\n".join(log + ["FAILED" if failed[0] else "PASSED"]), encoding="utf-8")
    return int(failed[0])
