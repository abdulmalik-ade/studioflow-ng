from functools import lru_cache
from typing import Optional, Tuple, Union
from PIL import Image, ImageColor
from rembg import new_session, remove

from config.settings import SETTINGS


ColorInput = Union[str, Tuple[int, int, int], Tuple[int, int, int, int]]


@lru_cache(maxsize=4)
def get_segmentation_session(model_name: str = SETTINGS.default_rembg_model):
    """Create and cache a rembg session so weights load once per model."""
    return new_session(model_name=model_name)


def parse_color(color: ColorInput, alpha: int = 255) -> Tuple[int, int, int, int]:
    """Normalize hex strings or RGB/RGBA tuples into an RGBA tuple."""
    if isinstance(color, str):
        rgb = ImageColor.getrgb(color.strip())
        return (rgb[0], rgb[1], rgb[2], alpha)
    if isinstance(color, tuple):
        if len(color) == 3:
            return (int(color[0]), int(color[1]), int(color[2]), alpha)
        if len(color) == 4:
            return (int(color[0]), int(color[1]), int(color[2]), int(color[3]))
    raise ValueError(f"Unsupported color specification: {color!r}")


def remove_background_rgba(
    image: Image.Image,
    model_name: str = SETTINGS.default_rembg_model,
    alpha_matting: bool = False,
    alpha_matting_foreground_threshold: int = 240,
    alpha_matting_background_threshold: int = 10,
    alpha_matting_erode_size: int = 10,
) -> Image.Image:
    """Remove background and return an RGBA cutout image."""
    src = image.convert("RGB") if image.mode not in ("RGB", "RGBA") else image
    session = get_segmentation_session(model_name=model_name)
    cutout = remove(
        src,
        session=session,
        alpha_matting=alpha_matting,
        alpha_matting_foreground_threshold=alpha_matting_foreground_threshold,
        alpha_matting_background_threshold=alpha_matting_background_threshold,
        alpha_matting_erode_size=alpha_matting_erode_size,
    )
    return cutout.convert("RGBA")


def apply_background(
    cutout_rgba: Image.Image,
    background: Optional[ColorInput] = "#FFFFFF",
    transparent: bool = False,
) -> Image.Image:
    """Composite an RGBA subject cutout onto a solid color or keep transparent."""
    fg = cutout_rgba.convert("RGBA")
    if transparent or background is None:
        return fg.copy()

    bg_rgba = parse_color(background, alpha=255)
    canvas = Image.new("RGBA", fg.size, bg_rgba)
    composited = Image.alpha_composite(canvas, fg)
    return composited.convert("RGB")
