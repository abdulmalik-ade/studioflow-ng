import hashlib
import io
import uuid
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image
import streamlit as st

from config.presets import (
    BACKGROUND_SWATCHES,
    PHOTO_PRESETS,
    dimensions_to_pixels,
)
from config.settings import SETTINGS
from core.image_io import image_to_bytes, inspect_image_bytes, load_and_normalize_image
from core.print_engine import PAPER_PRESETS, PrintSheetConfig
from core.processor import EnhancementSettings, PassportJobConfig, process_portrait
from core.studio_branding import StudioBrandingConfig, generate_multi_portrait_sheet
from services.storage_manager import (
    EphemeralSessionStorage,
    StudioJobRecord,
    make_timestamp_label,
)
from services.stripe_service import (
    create_job_checkout_session,
    get_stripe_mode_label,
    is_stripe_configured,
    verify_checkout_session,
)


STRIPE_PACKAGES = {
    "Passport / ID Pack ($5.00)": 5.00,
    "Full Portrait + 4x6 Print Sheet ($10.00)": 10.00,
    "Studio Batch Sheet Pack ($15.00)": 15.00,
}


def _render_header(subtitle: str) -> None:
    st.markdown(
        f"<div class='studio-header-card'>"
        f"<div class='studio-header-title'>{SETTINGS.app_name}</div>"
        f"<div class='studio-header-sub'>{subtitle}</div>"
        f"</div>",
        unsafe_allow_html=True,
    )


def _render_footer() -> None:
    st.markdown(
        "<div class='studio-footer'>"
        "<div><strong>Built by Abdulmalik Tajudeen</strong> • StudioFlow NG • Powered by Stripe Checkout</div>"
        "<div>"
        "<a href='https://abdulmalik-ade.github.io' target='_blank'>Portfolio</a> • "
        "<a href='https://github.com/abdulmalik-ade' target='_blank'>GitHub</a> • "
        "<a href='mailto:abdulmaliktajudeen5@gmail.com'>abdulmaliktajudeen5@gmail.com</a>"
        "</div>"
        "</div>",
        unsafe_allow_html=True,
    )


def _unique_messages(messages: List[str]) -> List[str]:
    seen = set()
    ordered: List[str] = []
    for msg in messages:
        cleaned = (msg or "").strip()
        if not cleaned or "no face detected" in cleaned.lower():
            continue
        if cleaned not in seen:
            seen.add(cleaned)
            ordered.append(cleaned)
    return ordered


def _make_item_key(filename: str, data: bytes) -> str:
    digest = hashlib.sha1(data).hexdigest()[:10]
    safe_name = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in filename)[:24]
    return f"{safe_name}_{digest}"


def _handle_stripe_return() -> None:
    """Check URL query parameters when a user returns from Stripe Checkout."""
    if "stripe_paid_jobs" not in st.session_state:
        st.session_state["stripe_paid_jobs"] = {}

    status = st.query_params.get("stripe_status")
    job_key = st.query_params.get("job_key")
    session_id = st.query_params.get("session_id")

    if status == "success" and job_key and session_id:
        if verify_checkout_session(str(session_id)):
            pending = st.session_state.get("stripe_pending_sessions", {}).get(job_key, {})
            st.session_state["stripe_paid_jobs"][job_key] = {
                "session_id": str(session_id),
                "amount_usd": pending.get("amount_usd", 5.00),
                "package": pending.get("package", "Passport / ID Pack"),
            }
            st.success("Stripe payment verified! High-resolution 300 DPI downloads are now unlocked.")
            st.query_params.clear()
    elif status == "cancelled":
        st.info("Stripe Checkout was cancelled. You can restart payment anytime.")
        st.query_params.clear()


