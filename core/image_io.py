from dataclasses import dataclass
import io
from typing import Optional
from PIL import Image, ImageOps, UnidentifiedImageError

from config.settings import SETTINGS


@dataclass
class ImageInspection:
    is_valid: bool
    error_message: Optional[str]
    format_name: Optional[str]
    width: int = 0
    height: int = 0
    megapixels: float = 0.0
    size_bytes: int = 0
    warnings: tuple[str, ...] = ()


@dataclass
class LoadedImage:
    image: Image.Image
    inspection: ImageInspection


ALLOWED_PIL_FORMATS = {"JPEG", "MPO", "PNG", "WEBP"}


def inspect_image_bytes(
    data: bytes,
    filename: str = "upload",
    min_recommended_width: int = 600,
    min_recommended_height: int = 600,
) -> ImageInspection:
    size_bytes = len(data) if data else 0
    max_bytes = SETTINGS.max_file_size_mb * 1024 * 1024

    if not data or size_bytes == 0:
        return ImageInspection(
            is_valid=False,
            error_message=f"'{filename}' is empty (0 bytes).",
            format_name=None,
            size_bytes=0,
        )

    if size_bytes > max_bytes:
        size_mb = size_bytes / (1024 * 1024)
        return ImageInspection(
            is_valid=False,
            error_message=(
                f"'{filename}' is {size_mb:.2f} MB, which exceeds the "
                f"{SETTINGS.max_file_size_mb} MB limit."
            ),
            format_name=None,
            size_bytes=size_bytes,
        )

    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()

        with Image.open(io.BytesIO(data)) as img:
            raw_fmt = (img.format or "").upper()
            if raw_fmt not in ALLOWED_PIL_FORMATS:
                return ImageInspection(
                    is_valid=False,
                    error_message=(
                        f"Unsupported image format '{raw_fmt or 'unknown'}' in "
                        f"'{filename}'. Allowed formats: JPG, JPEG, PNG, WebP."
                    ),
                    format_name=raw_fmt or None,
                    size_bytes=size_bytes,
                )

            oriented = ImageOps.exif_transpose(img)
            width, height = oriented.size
    except UnidentifiedImageError:
        return ImageInspection(
            is_valid=False,
            error_message=(
                f"'{filename}' is not a valid or recognizable image file."
            ),
            format_name=None,
            size_bytes=size_bytes,
        )
    except Exception as exc:
        return ImageInspection(
            is_valid=False,
            error_message=f"Could not read '{filename}': {exc}",
            format_name=None,
            size_bytes=size_bytes,
        )

    warnings_list: list[str] = []
    if width < min_recommended_width or height < min_recommended_height:
        warnings_list.append(
            f"Low resolution ({width}x{height} px). Small source photos may "
            "look soft or pixelated when printed at 300 DPI."
        )

    megapixels = round((width * height) / 1_000_000, 2)
    normalized_fmt = "JPEG" if raw_fmt == "MPO" else raw_fmt

    return ImageInspection(
        is_valid=True,
        error_message=None,
        format_name=normalized_fmt,
        width=width,
        height=height,
        megapixels=megapixels,
        size_bytes=size_bytes,
        warnings=tuple(warnings_list),
    )


def load_and_normalize_image(
    data: bytes,
    filename: str = "upload",
    target_mode: str = "RGB",
) -> LoadedImage:
    inspection = inspect_image_bytes(data, filename=filename)
    if not inspection.is_valid:
        raise ValueError(inspection.error_message or f"Invalid image '{filename}'.")

    with Image.open(io.BytesIO(data)) as img:
        oriented = ImageOps.exif_transpose(img)
        if target_mode == "RGBA":
            converted = oriented.convert("RGBA")
        else:
            converted = oriented.convert("RGB")
        final_img = converted.copy()

    return LoadedImage(image=final_img, inspection=inspection)


def image_to_bytes(
    image: Image.Image,
    output_format: str = "JPEG",
    dpi: int = SETTINGS.default_dpi,
    quality: int = 95,
) -> bytes:
    fmt = output_format.upper()
    if fmt == "JPG":
        fmt = "JPEG"
    if fmt not in {"JPEG", "PNG", "WEBP"}:
        raise ValueError(f"Unsupported export format '{output_format}'.")

    buf = io.BytesIO()
    save_kwargs: dict[str, object] = {"format": fmt, "dpi": (dpi, dpi)}

    if fmt == "JPEG":
        rgb = image.convert("RGB")
        save_kwargs["quality"] = quality
        save_kwargs["subsampling"] = 0
        rgb.save(buf, **save_kwargs)
    elif fmt == "PNG":
        image.save(buf, **save_kwargs)
    elif fmt == "WEBP":
        save_kwargs["quality"] = quality
        image.save(buf, **save_kwargs)

    return buf.getvalue()
