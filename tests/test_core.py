import io
import sys
import unittest
from pathlib import Path
from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.image_io import (
    image_to_bytes,
    inspect_image_bytes,
    load_and_normalize_image,
)


def _make_sample_jpeg(width: int = 1000, height: int = 800, exif_orient: int | None = None) -> bytes:
    img = Image.new("RGB", (width, height), color=(240, 240, 240))
    draw = ImageDraw.Draw(img)
    draw.rectangle((100, 100, width - 100, height - 100), outline=(40, 40, 40), width=4)

    buf = io.BytesIO()
    if exif_orient is not None:
        exif = img.getexif()
        exif[274] = exif_orient
        img.save(buf, format="JPEG", exif=exif.tobytes())
    else:
        img.save(buf, format="JPEG")
    return buf.getvalue()


class TestPhase2ImageIO(unittest.TestCase):
    def test_valid_jpeg_and_exif_transpose(self) -> None:
        raw = _make_sample_jpeg(width=1200, height=900, exif_orient=6)
        loaded = load_and_normalize_image(raw, filename="portrait.jpg")
        self.assertTrue(loaded.inspection.is_valid)
        self.assertEqual(loaded.inspection.format_name, "JPEG")
        self.assertEqual(loaded.image.size, (900, 1200))

    def test_low_res_warning_emitted(self) -> None:
        raw = _make_sample_jpeg(width=400, height=400)
        insp = inspect_image_bytes(raw, filename="small.jpg")
        self.assertTrue(insp.is_valid)
        self.assertTrue(len(insp.warnings) > 0)

    def test_invalid_bytes_rejected(self) -> None:
        insp = inspect_image_bytes(b"corrupt-data", filename="bad.png")
        self.assertFalse(insp.is_valid)
        self.assertIsNotNone(insp.error_message)

    def test_export_roundtrip_jpeg_and_png(self) -> None:
        raw = _make_sample_jpeg(width=800, height=1000)
        loaded = load_and_normalize_image(raw, filename="ok.jpg")

        jpg_bytes = image_to_bytes(loaded.image, output_format="JPEG", dpi=300, quality=92)
        reloaded_jpg = load_and_normalize_image(jpg_bytes, filename="out.jpg")
        self.assertTrue(reloaded_jpg.inspection.is_valid)
        self.assertEqual(reloaded_jpg.image.size, (800, 1000))

        png_bytes = image_to_bytes(loaded.image, output_format="PNG", dpi=300)
        reloaded_png = load_and_normalize_image(png_bytes, filename="out.png")
        self.assertTrue(reloaded_png.inspection.is_valid)
        self.assertEqual(reloaded_png.image.size, (800, 1000))


if __name__ == "__main__":
    unittest.main()
class TestPhase3ComputerVision(unittest.TestCase):
    def test_background_removal_and_compositing(self) -> None:
        from core.segmentation import apply_background, remove_background_rgba

        img = Image.new("RGB", (320, 400), color=(40, 120, 190))
        cutout = remove_background_rgba(img)
        self.assertEqual(cutout.mode, "RGBA")
        self.assertEqual(cutout.size, (320, 400))

        solid = apply_background(cutout, background="#FFFFFF")
        self.assertEqual(solid.mode, "RGB")
        self.assertEqual(solid.size, (320, 400))

        transparent = apply_background(cutout, transparent=True)
        self.assertEqual(transparent.mode, "RGBA")

    def test_face_centered_crop_aspect_ratio(self) -> None:
        from core.vision import FaceBox, crop_to_target_aspect

        img = Image.new("RGB", (1200, 900), color=(220, 220, 220))
        face = FaceBox(x=520, y=220, width=160, height=200, confidence=0.95)
        target_ratio = 35.0 / 45.0

        cropped = crop_to_target_aspect(img, target_aspect_ratio=target_ratio, face_box=face)
        actual_ratio = cropped.width / cropped.height
        self.assertAlmostEqual(actual_ratio, target_ratio, places=2)