def _collect_input_items() -> List[Tuple[str, str, bytes]]:
    items: List[Tuple[str, str, bytes]] = []
    seen_keys = set()

    uploaded_files = st.file_uploader(
        "Upload customer portrait(s) (JPG, JPEG, PNG, WebP)",
        type=list(SETTINGS.allowed_extensions),
        accept_multiple_files=True,
        key="studio_multi_uploader",
    )
    if uploaded_files:
        for up in uploaded_files:
            raw = up.getvalue()
            key = _make_item_key(up.name, raw)
            if key not in seen_keys:
                seen_keys.add(key)
                items.append((key, up.name, raw))

    camera_shot = st.camera_input(
        "Or capture directly via camera (if supported)",
        key="studio_camera_input",
    )
    if camera_shot is not None:
        raw = camera_shot.getvalue()
        key = _make_item_key("camera_capture.jpg", raw)
        if key not in seen_keys:
            seen_keys.add(key)
            items.append((key, "camera_capture.jpg", raw))

    return items


def _build_job_record(
    job_id: str,
    title: str,
    source_filename: str,
    source_bytes: bytes,
    preset_key: str,
    width: float,
    height: float,
    unit: str,
    dpi: int,
    bg_hex: str,
    transparent_bg: bool,
    remove_bg: bool,
    brightness: float,
    contrast: float,
    sharpness: float,
    saturation: float,
    denoise: int,
    paper_key: str,
    copies: int,
    proc_jpeg: bytes,
    proc_png: bytes,
    sheet_jpeg: bytes,
    sheet_pdf: bytes,
    warnings: List[str],
) -> StudioJobRecord:
    return StudioJobRecord(
        job_id=job_id,
        title=title,
        created_at=make_timestamp_label(),
        source_filename=source_filename,
        source_bytes=source_bytes,
        preset_key=preset_key,
        width=width,
        height=height,
        unit=unit,
        dpi=dpi,
        background_hex=bg_hex,
        transparent_bg=transparent_bg,
        remove_bg=remove_bg,
        brightness=brightness,
        contrast=contrast,
        sharpness=sharpness,
        saturation=saturation,
        denoise_strength=denoise,
        paper_key=paper_key,
        copies=copies,
        processed_jpeg=proc_jpeg,
        processed_png=proc_png,
        sheet_jpeg=sheet_jpeg,
        sheet_pdf=sheet_pdf,
        warnings=warnings,
    )


