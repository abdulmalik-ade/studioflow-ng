from pathlib import Path
import streamlit as st

from config.settings import SETTINGS
from services.storage_manager import EphemeralSessionStorage


def inject_custom_css(css_path: Path) -> None:
    if css_path.exists():
        css_text = css_path.read_text(encoding="utf-8")
        st.markdown(f"<style>{css_text}</style>", unsafe_allow_html=True)


def render_sidebar(storage: EphemeralSessionStorage) -> str:
    """Render clean studio navigation and return the selected page view."""
    with st.sidebar:
        st.markdown(f"### 📸 {SETTINGS.app_name}")
        st.caption(SETTINGS.app_tagline)

        if "_pending_nav_view" in st.session_state:
            st.session_state["studio_active_view"] = st.session_state.pop("_pending_nav_view")

        active_view = st.radio(
            "Navigation",
            options=[
                "Portrait & Print Studio",
                "Session Job Queue",
            ],
            index=0,
            key="studio_active_view",
        )

        st.divider()
        jobs = storage.list_jobs()
        col_a, col_b = st.columns(2)
        col_a.metric("Session Jobs", len(jobs))
        col_b.metric("Print Standard", f"{SETTINGS.default_dpi} DPI")
        st.caption("Adjust output DPI (150 / 300 / 600) in Step 1.")

        st.divider()
        st.markdown(
            "<div class='privacy-badge'>"
            "<strong>Privacy Mode: Ephemeral Session</strong><br/>"
            f"Auto-expire: {SETTINGS.temp_file_ttl_minutes} min<br/>"
            f"Permanent storage: {'Enabled' if SETTINGS.retain_customer_images_by_default else 'Off by default'}"
            "</div>",
            unsafe_allow_html=True,
        )

        if st.button("Clear Session & Temp Files", use_container_width=True, key="sidebar_clear_btn"):
            storage.clear_current_session()
            st.session_state.pop("active_job_id", None)
            st.session_state.pop("batch_outputs", None)
            st.rerun()

    return active_view