class TestPhase4PassportEngine(unittest.TestCase):
    def test_unit_conversions_and_presets(self) -> None:
        from config.presets import PHOTO_PRESETS, convert_length, dimensions_to_pixels

        self.assertIn("ng_passport_std", PHOTO_PRESETS)
        px_w, px_h = dimensions_to_pixels(35.0, 45.0, unit="mm", dpi=300)
        self.assertEqual((px_w, px_h), (413, 531))

        inch_val = convert_length(25.4, "mm", "in", dpi=300)
        self.assertAlmostEqual(inch_val, 1.0, places=4)

        cm_val = convert_length(2.0, "in", "cm", dpi=300)
        self.assertAlmostEqual(cm_val, 5.08, places=4)

    def test_process_portrait_output_size_and_mode(self) -> None:
        from core.processor import EnhancementSettings, PassportJobConfig, process_portrait

        img = Image.new("RGB", (600, 800), color=(200, 210, 220))
        cfg = PassportJobConfig(
            width=35.0,
            height=45.0,
            unit="mm",
            dpi=300,
            remove_bg=False,
            enhancement=EnhancementSettings(brightness=1.05, contrast=1.05, sharpness=1.1),
        )
        result = process_portrait(img, cfg)
        self.assertEqual(result.output_image.mode, "RGB")
        self.assertEqual(result.output_image.size, (413, 531))
        self.assertEqual(result.target_pixels, (413, 531))
class TestPhase5PrintAndStorage(unittest.TestCase):
    def test_4x6_and_a4_print_sheets(self) -> None:
        from core.print_engine import PrintSheetConfig, generate_print_sheet

        passport = Image.new("RGB", (413, 531), color=(255, 255, 255))
        res_4x6 = generate_print_sheet(
            passport,
            PrintSheetConfig(paper_key="4x6_in", dpi=300, margin_mm=5.0, spacing_mm=3.0, copies=6),
        )
        self.assertEqual(res_4x6.sheet_pixels, (1200, 1800))
        self.assertEqual(res_4x6.placed_count, 6)
        self.assertTrue(res_4x6.pdf_bytes.startswith(b"%PDF-"))

        res_a4_overflow = generate_print_sheet(
            passport,
            PrintSheetConfig(paper_key="a4", dpi=300, margin_mm=10.0, spacing_mm=4.0, copies=99),
        )
        self.assertGreater(res_a4_overflow.max_capacity, 6)
        self.assertEqual(res_a4_overflow.placed_count, res_a4_overflow.max_capacity)
        self.assertTrue(any("Requested 99 copies" in w for w in res_a4_overflow.warnings))

    def test_ephemeral_session_storage_cleanup(self) -> None:
        from services.storage_manager import EphemeralSessionStorage, StudioJobRecord, make_timestamp_label

        store = EphemeralSessionStorage(session_token="unit_test_sess", ttl_minutes=60)
        temp_file = store.write_temp_bytes("customer.jpg", b"12345")
        self.assertTrue(temp_file.exists())

        rec = StudioJobRecord(
            job_id="job_1",
            title="Customer A Passport",
            created_at=make_timestamp_label(),
            source_filename="customer.jpg",
            source_bytes=b"12345",
            preset_key="ng_passport_std",
            width=35.0,
            height=45.0,
            unit="mm",
            dpi=300,
            background_hex="#FFFFFF",
            transparent_bg=False,
            remove_bg=True,
        )
        store.add_or_update_job(rec)
        self.assertTrue(store.rename_job("job_1", "Customer A - NIS Passport"))
        self.assertEqual(store.list_jobs()[0].title, "Customer A - NIS Passport")

        store.clear_current_session()
        self.assertFalse(temp_file.exists())
        self.assertEqual(len(store.list_jobs()), 0)
class TestPhase7StudioBranding(unittest.TestCase):
    def test_optional_watermark_toggle(self) -> None:
        from core.studio_branding import StudioBrandingConfig, apply_sheet_branding

        sheet = Image.new("RGB", (600, 800), color=(255, 255, 255))
        off_sheet = apply_sheet_branding(
            sheet, StudioBrandingConfig(enable_watermark=False, watermark_text="PROOF", watermark_opacity=70)
        )
        on_sheet = apply_sheet_branding(
            sheet, StudioBrandingConfig(enable_watermark=True, watermark_text="PROOF", watermark_opacity=70)
        )

        off_diffs = sum(1 for a, b in zip(sheet.get_flattened_data(), off_sheet.get_flattened_data()) if a != b)
        on_diffs = sum(1 for a, b in zip(sheet.get_flattened_data(), on_sheet.get_flattened_data()) if a != b)

        self.assertEqual(off_diffs, 0)
        self.assertGreater(on_diffs, 0)
