import io

from PIL import Image, ImageChops


def sharpness(data: bytes) -> int:
    """Strength of the crispest edges (0-255): the 99.5th percentile pixel-to-pixel step.

    Blur spreads an edge over many pixels, so each step gets small. A percentile
    keeps the score independent of how much text the page holds.
    """
    grey = Image.open(io.BytesIO(data)).convert("L")
    width, height = grey.size
    step = ImageChops.difference(grey.crop((1, 0, width, height)), grey.crop((0, 0, width - 1, height)))
    histogram = step.histogram()
    target = sum(histogram) * 0.995
    seen = 0
    for value, count in enumerate(histogram):
        seen += count
        if seen >= target:
            return value
    return 255
