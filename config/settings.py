from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class StudioSettings:
    app_name: str = "StudioFlow NG"
    app_tagline: str = "AI Passport, ID & Portrait Studio Assistant"
    version: str = "0.1.0-phase1"
    allowed_extensions: tuple[str, ...] = ("jpg", "jpeg", "png", "webp")
    allowed_mime_types: tuple[str, ...] = (
        "image/jpeg",
        "image/png",
        "image/webp",
    )
    max_file_size_mb: int = 25
    default_dpi: int = 300
    temp_dir_prefix: str = "studioflow_ng_"
    temp_file_ttl_minutes: int = 60
    default_rembg_model: str = "u2netp"
    retain_customer_images_by_default: bool = False


def get_project_root() -> Path:
    return Path(__file__).resolve().parent.parent


SETTINGS = StudioSettings()
