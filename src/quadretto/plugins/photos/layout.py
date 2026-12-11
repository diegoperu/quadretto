"""Adattamento di una foto allo schermo (D15)."""

from __future__ import annotations

from PIL import Image, ImageFilter, ImageOps

_BLUR_SCALE = 8
_BLUR_RADIUS = 3


def compose(picture: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Orizzontali: ritaglio centrato a tutto schermo. Verticali e quadrate: intere, sul proprio sfondo sfocato."""
    if picture.width > picture.height:
        return ImageOps.fit(picture, size, Image.Resampling.LANCZOS)
    width, height = size
    # Sfocare una copia piccola e ingrandirla costa molto meno che sfocare a piena risoluzione.
    small = ImageOps.fit(picture, (width // _BLUR_SCALE, height // _BLUR_SCALE), Image.Resampling.BILINEAR)
    frame = small.filter(ImageFilter.GaussianBlur(_BLUR_RADIUS)).resize(size, Image.Resampling.BICUBIC)
    whole = ImageOps.contain(picture, size, Image.Resampling.LANCZOS)
    frame.paste(whole, ((width - whole.width) // 2, (height - whole.height) // 2))
    return frame
