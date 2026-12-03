from dataclasses import dataclass, field
from typing import List, Optional
import cv2
import numpy as np
from PIL import Image, ImageEnhance

from config.presets import dimensions_to_pixels
from core.segmentation import ColorInput
from config.settings import SETTINGS
from core.segmentation import apply_background, remove_background_rgba
from core.vision import FaceAnalysisResult, analyze_face_framing, crop_to_target_aspect


@dataclass
class EnhancementSettings:
    brightness: float = 1.0      # 1.0 = neutral
    contrast: float = 1.0        # 1.0 = neutral
    sharpness: float = 1.0       # 1.0 = neutral
    color_saturation: float = 1.0  # 1.0 = neutral
    denoise_strength: int = 0    # 0 = off, 1..10 = subtle filter strength


@dataclass
class PassportJobConfig:
    width: float = 35.0
    height: float = 45.0
    unit: str = "mm"
    dpi: int = SETTINGS.default_dpi
    remove_bg: bool = True
    transparent_bg: bool = False
    background_color: ColorInput = "#FFFFFF"
    rembg_model: str = SETTINGS.default_rembg_model
    alpha_matting: bool = False
    use_face_cropping: bool = True
    head_top_padding_ratio: float = 0.25
    face_vertical_center_ratio: float = 0.45
    enhancement: EnhancementSettings = field(default_factory=EnhancementSettings)


@dataclass
class ProcessedPortraitResult:
    output_image: Image.Image
    cutout_rgba: Optional[Image.Image]
    face_analysis: FaceAnalysisResult
    target_pixels: tuple[int, int]
    warnings: List[str]


def enhance_image_natural(image: Image.Image, settings: EnhancementSettings) -> Image.Image:
    """Apply subtle, natural tonal and clarity adjustments without altering identity."""
    out = image.copy()

    if settings.denoise_strength > 0:
        strength = max(1, min(10, int(settings.denoise_strength)))
        rgb = np.array(out.convert("RGB"))
        h_val = float(strength * 1.2)
        denoised = cv2.fastNlMeansDenoisingColored(
            rgb,
            None,
            h=h_val,
            hColor=h_val,
            templateWindowSize=7,
            searchWindowSize=21,
        )
        out = Image.fromarray(denoised, mode="RGB").convert(image.mode)

    if abs(settings.brightness - 1.0) > 1e-3:
        out = ImageEnhance.Brightness(out).enhance(settings.brightness)

    if abs(settings.contrast - 1.0) > 1e-3:
        out = ImageEnhance.Contrast(out).enhance(settings.contrast)

    if abs(settings.color_saturation - 1.0) > 1e-3:
        out = ImageEnhance.Color(out).enhance(settings.color_saturation)

    if abs(settings.sharpness - 1.0) > 1e-3:
        out = ImageEnhance.Sharpness(out).enhance(settings.sharpness)

    return out


def process_portrait(
    image: Image.Image,
    config: PassportJobConfig,
) -> ProcessedPortraitResult:
    """Run face analysis, optional background removal, cropping, sizing, and enhancement."""
    src = image.convert("RGB")
    face_analysis = analyze_face_framing(src)
    warnings: List[str] = list(face_analysis.warnings)

    target_w, target_h = dimensions_to_pixels(
        config.width,
        config.height,
        unit=config.unit,
        dpi=config.dpi,
    )
    target_aspect = target_w / max(1, target_h)

    cutout_rgba: Optional[Image.Image] = None
    if config.remove_bg:
        cutout_rgba = remove_background_rgba(
            src,
            model_name=config.rembg_model,
            alpha_matting=config.alpha_matting,
        )
        working = apply_background(
            cutout_rgba,
            background=config.background_color,
            transparent=config.transparent_bg,
        )
    else:
        working = src

    if config.use_face_cropping:
        primary_face = face_analysis.primary_face if config.use_face_cropping else None
        working = crop_to_target_aspect(
            working,
            target_aspect_ratio=target_aspect,
            face_box=primary_face,
            head_top_padding_ratio=config.head_top_padding_ratio,
            face_vertical_center_ratio=config.face_vertical_center_ratio,
        )

    resample_filter = Image.Resampling.LANCZOS
    resized = working.resize((target_w, target_h), resample=resample_filter)
    enhanced = enhance_image_natural(resized, config.enhancement)

    return ProcessedPortraitResult(
        output_image=enhanced,
        cutout_rgba=cutout_rgba,
        face_analysis=face_analysis,
        target_pixels=(target_w, target_h),
        warnings=warnings,
    )
