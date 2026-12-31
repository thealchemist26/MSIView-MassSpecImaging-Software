###  MSIView v1.6 (beta)

**A free, open-source viewer for mass spectrometry imaging.** Open an imzML file, see where each ion is, and find other ions with the same pattern. It is made for MALDI and DESI images.

![MSIView in use: opening a fingermark image, listing its peaks and finding ions with the same ridge pattern](docs/msiview-demo.gif)

*MSIView v1.4 showing part of a real fingermark, measured by MALDI at 25 µm per pixel.*

###  What it does

- **Ion images** for any m/z, with an adjustable window in Da or ppm
- **Peak table** that ranks peaks by how clear a pattern their images have, and saves to CSV
- **Similar ions**: pick an image and find the other peaks that match it
- **Regions**: draw areas on the image, compare their spectra and list the ions that differ
- **Average spectrum** with peak labels; click a peak to see its image
- **Image controls**: colour maps, contrast, rotation and TIC normalization

###  Download for Windows

**[Download MSIView (beta)](https://github.com/thealchemist26/MSIView-MassSpecImaging-Software/releases/latest/download/MSIView-Setup.exe)**

1. Open the downloaded file and follow the steps. You don't need Python or an administrator password.
2. Open **MSIView** from the Start menu.
3. Choose **File > Open** and pick an `.imzml` file. Its `.ibd` file must be in the same folder and have the same name.

It needs 64-bit Windows 10 or 11. If you can't install software on your computer, download the [portable version](https://github.com/thealchemist26/MSIView-MassSpecImaging-Software/releases/latest/download/MSIView-portable.zip), unzip it and open `MSIView.exe`.

####  Windows warning

Windows may say **"Windows protected your PC"**, because this app is new and is not signed yet. Click **More info**, then **Run anyway**. If there is no **Run anyway** button, your organisation or the Smart App Control setting in Windows 11 blocks unsigned apps. Ask your IT team, or [run it with Python](#run-with-python). Download MSIView only from this page.

####  Good to know

- **This is a beta.** Check important results, and please [report problems](https://github.com/thealchemist26/MSIView-MassSpecImaging-Software/issues).
- **Internet use:** when it opens, MSIView asks GitHub whether there is a newer version. Your imaging data stay on your computer.

**No data yet?** Choose **File > Open Sample Data**. It is a simulated fingermark, not a measurement. Try m/z 283.264 for the ridges and m/z 205.123 for a contaminant on one part of the print. Draw a region around the contaminant and compare it with everything else to see how that ion stands out.

###  Run with Python

On Mac or Linux, or if you prefer Python on Windows, you need [Python 3](https://www.python.org/downloads/) with Tk. The Windows and Mac installers from python.org include it. On Ubuntu or Debian, install it with `sudo apt install python3-tk`.

1. [Download the code](https://github.com/thealchemist26/MSIView-MassSpecImaging-Software/archive/refs/heads/main.zip) and unzip it.
2. Open a terminal in the unzipped folder and run:

   ```
   pip install -r requirements.txt
   python msiview.py
   ```

Jupyter is no longer needed. Earlier versions are kept in [`older_versions`](older_versions).

###  What's new in v1.6

**Compare regions of an image**

- **Draw regions** on the ion image, freehand or as rectangles. The list beside the image shows each region's size and the mean intensity of the current ion. You can rename regions, and save them to use again.
- **Compare two regions**, or one region with everything else, on the new `Compare Regions` tab. It shows both average spectra, one up and one down, and lists the ions that differ most. You can sort the list, double-click an ion to see its image, and save the list as a CSV file.
- **A brighter than B (%)** is the chance that a random pixel in A is brighter than a random pixel in B. 50% means no difference, and values near 100% or 0% mean the ion separates the regions well.
- **Why there is no p-value:** neighbouring pixels are not independent samples, so testing pixels against each other [finds too many differences](https://pubmed.ncbi.nlm.nih.gov/27180608/). To test a real difference, compare several separate samples.

**Better for small screens**

- The image controls are now beside the image, so the image is larger on a laptop.

Images, average spectra and the peak table are calculated as in v1.5.

###  What's new in v1.5

**New**

- **MSIView is now a normal program.** On Windows, install it and open it from the Start menu, without Python or Jupyter. Elsewhere, start it with `python msiview.py`.
- **Open Sample Data**, in the **File** menu, opens a simulated fingermark.
- **Update message.** When a newer version is out, a bar at the top of the window links to it.

**Fixed**

- If the `.ibd` file is missing, MSIView now says so. v1.4 said "list index out of range".
- On Linux, the file window also shows files ending in `.imzML`.
- The spectrum controls stay visible in a small window.

Images, spectra and peak tables are calculated as in v1.4.

###  What's new in v1.4

**Find the peaks that matter**

- **The Peak Table works.** Click `Find peaks` to list the strongest peaks in the whole file. Click a heading to sort, double-click a peak to see its image, and save the table as a CSV file.
- **Spatial structure score.** Every peak is scored by how much of a pattern its image has: about 0 for random noise, up to 1. Stripes from single scan lines score low, because rows and columns are scored separately and the lower value is kept (Moran's I).
- **Find similar images.** Pick an ion, then click `Find similar to current image` to rank all listed peaks by how closely their images match it. This uses cosine similarity after median thresholding, which agreed well with expert rankings in [Ovchinnikova et al. 2020](https://doi.org/10.1093/bioinformatics/btaa085).
- **Peaks in window.** This column shows when an ion image mixes more than one peak, so you know to narrow the m/z window.

**Better images**

- **Adjustable m/z window**, in Da or ppm. It was fixed at ±0.1 Da, which is still the starting value. For high-resolution data, try ±15 ppm. Press Enter after typing a value.
- **Bright pixels no longer hide the rest of the image.** The colour scale leaves out the brightest 1% of pixels that have a signal. Those pixels are drawn in the top colour, and the colour bar ends in a point when this happens. Set `Clip brightest (%)` to 0 for the v1.3 behaviour.
- The image title shows the exact m/z and window.

The table lists 500 peaks at first. In very large files, fewer may be listed, to keep memory use near 500 MB. Similarity compares patterns only, so it does not identify a compound.

###  What's new in v1.3

These problems showed up when v1.2 was tested on a real 80 x 80 pixel MALDI imaging file.

- **Images are now the right way up.** The first row (y = 1) is at the top. v1.1 and v1.2 drew images upside down, so compare with care against images saved from them. v1.0 drew them the right way up.
- Each pixel is drawn at its true size and position. Earlier versions drew markers that covered neighbouring pixels in larger images.
- Pixels missing from the file are left empty instead of being covered by their neighbours.
- The m/z range covers every pixel. Earlier versions used only the first pixel, so some m/z values could not be selected.
- The viewer starts on the strongest peak, so the first image is not empty.
- Clicking the spectrum selects the tallest peak near the click, even when zoomed out.
- The m/z slider moves in steps of at most 0.1, so narrow peaks are no longer skipped.
- The peak threshold slider reaches the height of the strongest peak.

###  What's new in v1.2

**Fixes that change results**

- Pixels above the maximum intensity stay at the top of the colour scale. In v1.1 they were blanked.
- The average spectrum now counts every pixel, so peaks present in only some pixels have lower average intensities than in v1.1.
- When m/z values vary between pixels, the average groups values within 10 ppm.
- Typed and clicked m/z values are used exactly. In v1.1 they were rounded to the slider step, which could show the wrong image.
- The intensity range updates when the m/z changes.

**Fixes to controls**

- Peak label controls no longer raise an error.
- Clicking the spectrum shows the image for that m/z.
- The `greys` and `electric` colormap errors are fixed. `electric` has been removed.
- The viewer starts at the middle of the m/z range.

**Speed and testing**

- Rotating or recolouring an image no longer re-reads the file.
- Tests on a small synthetic imzML file are in `tests`.

###  Version history

| Version | File | Changes |
| --- | --- | --- |
| v1.6 (beta) | `msiview.py` | Regions of interest, comparison of two regions, and controls beside the image |
| v1.5 (beta) | `older_versions/MSIView1.5` | Normal program with a Windows download, sample data in the File menu, and an update message |
| v1.4 (beta) | `older_versions/MSIView1.4.ipynb` | Peak table, spatial structure score, similar images, adjustable m/z window and contrast |
| v1.3 (beta) | `older_versions/MSIView1.3.ipynb` | Fixes listed above |
| v1.2 (beta) | `older_versions/MSIView1.2.ipynb` | Image scaling, average spectrum and control fixes listed above |
| v1.1 (beta) | `older_versions/MSIView1.1.ipynb` | Separate window for the software |
| v1.0 (beta) | `older_versions/MSIView1.0.ipynb` | First version |

###  About

MSIView is a Python program that provides an interactive visualization tool for Mass Spectrometry Imaging (MSI) data. It combines GUI controls with real-time visualization capabilities to help researchers analyze MSI data through both spatial and spectral views.

###  System Architecture

The MSIView implements a modular architecture with clear separation of concerns between data processing, visualization, and user interface components. Here's the high-level architecture:

This is a comprehensive documentation for the Mass Spectrometry Imaging (MSI) Visualizer, a sophisticated tool for analyzing and visualizing mass spectrometry imaging data. The visualizer provides an interactive interface for exploring MSI data through both spatial and spectral views.

###  Overview

The MSIVisualizer class creates an interactive visualization environment that combines:

- Spatial visualization of MSI data
- Mass spectrum analysis
- Peak detection and labeling
- Data preprocessing capabilities
- Interactive controls for real-time exploration
- Separate windowed GUI for operation of software (v1.1 New Feature)

Let's visualize the architecture and data flow:
```mermaid
flowchart TD
    subgraph Input["Input Processing"]
        File["imzML File"] --> Parser["ImzMLParser"]
        Parser --> Data["Raw MSI Data"]
    end

    subgraph Controls["Interactive Controls"]
        direction TB
        MZ["m/z Controls"]
        Pre["Preprocessing"]
        Vis["Visualization"]
        
        MZ -->|"Updates"| Plot
        Pre -->|"Applies"| Data
        Vis -->|"Configures"| Plot
    end

    subgraph Processing["Data Processing"]
        direction TB
        Norm["Normalization"]
        Filter["Noise Reduction"]
        Peak["Peak Detection"]
    end

    subgraph Output["Visualization"]
        direction TB
        Plot["Interactive Plot"]
        Spec["Spectrum View"]
        Table["Peak Table"]
    end

    Data --> Processing
    Processing --> Plot
    Processing --> Spec
    Processing --> Table

    classDef input fill:#e1f5fe,stroke:#01579b,stroke-width:2px,color:#000
    classDef control fill:#fff3e0,stroke:#e65100,stroke-width:2px,color:#000
    classDef process fill:#f3e5f5,stroke:#4a148c,stroke-width:2px,color:#000
    classDef output fill:#e8f5e9,stroke:#1b5e20,stroke-width:2px,color:#000

    class File,Parser,Data input
    class MZ,Pre,Vis control
    class Norm,Filter,Peak process
    class Plot,Spec,Table output
```


The diagram above illustrates the visualizer's architecture, where:

- Blue components handle input data processing
- Orange sections represent user controls that drive the visualization
- Purple shows the data processing pipeline
- Green indicates the final visualization outputs

The Processing section feeds into all visualization components, allowing real-time updates as users adjust controls. The bidirectional arrows between Controls and Plot indicate that user interactions immediately update the visualization, while the plot itself provides feedback through hover information and click events.

###  Component Overview

####  Input Processing

- Handles imzML file selection and parsing
- Manages file size and coordinate information
- Provides progress tracking during loading

####  Interactive Controls

1. **m/z Controls**

   - Slider for selecting specific m/z values
   - Text input for precise m/z entry
   - Normalization toggle for TIC (Total Ion Current)


2. **Preprocessing Options**

   - Baseline correction (detrend)
   - Noise reduction (Savitzky-Golay filter)
   - Intensity range adjustment


3. **Visualization Settings**

   - Colormap selection
   - Image rotation control
   - Peak labeling customization



####  Visualization Components

1. **MSI Image View**

   - Interactive heatmap showing spatial distribution
   - Real-time updates based on m/z selection
   - Supports rotation and intensity scaling


2. **Mass Spectrum View**

   - Displays average mass spectrum
   - Multiple plot types (line, area, centroid)
   - Interactive peak detection and labeling


3. **Peak Table**

   - Lists the strongest peaks in the file
   - Scores the spatial structure of each image and its similarity to the current one
   - Supports sorting and CSV export



###  Key Features

1. **Data Processing**

   ```python
   def window_half_width(self, mz_value):
       """Return the half-width of the m/z window in Da at this m/z."""
       if self.mz_window_unit.get() == 'ppm':
           return mz_value * self.mz_window * 1e-6
       return self.mz_window
   ```

   `generate_images` adds up the intensities inside this window for every pixel, for one or many m/z values in a single pass over the file.


2. **Peak Detection**

   ```python
   def find_peaks_in_view(self):
       """Finds peaks in the average spectrum that are within the current x-axis range."""
       current_xaxis_range = self.spectrum_fig.layout.xaxis.range
       mask = (self.full_mz >= current_xaxis_range[0]) & (self.full_mz <= current_xaxis_range[1])
       mz_in_view = self.full_mz[mask]
       intensity_in_view = self.avg_intensity[mask]

       if not mz_in_view.size:
           return []

       peak_indices = find_peaks(intensity_in_view, height=self.peak_threshold_value)[0]
       peaks = []
       for index in peak_indices:
           peak_mz = mz_in_view[index]
           peak_intensity = intensity_in_view[index]
           peaks.append((peak_mz, peak_intensity))

       return peaks
   ```



###  Usage Guide

1. **Initialization**

   ```python
   visualizer = MSIVisualizerTkinter()
   visualizer.run()
   ```

2. **Basic Navigation**

   - Use the m/z slider or text input to explore different mass-to-charge ratios
   - Toggle TIC normalization for relative intensity comparison
   - Adjust colormap and rotation for optimal visualization


3. **Spectrum Analysis**

   - Click on peaks in the spectrum view to jump to specific m/z values
   - Use the peak threshold slider to adjust peak detection sensitivity
   - Customize peak labels through the dropdown menus


4. **Data Processing**

   - Apply baseline correction for drift removal
   - Use noise reduction for signal smoothing
   - Adjust intensity ranges for better visualization


###  Customization Options

1. **Peak Labeling**

   - Color selection (black, red, blue, green)
   - Font size adjustment (8-20 points)
   - Label content options (m/z, m/z + intensity)

   ![image](https://github.com/user-attachments/assets/8e3c1a1f-39dc-4450-b038-a63c883dcaea)


2. **Visualization Settings**

   - Colormap selection (Viridis, Plasma, Rainbow, etc.)
   - Image rotation (0-360 degrees)
   - Plot type selection (line, area, centroid)

   ![image](https://github.com/user-attachments/assets/06eefd2a-5271-48cc-ba1e-0e0ecf3aeb0f)


###  Error Handling

The visualizer includes comprehensive error handling:

- File loading validation
- Spectrum processing error recovery
- Graceful handling of invalid inputs
- Progress tracking with error reporting

![image](https://github.com/user-attachments/assets/811f41b7-aad1-4166-aaf0-4c24efd5d26e)


This documentation provides a comprehensive guide to using the MSIVisualizer for mass spectrometry imaging data analysis. The interactive nature of the tool, combined with its robust error handling and extensive customization options, makes it an effective platform for MSI data exploration and analysis.


###  Requirements

- Python 3 with Tk
- The packages in [`requirements.txt`](requirements.txt)


###  Known Limitations

1. Memory usage can be high for large datasets
2. Performance may vary depending on system specifications
3. Some features may require optimization for very large files

###  Troubleshooting

1. If file loading fails:
   - Verify imzML file format
   - Check file permissions
   - Ensure sufficient memory


2. If visualization is slow:
   - Try reducing the intensity range
   - Consider using a smaller dataset
   - Check system resources

###  Examples of MSIview Visualisation 

Example of MSI (showing a 1000 ng/mL spot of clozapine) Imaged on the SELECT SERIES MALDI MRT 

![newplot](https://github.com/user-attachments/assets/51691e6b-c2c1-46a5-9629-d37a83e3e740)


Example of the average spectra showing the clozapine peak at m/z 327.14 

![newplot (5)](https://github.com/user-attachments/assets/744a7e81-ab85-46c2-a844-1afa3012c5b9)


Example of MSI visualisation of fingermark section showing the ridges at 25 x 25 micron resolution Imaged on the SELECT SERIES MALDI MRT 

![newplot (2)](https://github.com/user-attachments/assets/3cc7b225-874b-4639-9fc0-48856864c26b)

Example of MSI visualisation of fingermark  showing the ridges contaminated with Diazepam (m/z 285.07) at 50 x 50 micron resolution Imaged on the SELECT SERIES MALDI MRT

![newplot (4)](https://github.com/user-attachments/assets/b3bc633f-943b-4b94-be20-e5fdb01221c9)

Example of MSI visualisation of fingermark showing the ridge details using m/z 299.32 at 50 X 50 micron resolution imaged on the SELECT SERIES MALDI MRT 

![newplot (7)](https://github.com/user-attachments/assets/257d74b9-d0de-4c04-a68b-7a3e4530ed4b)

###  Making a new download

GitHub builds the Windows download, so there is nothing to do by hand:

1. Change `__version__` in `msiview.py`, the title of this README, and add a "What's new" section for that version.
2. Merge into `main`. GitHub runs the tests, packs the app, installs it and opens the sample data in the real window.
3. If all of that passes, the new version appears under [Releases](https://github.com/thealchemist26/MSIView-MassSpecImaging-Software/releases), and the download link above gives the new one.

The files are in [`packaging`](packaging) and [`.github/workflows`](.github/workflows).