def render_studio_workspace(storage: EphemeralSessionStorage) -> None:
    _render_header(
        "AI Portrait & Print Studio • Automated Print Sheets • Instant Stripe Checkout Paywall"
    )
    _handle_stripe_return()

    if "batch_outputs" not in st.session_state:
        st.session_state["batch_outputs"] = {}
    if "stripe_paid_jobs" not in st.session_state:
        st.session_state["stripe_paid_jobs"] = {}
    if "stripe_pending_sessions" not in st.session_state:
        st.session_state["stripe_pending_sessions"] = {}

    batch_outputs: Dict[str, Dict[str, Any]] = st.session_state["batch_outputs"]
    paid_jobs: Dict[str, Dict[str, Any]] = st.session_state["stripe_paid_jobs"]

    active_job: Optional[StudioJobRecord] = None
    active_job_id = st.session_state.get("active_job_id")
    if active_job_id and active_job_id in storage.jobs:
        active_job = storage.jobs[active_job_id]

    input_items = _collect_input_items()

    selected_key: Optional[str] = None
    selected_filename: Optional[str] = None
    selected_bytes: Optional[bytes] = None
    default_title = "Studio Portrait Job"

    if input_items:
        st.caption(f"Batch images loaded: {len(input_items)}")
        key_to_entry = {k: (fname, raw) for k, fname, raw in input_items}
        item_keys = [k for k, _, _ in input_items]

        def _format_item(k: str) -> str:
            fname, _ = key_to_entry[k]
            tags = []
            if k in batch_outputs:
                tags.append("Processed")
            if k in paid_jobs:
                tags.append("Paid")
            suffix = f" [{' • '.join(tags)}]" if tags else ""
            return f"{fname}{suffix}"

        selected_key = st.selectbox(
            "Select image to edit & process",
            options=item_keys,
            format_func=_format_item,
            key="active_batch_item_key",
        )
        selected_filename, selected_bytes = key_to_entry[selected_key]
        default_title = selected_filename.rsplit(".", 1)[0]
    elif active_job is not None:
        selected_key = f"job_{active_job.job_id}"
        selected_filename = active_job.source_filename
        selected_bytes = active_job.source_bytes
        default_title = active_job.title
        st.info(f"Reopened session job: **{active_job.title}** ({active_job.created_at})")

    if selected_bytes is None or selected_filename is None or selected_key is None:
        st.info("Upload one or more customer portraits or capture a photo above to get started.")
        _render_footer()
        return

    inspection = inspect_image_bytes(selected_bytes, filename=selected_filename)
    if not inspection.is_valid:
        st.error(inspection.error_message or "Invalid image file.")
        _render_footer()
        return

    for warn in _unique_messages(inspection.warnings):
        st.caption(f"Note: {warn}")

    loaded = load_and_normalize_image(selected_bytes, filename=selected_filename, target_mode="RGB")
    source_img = loaded.image

    left_col, right_col = st.columns([1.05, 1.25], gap="large")

    with left_col:
        with st.container(border=True):
            st.markdown("#### 1. Photo Dimensions & Background")
            preset_keys = list(PHOTO_PRESETS.keys()) + ["custom"]
            default_preset_idx = (
                preset_keys.index(active_job.preset_key)
                if (active_job and active_job.preset_key in preset_keys)
                else 0
            )

            selected_preset_key = st.selectbox(
                "Photo Preset",
                options=preset_keys,
                index=default_preset_idx,
                format_func=lambda k: (
                    PHOTO_PRESETS[k].label if k in PHOTO_PRESETS else "Custom Dimensions"
                ),
                key=f"preset_select_{selected_key}",
            )

            if selected_preset_key in PHOTO_PRESETS:
                preset = PHOTO_PRESETS[selected_preset_key]
                init_w, init_h, init_u = preset.width, preset.height, preset.unit
                init_bg = preset.default_bg_hex
                st.markdown(
                    f"<div class='preset-disclaimer'><strong>Note:</strong> {preset.verification_note}</div>",
                    unsafe_allow_html=True,
                )
            else:
                init_w = active_job.width if active_job else 35.0
                init_h = active_job.height if active_job else 45.0
                init_u = active_job.unit if active_job else "mm"
                init_bg = active_job.background_hex if active_job else "#FFFFFF"

            unit_options = ["mm", "cm", "in", "px"]
            unit_val = st.selectbox(
                "Unit",
                options=unit_options,
                index=unit_options.index(init_u) if init_u in unit_options else 0,
                key=f"dim_unit_{selected_key}",
            )
            col_w, col_h, col_dpi = st.columns(3)
            width_val = col_w.number_input(
                "Width", min_value=1.0, max_value=5000.0, value=float(init_w), step=1.0, key=f"w_{selected_key}"
            )
            height_val = col_h.number_input(
                "Height", min_value=1.0, max_value=5000.0, value=float(init_h), step=1.0, key=f"h_{selected_key}"
            )
            dpi_val = col_dpi.selectbox("DPI", options=[150, 300, 600], index=1, key=f"dpi_{selected_key}")

            px_w, px_h = dimensions_to_pixels(width_val, height_val, unit=unit_val, dpi=int(dpi_val))
            st.caption(f"Output canvas: **{px_w} × {px_h} px** at **{dpi_val} DPI**")

            remove_bg = st.checkbox(
                "Remove background automatically (AI Segmentation)",
                value=active_job.remove_bg if active_job else True,
                key=f"rem_bg_{selected_key}",
            )
            transparent_bg = st.checkbox(
                "Transparent background (PNG output)",
                value=active_job.transparent_bg if active_job else False,
                disabled=not remove_bg,
                key=f"trans_bg_{selected_key}",
            )

            swatch_names = [s.name for s in BACKGROUND_SWATCHES] + ["Custom Hex"]
            chosen_swatch = st.selectbox(
                "Background Color",
                options=swatch_names,
                index=0,
                disabled=not remove_bg or transparent_bg,
                key=f"bg_swatch_{selected_key}",
            )
            if chosen_swatch == "Custom Hex":
                bg_hex = st.color_picker("Pick custom background color", value=init_bg, key=f"bg_hex_{selected_key}")
            else:
                matched = [s.hex_code for s in BACKGROUND_SWATCHES if s.name == chosen_swatch]
                bg_hex = matched[0] if matched else "#FFFFFF"

        with st.container(border=True):
            st.markdown("#### 2. Natural Enhancement")
            brightness = st.slider(
                "Brightness", 0.70, 1.35, float(active_job.brightness if active_job else 1.0), 0.01, key=f"br_{selected_key}"
            )
            contrast = st.slider(
                "Contrast", 0.70, 1.35, float(active_job.contrast if active_job else 1.0), 0.01, key=f"ct_{selected_key}"
            )
            sharpness = st.slider(
                "Sharpness", 0.50, 2.00, float(active_job.sharpness if active_job else 1.05), 0.05, key=f"sh_{selected_key}"
            )
            saturation = st.slider(
                "Color Saturation", 0.50, 1.50, float(active_job.saturation if active_job else 1.0), 0.02, key=f"sa_{selected_key}"
            )
            denoise = st.slider(
                "Noise Reduction", 0, 8, int(active_job.denoise_strength if active_job else 0), 1, key=f"dn_{selected_key}"
            )

        with st.container(border=True):
            st.markdown("#### 3. Print Sheet & Studio Billing")
            sheet_mode = st.radio(
                "Print Sheet Content",
                options=["single_copies", "batch_sheet"],
                index=0,
                format_func=lambda m: (
                    "Copies of Selected Portrait"
                    if m == "single_copies"
                    else "Batch Sheet (Processed Batch Portraits)"
                ),
                key=f"sheet_mode_{selected_key}",
            )

            paper_keys = list(PAPER_PRESETS.keys()) + ["custom_sheet"]
            paper_key = st.selectbox(
                "Print Sheet Size",
                options=paper_keys,
                index=0,
                format_func=lambda k: PAPER_PRESETS[k].label if k in PAPER_PRESETS else "Custom Sheet (Inches)",
                key=f"paper_{selected_key}",
            )
            if paper_key == "custom_sheet":
                c_sw, c_sh = st.columns(2)
                custom_sheet_w = c_sw.number_input(
                    "Sheet Width (in)", min_value=2.0, max_value=24.0, value=4.0, step=0.5, key=f"csw_{selected_key}"
                )
                custom_sheet_h = c_sh.number_input(
                    "Sheet Height (in)", min_value=2.0, max_value=36.0, value=6.0, step=0.5, key=f"csh_{selected_key}"
                )
            else:
                custom_sheet_w, custom_sheet_h = 4.0, 6.0

            c_m, c_s, c_c = st.columns(3)
            margin_mm = c_m.number_input(
                "Margin (mm)", min_value=0.0, max_value=50.0, value=5.0, step=1.0, key=f"margin_{selected_key}"
            )
            spacing_mm = c_s.number_input(
                "Spacing (mm)", min_value=0.0, max_value=30.0, value=3.0, step=0.5, key=f"spacing_{selected_key}"
            )
            copies = c_c.number_input(
                "Copies / Slots",
                min_value=1,
                max_value=60,
                value=int(active_job.copies if active_job else 6),
                step=1,
                key=f"copies_{selected_key}",
            )

            fill_max = st.checkbox("Fill maximum copies on sheet", value=False, key=f"fillmax_{selected_key}")
            draw_cut_guides = st.checkbox("Include cut guides", value=True, key=f"guides_{selected_key}")

            studio_name = st.text_input("Studio Name (optional sheet footer)", value="", key=f"sname_{selected_key}")
            footer_note = st.text_input("Footer Note (optional)", value="", key=f"fnote_{selected_key}")
            enable_watermark = st.checkbox(
                "Add proof watermark on sheet (optional)", value=False, key=f"wm_on_{selected_key}"
            )
            if enable_watermark:
                wm_col1, wm_col2 = st.columns(2)
                watermark_text = wm_col1.text_input("Watermark Text", value="PROOF", key=f"wm_txt_{selected_key}")
                watermark_opacity = wm_col2.slider(
                    "Watermark Opacity", 10, 120, 35, 5, key=f"wm_op_{selected_key}"
                )
            else:
                watermark_text = ""
                watermark_opacity = 0

            job_title = st.text_input("Job Label", value=default_title, key=f"title_{selected_key}")
            run_btn = st.button(
                "Process Selected Image & Build Print Sheet",
                type="primary",
                use_container_width=True,
                key=f"run_{selected_key}",
            )

    current_output: Optional[Dict[str, Any]] = batch_outputs.get(selected_key)

    if run_btn:
        with st.spinner(f"Processing '{selected_filename}'..."):
            job_cfg = PassportJobConfig(
                width=float(width_val),
                height=float(height_val),
                unit=unit_val,
                dpi=int(dpi_val),
                remove_bg=remove_bg,
                transparent_bg=transparent_bg,
                background_color=bg_hex,
                use_face_cropping=True,
                enhancement=EnhancementSettings(
                    brightness=brightness,
                    contrast=contrast,
                    sharpness=sharpness,
                    color_saturation=saturation,
                    denoise_strength=denoise,
                ),
            )
            proc_res = process_portrait(source_img, job_cfg)

            sheet_cfg = PrintSheetConfig(
                paper_key=None if paper_key == "custom_sheet" else paper_key,
                custom_width=float(custom_sheet_w),
                custom_height=float(custom_sheet_h),
                custom_unit="in",
                dpi=int(dpi_val),
                margin_mm=float(margin_mm),
                spacing_mm=float(spacing_mm),
                copies=int(copies),
                fill_max=fill_max,
                draw_cut_guides=draw_cut_guides,
            )
            branding_cfg = StudioBrandingConfig(
                studio_name=studio_name,
                footer_note=footer_note,
                enable_watermark=enable_watermark,
                watermark_text=watermark_text,
                watermark_opacity=watermark_opacity,
            )

            photos_for_sheet: List[Image.Image] = [proc_res.output_image]
            if sheet_mode == "batch_sheet":
                other_photos = [
                    entry["output_image"]
                    for k, entry in batch_outputs.items()
                    if k != selected_key and isinstance(entry.get("output_image"), Image.Image)
                ]
                photos_for_sheet.extend(other_photos)

            sheet_res = generate_multi_portrait_sheet(
                photos_for_sheet,
                sheet_cfg,
                branding=branding_cfg,
            )

            proc_jpeg_bytes = image_to_bytes(proc_res.output_image, "JPEG", dpi=int(dpi_val), quality=95)
            proc_png_bytes = image_to_bytes(proc_res.output_image, "PNG", dpi=int(dpi_val))

            job_id = active_job.job_id if active_job else uuid.uuid4().hex[:10]
            all_warnings = _unique_messages(list(proc_res.warnings) + list(sheet_res.warnings))
            record = _build_job_record(
                job_id=job_id,
                title=job_title.strip() or default_title,
                source_filename=selected_filename,
                source_bytes=selected_bytes,
                preset_key=selected_preset_key,
                width=float(width_val),
                height=float(height_val),
                unit=unit_val,
                dpi=int(dpi_val),
                bg_hex=bg_hex,
                transparent_bg=transparent_bg,
                remove_bg=remove_bg,
                brightness=brightness,
                contrast=contrast,
                sharpness=sharpness,
                saturation=saturation,
                denoise=denoise,
                paper_key=paper_key,
                copies=int(copies),
                proc_jpeg=proc_jpeg_bytes,
                proc_png=proc_png_bytes,
                sheet_jpeg=sheet_res.jpeg_bytes,
                sheet_pdf=sheet_res.pdf_bytes,
                warnings=all_warnings,
            )
            storage.add_or_update_job(record)
            st.session_state["active_job_id"] = job_id

            current_output = {
                "output_image": proc_res.output_image,
                "face_analysis": proc_res.face_analysis,
                "sheet_image": sheet_res.sheet_image,
                "placed_count": sheet_res.placed_count,
                "max_capacity": sheet_res.max_capacity,
                "columns": sheet_res.columns,
                "rows": sheet_res.rows,
                "proc_jpeg": proc_jpeg_bytes,
                "proc_png": proc_png_bytes,
                "sheet_jpeg": sheet_res.jpeg_bytes,
                "sheet_pdf": sheet_res.pdf_bytes,
                "warnings": all_warnings,
                "title": record.title,
            }
            batch_outputs[selected_key] = current_output

    with right_col:
        with st.container(border=True):
            st.markdown(f"#### Live Preview & Exports — `{selected_filename}`")
            prev_tab1, prev_tab2, prev_tab3 = st.tabs(
                ["Original vs. Processed", "Face Framing Check", "Print Sheet"]
            )

            with prev_tab1:
                c1, c2 = st.columns(2)
                c1.image(source_img, caption=f"Original ({source_img.width}×{source_img.height} px)", use_container_width=True)
                if current_output is not None:
                    out_img = current_output["output_image"]
                    c2.image(
                        out_img,
                        caption=f"Processed ({out_img.width}×{out_img.height} px)",
                        use_container_width=True,
                    )
                else:
                    c2.caption("Click 'Process Selected Image & Build Print Sheet' to generate this photo's output.")

            with prev_tab2:
                if current_output is not None:
                    fa = current_output["face_analysis"]
                    st.write(f"**Faces detected:** {fa.face_count}")
                    st.write(f"**Framing guidance:** {fa.guidance}")
                    for fw in _unique_messages(fa.warnings):
                        st.caption(f"Note: {fw}")
                else:
                    st.caption("Face framing details appear here after processing the selected image.")

            with prev_tab3:
                if current_output is not None:
                    st.write(
                        f"**Placed slots:** {current_output['placed_count']} / {current_output['max_capacity']} max "
                        f"({current_output['columns']} cols × {current_output['rows']} rows)"
                    )
                    st.image(current_output["sheet_image"], caption="Print Sheet Preview", use_container_width=True)
                else:
                    st.caption("Print sheet preview appears here after processing.")

            if current_output is not None:
                for w in _unique_messages(current_output.get("warnings", [])):
                    st.caption(f"Note: {w}")

                st.divider()
                st.markdown("#### 💳 Stripe Client Checkout & Delivery")
                require_payment = st.toggle(
                    "Require Stripe payment before unlocking 300 DPI downloads (Client Paywall Mode)",
                    value=True,
                    key=f"paywall_{selected_key}",
                )

                is_paid = selected_key in paid_jobs
                out_title = current_output.get("title", default_title)

                if require_payment and not is_paid:
                    pkg_col, btn_col = st.columns([1.4, 1.0])
                    chosen_pkg = pkg_col.selectbox(
                        "Select Client Package",
                        options=list(STRIPE_PACKAGES.keys()),
                        key=f"stripe_pkg_{selected_key}",
                    )
                    pkg_price = STRIPE_PACKAGES[chosen_pkg]

                    if btn_col.button(
                        f"Pay ${pkg_price:.2f} via Stripe",
                        type="primary",
                        use_container_width=True,
                        key=f"stripe_btn_{selected_key}",
                    ):
                        checkout = create_job_checkout_session(
                            job_key=selected_key,
                            job_title=out_title,
                            package_name=chosen_pkg,
                            amount_usd=pkg_price,
                        )
                        if not checkout.ok:
                            st.error(checkout.error_message or "Could not create Stripe Checkout session.")
                        elif checkout.mode == "stripe_test" and checkout.checkout_url:
                            st.session_state["stripe_pending_sessions"][selected_key] = {
                                "session_id": checkout.session_id,
                                "amount_usd": pkg_price,
                                "package": chosen_pkg,
                            }
                            st.success("Stripe Checkout session created! Click below to complete payment:")
                            st.link_button(
                                "Proceed to Hosted Stripe Checkout ↗",
                                url=checkout.checkout_url,
                                type="primary",
                                use_container_width=True,
                            )
                        else:
                            # Sandbox pitch mode: complete payment immediately for smooth live demos
                            st.session_state["stripe_paid_jobs"][selected_key] = {
                                "session_id": checkout.session_id,
                                "amount_usd": pkg_price,
                                "package": chosen_pkg,
                            }
                            st.rerun()

                    st.caption(
                        f"Status: **Awaiting Payment** • Engine: `{get_stripe_mode_label()}`"
                        + (
                            ""
                            if is_stripe_configured()
                            else " (Add `STRIPE_SECRET_KEY` in Streamlit Secrets to launch live Stripe Test Checkout)"
                        )
                    )
                else:
                    if is_paid:
                        receipt = paid_jobs[selected_key]
                        st.success(
                            f"✅ Paid via Stripe (`${receipt['amount_usd']:.2f}` • {receipt['package']}) "
                            f"— Ref: `{receipt['session_id']}`"
                        )

                    st.markdown("#### Download Unlocked 300 DPI Outputs")
                    d1, d2, d3, d4 = st.columns(4)
                    d1.download_button(
                        "Single Photo (JPEG)",
                        data=current_output["proc_jpeg"],
                        file_name=f"{out_title}_photo.jpg",
                        mime="image/jpeg",
                        use_container_width=True,
                        key=f"dl_pj_{selected_key}",
                    )
                    d2.download_button(
                        "Single Photo (PNG)",
                        data=current_output["proc_png"],
                        file_name=f"{out_title}_photo.png",
                        mime="image/png",
                        use_container_width=True,
                        key=f"dl_pp_{selected_key}",
                    )
                    d3.download_button(
                        "Print Sheet (JPEG)",
                        data=current_output["sheet_jpeg"],
                        file_name=f"{out_title}_sheet.jpg",
                        mime="image/jpeg",
                        use_container_width=True,
                        key=f"dl_sj_{selected_key}",
                    )
                    d4.download_button(
                        "Print Sheet (PDF)",
                        data=current_output["sheet_pdf"],
                        file_name=f"{out_title}_sheet.pdf",
                        mime="application/pdf",
                        use_container_width=True,
                        key=f"dl_sp_{selected_key}",
                    )

    _render_footer()


