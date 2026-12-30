"""Draws icon.png and icon.ico: an ion image with one hot spot, made of square pixels."""
import math
from pathlib import Path

from PIL import Image, ImageDraw

COLOURS = ("#440154", "#3b528b", "#21918c", "#5ec962", "#fde725")  # The viridis colour map
image = Image.new("RGBA", (256, 256))
draw = ImageDraw.Draw(image)
for row in range(8):
    for column in range(8):
        level = min(4, round(4.6 * math.exp(-((column - 4.2) ** 2 + (row - 3.2) ** 2) / 9)))
        x, y = 8 + 30 * column, 8 + 30 * row
        draw.rectangle((x, y, x + 29, y + 29), fill=COLOURS[level])
mask = Image.new("L", image.size)
ImageDraw.Draw(mask).rounded_rectangle((8, 8, 247, 247), 44, fill=255)
image.putalpha(mask)
folder = Path(__file__).resolve().parent
image.resize((64, 64), Image.LANCZOS).save(folder / "icon.png")
image.save(folder / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
