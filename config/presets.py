from dataclasses import dataclass
from typing import Dict, List


MM_PER_INCH = 25.4
CM_PER_INCH = 2.54


@dataclass(frozen=True)
class PhotoPreset:
    key: str
    label: str
    category: str
    width: float
    height: float
    unit: str  # "mm", "cm", "in", "px"
    default_bg_hex: str
    verification_note: str


@dataclass(frozen=True)
class BackgroundSwatch:
    name: str
    hex_code: str


def convert_length(value: float, from_unit: str, to_unit: str, dpi: int = 300) -> float:
    """Convert length between 'mm', 'cm', 'in', and 'px' at a given DPI."""
    if value <= 0:
        raise ValueError("Dimension value must be greater than 0.")
    if dpi <= 0:
        raise ValueError("DPI must be greater than 0.")

    u_from = from_unit.lower().strip()
    u_to = to_unit.lower().strip()
    valid_units = {"mm", "cm", "in", "px"}
    if u_from not in valid_units or u_to not in valid_units:
        raise ValueError(f"Unsupported unit conversion: {from_unit!r} -> {to_unit!r}")

    if u_from == u_to:
        return float(value)

    # Convert input to inches first
    if u_from == "in":
        inches = float(value)
    elif u_from == "mm":
        inches = float(value) / MM_PER_INCH
    elif u_from == "cm":
        inches = float(value) / CM_PER_INCH
    else:  # "px"
        inches = float(value) / float(dpi)

    # Convert inches to target unit
    if u_to == "in":
        return inches
    if u_to == "mm":
        return inches * MM_PER_INCH
    if u_to == "cm":
        return inches * CM_PER_INCH
    return inches * float(dpi)


def dimensions_to_pixels(
    width: float,
    height: float,
    unit: str,
    dpi: int = 300,
) -> tuple[int, int]:
    """Convert width and height in any supported unit to integer pixel dimensions."""
    px_w = int(round(convert_length(width, unit, "px", dpi=dpi)))
    px_h = int(round(convert_length(height, unit, "px", dpi=dpi)))
    return (max(1, px_w), max(1, px_h))


BACKGROUND_SWATCHES: List[BackgroundSwatch] = [
    BackgroundSwatch(name="Pure White", hex_code="#FFFFFF"),
    BackgroundSwatch(name="Studio Blue", hex_code="#1D63B8"),
    BackgroundSwatch(name="Passport Red", hex_code="#C81E2B"),
    BackgroundSwatch(name="Soft Grey", hex_code="#D9DEE3"),
]


PHOTO_PRESETS: Dict[str, PhotoPreset] = {
    "ng_passport_std": PhotoPreset(
        key="ng_passport_std",
        label="Nigerian Passport-Style (35 x 45 mm)",
        category="Passport",
        width=35.0,
        height=45.0,
        unit="mm",
        default_bg_hex="#FFFFFF",
        verification_note=(
            "Configurable studio preset; verify current Nigerian Immigration / "
            "issuing portal dimensions and rules before submission."
        ),
    ),
    "intl_passport_std": PhotoPreset(
        key="intl_passport_std",
        label="International Passport-Style (35 x 45 mm)",
        category="Passport",
        width=35.0,
        height=45.0,
        unit="mm",
        default_bg_hex="#FFFFFF",
        verification_note=(
            "Common ICAO-style dimension; confirm exact size and background rules "
            "with the destination authority."
        ),
    ),
    "visa_2x2_in": PhotoPreset(
        key="visa_2x2_in",
        label="Visa Application Style (2 x 2 in)",
        category="Visa",
        width=2.0,
        height=2.0,
        unit="in",
        default_bg_hex="#FFFFFF",
        verification_note=(
            "Standard 2x2 inch format; verify embassy/consulate head-size and "
            "background rules prior to filing."
        ),
    ),
    "student_id": PhotoPreset(
        key="student_id",
        label="Student ID Card (35 x 45 mm)",
        category="ID Card",
        width=35.0,
        height=45.0,
        unit="mm",
        default_bg_hex="#1D63B8",
        verification_note=(
            "Configurable institution ID preset; adjust to match school or "
            "examination body specifications."
        ),
    ),
    "staff_id": PhotoPreset(
        key="staff_id",
        label="Staff ID Card (38 x 50 mm)",
        category="ID Card",
        width=38.0,
        height=50.0,
        unit="mm",
        default_bg_hex="#D9DEE3",
        verification_note=(
            "Configurable corporate/staff badge preset; customize dimensions or "
            "background color per organization policy."
        ),
    ),
    "general_id": PhotoPreset(
        key="general_id",
        label="General Identification (40 x 60 mm)",
        category="General ID",
        width=40.0,
        height=60.0,
        unit="mm",
        default_bg_hex="#FFFFFF",
        verification_note=(
            "General-purpose ID preset; verify exact specification if required by "
            "a specific agency."
        ),
    ),
    "pro_headshot": PhotoPreset(
        key="pro_headshot",
        label="Professional Headshot (4 x 5 in)",
        category="Headshot",
        width=4.0,
        height=5.0,
        unit="in",
        default_bg_hex="#D9DEE3",
        verification_note=(
            "Portrait/headshot format intended for profiles, portfolios, and "
            "prints rather than official government documents."
        ),
    ),
}
