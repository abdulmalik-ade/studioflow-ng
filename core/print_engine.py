from dataclasses import dataclass, field
import io
from typing import Dict, List, Optional, Tuple
from PIL import Image, ImageDraw
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from config.presets import MM_PER_INCH, convert_length
from config.settings import SETTINGS
from core.image_io import image_to_bytes


@dataclass(frozen=True)
class PaperPreset:
    key: str
    label: str
    width: float
    height: float
    unit: str  # "mm", "cm", "in"


PAPER_PRESETS: Dict[str, PaperPreset] = {
    "4x6_in": PaperPreset(key="4x6_in", label="4 x 6 in Photo Sheet", width=4.0, height=6.0, unit="in"),
    "5x7_in": PaperPreset(key="5x7_in", label="5 x 7 in Photo Sheet", width=5.0, height=7.0, unit="in"),
    "a4": PaperPreset(key="a4", label="A4 Sheet (210 x 297 mm)", width=210.0, height=297.0, unit="mm"),
    "a5": PaperPreset(key="a5", label="A5 Sheet (148 x 210 mm)", width=148.0, height=210.0, unit="mm"),
}


@dataclass
class PrintSheetConfig:
    paper_key: Optional[str] = "4x6_in"
    custom_width: float = 4.0
    custom_height: float = 6.0
    custom_unit: str = "in"
    dpi: int = SETTINGS.default_dpi
    margin_mm: float = 5.0
    spacing_mm: float = 3.0
    copies: int = 4
    fill_max: bool = False
    draw_cut_guides: bool = True
    background_hex: str = "#FFFFFF"


@dataclass
class PlacedPhotoBox:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


@dataclass
class PrintSheetResult:
    sheet_image: Image.Image
    pdf_bytes: bytes
    jpeg_bytes: bytes
    sheet_pixels: Tuple[int, int]
    sheet_inches: Tuple[float, float]
    columns: int
    rows: int
    max_capacity: int
    placed_count: int
    placements: List[PlacedPhotoBox] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def resolve_sheet_size_inches(config: PrintSheetConfig) -> Tuple[float, float]:
    """Return physical sheet (width_in, height_in)."""
    if config.paper_key and config.paper_key in PAPER_PRESETS:
        preset = PAPER_PRESETS[config.paper_key]
        w_in = convert_length(preset.width, preset.unit, "in", dpi=config.dpi)
        h_in = convert_length(preset.height, preset.unit, "in", dpi=config.dpi)
        return (w_in, h_in)

    w_in = convert_length(config.custom_width, config.custom_unit, "in", dpi=config.dpi)
    h_in = convert_length(config.custom_unit and config.custom_height, config.custom_unit, "in", dpi=config.dpi)
    return (w_in, h_in)


def _draw_crop_marks(
    draw: ImageDraw.ImageDraw,
    box: PlacedPhotoBox,
    tick_px: int = 12,
    offset_px: int = 2,
) -> None:
    """Draw crisp corner cut ticks outside a placed photo box."""
    line_color = (80, 85, 95)
    w = max(1, tick_px)

    # Top-left
    draw.line([(box.left - offset_px - w, box.top), (box.left - offset_px, box.top)], fill=line_color, width=1)
    draw.line([(box.left, box.top - offset_px - w), (box.left, box.top - offset_px)], fill=line_color, width=1)

    # Top-right
    draw.line([(box.right + offset_px, box.top), (box.right + offset_px + w, box.top)], fill=line_color, width=1)
    draw.line([(box.right, box.top - offset_px - w), (box.right, box.top - offset_px)], fill=line_color, width=1)

    # Bottom-left
    draw.line([(box.left - offset_px - w, box.bottom), (box.left - offset_px, box.bottom)], fill=line_color, width=1)
    draw.line([(box.left, box.bottom + offset_px), (box.left, box.bottom + offset_px + w)], fill=line_color, width=1)

    # Bottom-right
    draw.line([(box.right + offset_px, box.bottom), (box.right + offset_px + w, box.bottom)], fill=line_color, width=1)
    draw.line([(box.right, box.bottom + offset_px), (box.right, box.bottom + offset_px + w)], fill=line_color, width=1)


