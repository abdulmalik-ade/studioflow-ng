from dataclasses import dataclass
from typing import List, Optional
from PIL import Image, ImageDraw, ImageFont

from config.presets import convert_length
from core.print_engine import (
    PlacedPhotoBox,
    PrintSheetConfig,
    PrintSheetResult,
    _draw_crop_marks,
    generate_print_sheet,
    image_to_bytes,
    resolve_sheet_size_inches,
    sheet_image_to_pdf_bytes,
)


@dataclass
class StudioBrandingConfig:
    studio_name: str = ""
    footer_note: str = ""
    enable_watermark: bool = False
    watermark_text: str = "PROOF"
    watermark_opacity: int = 35  # 0..140 when enable_watermark is True


def apply_sheet_branding(
    sheet_image: Image.Image,
    branding: StudioBrandingConfig,
) -> Image.Image:
    """Apply optional studio footer text and/or proof watermark only when enabled."""
    base = sheet_image.convert("RGBA")
    w, h = base.size
    font = ImageFont.load_default()

    wm_text = (branding.watermark_text or "").strip()
    if branding.enable_watermark and wm_text and branding.watermark_opacity > 0:
        alpha = max(5, min(140, int(branding.watermark_opacity)))
        wm_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        wm_draw = ImageDraw.Draw(wm_layer)
        step_x = max(180, w // 3)
        step_y = max(140, h // 4)
        for y in range(step_y // 2, h, step_y):
            for x in range(40, w, step_x):
                wm_draw.text((x, y), wm_text, fill=(90, 90, 100, alpha), font=font)
        base = Image.alpha_composite(base, wm_layer)

    label_parts = [p.strip() for p in [branding.studio_name, branding.footer_note] if p and p.strip()]
    if label_parts:
        footer_text = " | ".join(label_parts)
        footer_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        f_draw = ImageDraw.Draw(footer_layer)
        text_y = max(4, h - 18)
        f_draw.text((12, text_y), footer_text, fill=(60, 65, 75, 210), font=font)
        base = Image.alpha_composite(base, footer_layer)

    return base.convert("RGB")


def generate_multi_portrait_sheet(
    photos: List[Image.Image],
    config: PrintSheetConfig,
    branding: Optional[StudioBrandingConfig] = None,
) -> PrintSheetResult:
    """Place a list of processed portraits onto a sheet; if 1 photo is given, delegates to copies."""
    if not photos:
        raise ValueError("At least one photo is required to build a print sheet.")

    if len(photos) == 1 and not config.fill_max:
        base_res = generate_print_sheet(photos[0], config)
        if branding is not None:
            branded = apply_sheet_branding(base_res.sheet_image, branding)
            w_in, h_in = resolve_sheet_size_inches(config)
            return PrintSheetResult(
                sheet_image=branded,
                pdf_bytes=sheet_image_to_pdf_bytes(branded, (w_in, h_in)),
                jpeg_bytes=image_to_bytes(branded, "JPEG", dpi=config.dpi, quality=95),
                sheet_pixels=base_res.sheet_pixels,
                sheet_inches=base_res.sheet_inches,
                columns=base_res.columns,
                rows=base_res.rows,
                max_capacity=base_res.max_capacity,
                placed_count=base_res.placed_count,
                placements=base_res.placements,
                warnings=base_res.warnings,
            )
        return base_res

    w_in, h_in = resolve_sheet_size_inches(config)
    sheet_w_px = max(1, int(round(w_in * config.dpi)))
    sheet_h_px = max(1, int(round(h_in * config.dpi)))
    margin_px = int(round(convert_length(config.margin_mm, "mm", "px", dpi=config.dpi)))
    spacing_px = int(round(convert_length(config.spacing_mm, "mm", "px", dpi=config.dpi)))

    usable_w = max(0, sheet_w_px - 2 * margin_px)
    usable_h = max(0, sheet_h_px - 2 * margin_px)

    first = photos[0].convert("RGB")
    pw, ph = first.size
    warnings: List[str] = []

    if pw > usable_w or ph > usable_h:
        scale = min(usable_w / max(1, pw), usable_h / max(1, ph))
        if scale <= 0:
            raise ValueError("Sheet margins are too large for the photo size.")
        pw = max(1, int(pw * scale))
        ph = max(1, int(ph * scale))
        warnings.append("Portraits scaled slightly to fit within sheet margins.")

    cols = 1 + max(0, (usable_w - pw) // max(1, pw + spacing_px)) if usable_w >= pw else 0
    rows = 1 + max(0, (usable_h - ph) // max(1, ph + spacing_px)) if usable_h >= ph else 0
    max_capacity = max(0, cols * rows)
    if max_capacity == 0:
        raise ValueError("No portrait copies fit on the sheet with current margin/spacing.")

    desired_slots = max_capacity if config.fill_max else config.copies
    if desired_slots > max_capacity:
        warnings.append(
            f"Requested {desired_slots} slots, but only {max_capacity} fit on this sheet ({cols}x{rows})."
        )
        desired_slots = max_capacity

    sheet = Image.new("RGB", (sheet_w_px, sheet_h_px), config.background_hex)
    draw = ImageDraw.Draw(sheet)

    placements: List[PlacedPhotoBox] = []
    for idx in range(desired_slots):
        src_photo = photos[idx % len(photos)].convert("RGB")
        if src_photo.size != (pw, ph):
            src_photo = src_photo.resize((pw, ph), Image.Resampling.LANCZOS)

        r = idx // cols
        c = idx % cols
        left = margin_px + c * (pw + spacing_px)
        top = margin_px + r * (ph + spacing_px)
        right = left + pw
        bottom = top + ph

        sheet.paste(src_photo, (left, top))
        box = PlacedPhotoBox(left=left, top=top, right=right, bottom=bottom)
        placements.append(box)
        if config.draw_cut_guides:
            _draw_crop_marks(draw, box)

    if branding is not None:
        sheet = apply_sheet_branding(sheet, branding)

    return PrintSheetResult(
        sheet_image=sheet,
        pdf_bytes=sheet_image_to_pdf_bytes(sheet, (w_in, h_in)),
        jpeg_bytes=image_to_bytes(sheet, "JPEG", dpi=config.dpi, quality=95),
        sheet_pixels=(sheet_w_px, sheet_h_px),
        sheet_inches=(round(w_in, 4), round(h_in, 4)),
        columns=cols,
        rows=rows,
        max_capacity=max_capacity,
        placed_count=len(placements),
        placements=placements,
        warnings=warnings,
    )
