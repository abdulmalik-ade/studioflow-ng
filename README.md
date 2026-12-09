# StudioFlow NG

**StudioFlow NG** is a Streamlit-based portrait, passport, and ID processing workspace built for photography studio workflows, featuring AI-assisted background removal, face framing checks, enhancement controls, multi-image batch handling, and automated high-DPI print sheets.

## Key Features

- **Passport, ID & Portrait Presets:** Standard dimension presets (including Nigerian passport-style sizing and custom dimensions) across `mm`, `cm`, `in`, and `px` at configurable DPI (`150`, `300`, `600`).
- **AI Background Removal & Studio Backgrounds:** Automatic segmentation via `rembg` with optional transparent PNG output or solid/custom studio background colors.
- **Natural Portrait Enhancement:** Controls for brightness, contrast, sharpness, color saturation, and noise reduction.
- **Multi-Image Batch Isolation & Print Sheets:** Upload or capture multiple portraits in a session with isolated per-image controls, single-portrait copy sheets or multi-portrait batch sheets, cut guides, optional sheet branding/proof watermarks, and JPEG/PDF exports.
- **Ephemeral Session Privacy:** Session-scoped job management (`Session Job Queue`) with automatic TTL expiration and manual session clearing rather than permanent customer image retention.

## Architecture Overview

StudioFlow NG is structured into modular layers rather than a single script:

| Layer / Path | Responsibility |
| --- | --- |
| `app.py` | Application entry point, session initialization, styling injection, and view routing. |
| `config/` | Application settings (`settings.py`) and dimension/background presets (`presets.py`). |
| `core/` | Image I/O and validation (`image_io.py`), portrait processing and enhancement (`processor.py`), background segmentation (`segmentation.py`), vision/face analysis (`vision.py`), print-sheet layout/PDF generation (`print_engine.py`), and sheet branding (`studio_branding.py`). |
| `services/` | Ephemeral session storage manager (`storage_manager.py`) handling active jobs and TTL-based cleanup. |
| `ui/` | Streamlit interface components (`sidebar.py`, `workspace.py`) kept separate from core processing logic. |
| `assets/` | Custom UI styling (`styles.css`). |
| `tests/` | Unit tests (`test_core.py`) covering core functionality. |

## Local Setup & Running

1. **Install system dependencies (Linux / headless environments):**
   ```bash
   sudo apt-get update && sudo apt-get install -y libgl1 libglib2.0-0
