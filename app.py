from pathlib import Path
import sys
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import SETTINGS
from services.storage_manager import EphemeralSessionStorage
from ui.sidebar import inject_custom_css, render_sidebar
from ui.workspace import render_job_queue_view, render_studio_workspace


def _get_session_storage() -> EphemeralSessionStorage:
    if "session_token" not in st.session_state:
        st.session_state["session_token"] = None

    if "storage_manager" not in st.session_state:
        manager = EphemeralSessionStorage(
            session_token=st.session_state["session_token"],
            ttl_minutes=SETTINGS.temp_file_ttl_minutes,
        )
        st.session_state["session_token"] = manager.session_token
        manager.cleanup_expired_sessions()
        st.session_state["storage_manager"] = manager

    return st.session_state["storage_manager"]


def main() -> None:
    st.set_page_config(
        page_title=f"{SETTINGS.app_name} — {SETTINGS.app_tagline}",
        page_icon="📸",
        layout="wide",
    )

    inject_custom_css(PROJECT_ROOT / "assets" / "styles.css")
    storage = _get_session_storage()
    active_view = render_sidebar(storage)

    if active_view == "Session Job Queue":
        render_job_queue_view(storage)
    else:
        render_studio_workspace(storage)


if __name__ == "__main__":
    main()