def render_job_queue_view(storage: EphemeralSessionStorage) -> None:
    _render_header("Session Job Queue • Reopen, Rename, Export & Clear Active Session Jobs")

    jobs = storage.list_jobs()
    if not jobs:
        st.info("No processing jobs in the current session yet. Switch to **Portrait & Print Studio** to start.")
        _render_footer()
        return

    for job in jobs:
        with st.container(border=True):
            col_img, col_meta, col_actions = st.columns([1.0, 2.2, 1.5])
            with col_img:
                if job.processed_jpeg:
                    st.image(Image.open(io.BytesIO(job.processed_jpeg)), use_container_width=True)
            with col_meta:
                st.markdown(f"**{job.title}**")
                st.caption(
                    f"Source: `{job.source_filename}` • {job.width}×{job.height} {job.unit} @ {job.dpi} DPI • {job.created_at}"
                )
                new_name = st.text_input(
                    "Rename job",
                    value=job.title,
                    key=f"rename_input_{job.job_id}",
                    label_visibility="collapsed",
                )
                if st.button("Save Name", key=f"save_name_{job.job_id}"):
                    if storage.rename_job(job.job_id, new_name):
                        st.success("Job renamed.")
                        st.rerun()
            with col_actions:
                if st.button("Reopen in Studio", key=f"reopen_{job.job_id}", use_container_width=True):
                    st.session_state["active_job_id"] = job.job_id
                    st.session_state["_pending_nav_view"] = "Portrait & Print Studio"
                    st.rerun()
                if job.sheet_pdf:
                    st.download_button(
                        "Download Sheet PDF",
                        data=job.sheet_pdf,
                        file_name=f"{job.title}_sheet.pdf",
                        mime="application/pdf",
                        key=f"dl_pdf_{job.job_id}",
                        use_container_width=True,
                    )
                if st.button("Remove Job", key=f"del_{job.job_id}", use_container_width=True):
                    storage.delete_job(job.job_id)
                    if st.session_state.get("active_job_id") == job.job_id:
                        st.session_state.pop("active_job_id", None)
                    st.rerun()

    _render_footer()
