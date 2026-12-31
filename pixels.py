"""Fill outlines with pixels, so that the checks can compare what is drawn."""

import numpy as np
from PIL import Image, ImageDraw

PIXELS = 6  # for each page unit. Pages are 345 units wide, and a dot is about 2.3


def signed_area(outline):
    x, y = outline.T
    return (x * np.roll(y, -1) - y * np.roll(x, -1)).sum() / 2


def fill(outlines, corner, shape):
    """Fill outlines the way fonts are drawn, where overlapping pieces don't cancel."""
    winding = np.zeros(shape, np.int16)
    for outline in outlines:
        points = outline * PIXELS - corner
        x0, y0 = np.floor(points.min(axis=0)).astype(int) - 1
        x1, y1 = np.ceil(points.max(axis=0)).astype(int) + 2
        left, top = max(x0, 0), max(y0, 0)
        right, bottom = min(x1, shape[1]), min(y1, shape[0])
        if right <= left or bottom <= top:
            continue
        image = Image.new("L", (int(x1 - x0), int(y1 - y0)))
        ImageDraw.Draw(image).polygon([tuple(p) for p in points - (x0, y0)], fill=1)
        turns = 1 if signed_area(outline) > 0 else -1
        drawn = np.asarray(image)[top - y0 : bottom - y0, left - x0 : right - x0]
        winding[top:bottom, left:right] += turns * drawn.astype(np.int16)
    return winding != 0