def sheet_image_to_pdf_bytes(sheet_image: Image.Image, sheet_inches: Tuple[float, float]) -> bytes:
    """Render a print sheet image into a physical-size PDF using ReportLab (72 pt/in)."""
    width_pt = sheet_inches[0] * 72.0
    height_pt = sheet_inches[1] * 72.0

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(width_pt, height_pt))

    img_buf = io.BytesIO()
    sheet_image.convert("RGB").save(img_buf, format="JPEG", quality=95, subsampling=0)
    img_buf.seek(0)

    reader = ImageReader(img_buf)
    c.drawImage(reader, 0, 0, width=width_pt, height=height_pt)
    c.showPage()
    c.save()
    return buf.getvalue()


def generate_print_sheet(
    photo_image: Image.Image,
    config: PrintSheetConfig,
) -> PrintSheetResult:
    """Arrange multiple copies of a photo on a print sheet with cut guides & PDF/JPEG export."""
    if config.dpi <= 0:
        raise ValueError("DPI must be positive.")
    if config.margin_mm < 0 or config.spacing_mm < 0:
        raise ValueError("Margins and spacing cannot be negative.")
    if not config.fill_max and config.copies < 1:
        raise ValueError("Copies must be at least 1 when fill_max is False.")

    w_in, h_in = resolve_sheet_size_inches(config)
    sheet_w_px = max(1, int(round(w_in * config.dpi)))
    sheet_h_px = max(1, int(round(h_in * config.dpi)))

    margin_px = int(round(convert_length(config.margin_mm, "mm", "px", dpi=config.dpi)))
    spacing_px = int(round(convert_length(config.spacing_mm, "mm", "px", dpi=config.dpi)))

    photo_rgb = photo_image.convert("RGB")
    pw, ph = photo_rgb.size
    warnings: List[str] = []

    usable_w = max(0, sheet_w_px - 2 * margin_px)
    usable_h = max(0, sheet_h_px - 2 * margin_px)

    if pw > usable_w or ph > usable_h:
        # Scale photo down proportionally so at least 1 copy can fit within margins
        scale = min(usable_w / max(1, pw), usable_h / max(1, ph))
        if scale <= 0:
            raise ValueError("Sheet margins are too large for the target photo dimensions.")
        pw = max(1, int(pw * scale))
        ph = max(1, int(ph * scale))
        photo_rgb = photo_rgb.resize((pw, ph), Image.Resampling.LANCZOS)
        warnings.append(
            "Photo was slightly scaled down to fit inside the configured sheet margins."
        )

    cols = 1 + max(0, (usable_w - pw) // max(1, pw + spacing_px)) if usable_w >= pw else 0
    rows = 1 + max(0, (usable_h - ph) // max(1, ph + spacing_px)) if usable_h >= ph else 0
    max_capacity = max(0, cols * rows)

    if max_capacity == 0:
        raise ValueError("No photo copies can fit on the sheet with the current size and margins.")

    target_copies = max_capacity if config.fill_max else config.copies
    if target_copies > max_capacity:
        warnings.append(
            f"Requested {target_copies} copies, but only {max_capacity} fit on this sheet "
            f"({cols}x{rows}). Placing maximum fit ({max_capacity} copies)."
        )
        placed_target = max_capacity
    else:
        placed_target = target_copies

    sheet = Image.new("RGB", (sheet_w_px, sheet_h_px), config.background_hex)
    draw = ImageDraw.Draw(sheet)

    placements: List[PlacedPhotoBox] = []
    for idx in range(placed_target):
        r = idx // cols
        c = idx % cols
        left = margin_px + c * (pw + spacing_px)
        top = margin_px + r * (ph + spacing_px)
        right = left + pw
        bottom = top + ph

        sheet.paste(photo_rgb, (left, top))
        box = PlacedPhotoBox(left=left, top=top, right=right, bottom=bottom)
        placements.append(box)

        if config.draw_cut_guides:
            _draw_crop_marks(draw, box)

    jpeg_bytes = image_to_bytes(sheet, output_format="JPEG", dpi=config.dpi, quality=95)
    pdf_bytes = sheet_image_to_pdf_bytes(sheet, (w_in, h_in))

    return PrintSheetResult(
        sheet_image=sheet,
        pdf_bytes=pdf_bytes,
        jpeg_bytes=jpeg_bytes,
        sheet_pixels=(sheet_w_px, sheet_h_px),
        sheet_inches=(round(w_in, 4), round(h_in, 4)),
        columns=cols,
        rows=rows,
        max_capacity=max_capacity,
        placed_count=len(placements),
        placements=placements,
        warnings=warnings,
    )
