"""Make the simulated fingermark in sample_fingermark.zip.

The data are invented so that anyone can try MSIView. They are not a measurement.
Run with `python make_sample_data.py`. Needs numpy and pyimzml.
"""
import zipfile
from pathlib import Path

import numpy as np
from pyimzml.ImzMLWriter import ImzMLWriter

SIZE = 70
NAME = "sample_fingermark"
rng = np.random.default_rng(7)

y, x = np.mgrid[0:SIZE, 0:SIZE].astype(float)
# Curved ridges around a point below the centre, as in a loop pattern.
dx, dy = (x - 33) / 1.0, (y - 44) / 1.35
distance = np.hypot(dx, dy) + 2.0 * np.sin(np.arctan2(dy, dx) * 2 + 0.6) + 1.2 * np.sin(x / 11)
ridges = np.clip(0.5 + 0.9 * np.sin(distance * 2 * np.pi / 8.5), 0, 1)
finger = 1 / (1 + np.exp((np.hypot((x - 34) / 30, (y - 35) / 34) - 1) * 14))
ridges *= finger
spot = np.exp(-((x - 47) ** 2 + (y - 22) ** 2) / (2 * 8.0 ** 2))

# m/z, strength and image of each simulated ion (values for [M-H]- ions).
IONS = [
    (255.2330, 9000, ridges), (281.2486, 6500, ridges), (283.2643, 7500, ridges), (311.2956, 3000, ridges),
    (205.1234, 8000, spot * (0.15 + 0.85 * ridges)),  # A contaminant on part of the fingermark.
    (193.0771, 12000, 1 - 0.6 * ridges), (385.1459, 4000, 1 - 0.6 * ridges),  # Matrix, weaker on the ridges.
]
NOISE_MZ = np.sort(rng.uniform(150, 900, 40))


def main():
    folder = Path(__file__).resolve().parent
    path = folder / f"{NAME}.imzML"
    with ImzMLWriter(str(path), mz_dtype=np.float32, intensity_dtype=np.float32, mode="processed",
                     spec_type="centroid") as writer:
        for row in range(SIZE):
            for column in range(SIZE):
                mz, intensity = [], []
                for ion_mz, strength, image in IONS:
                    value = strength * image[row, column] * rng.gamma(9, 1 / 9)
                    if value > 60:
                        mz.append(ion_mz * (1 + rng.normal(0, 1.5e-6)))
                        intensity.append(value)
                present = rng.random(NOISE_MZ.size) < 0.35
                mz += list(NOISE_MZ[present] * (1 + rng.normal(0, 1.5e-6, present.sum())))
                intensity += list(rng.gamma(2, 350, present.sum()))
                order = np.argsort(mz)
                writer.addSpectrum(np.array(mz)[order], np.array(intensity)[order], (column + 1, row + 1, 1))
    with zipfile.ZipFile(folder / f"{NAME}.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for file in (path, path.with_suffix(".ibd")):
            # MSIView's file picker looks for the lower-case .imzml ending.
            archive.write(file, file.name.lower())
            file.unlink()


if __name__ == "__main__":
    main()
