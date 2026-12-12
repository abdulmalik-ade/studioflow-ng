from pathlib import Path
import streamlit as st

from config.settings import SETTINGS
from services.storage_manager import EphemeralSessionStorage
from ui.sidebar import inject_custom_css, render_sidebar
from ui.workspace import (
    render_job_queue_view,
    render_revenue_view,
    render_studio_workspace,
)


def _get_session_storage() -> EphemeralSessionStorage:
    if "ephemeral_storage" not in st.session_state:
        st.session_state["ephemeral_storage"] = EphemeralSessionStorage(
            ttl_minutes=SETTINGS.temp_file_ttl_minutes
        )
    storage: EphemeralSessionStorage = st.session_state["ephemeral_storage"]
    for method_name in ("cleanup_expired_sessions", "purge_expired", "cleanup_expired_files"):
        fn = getattr(storage, method_name, None)
        if callable(fn):
            fn()
            break
    return storage


def main() -> None:
    st.set_page_config(
        page_title=SETTINGS.app_name,
        page_icon="📸",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_custom_css(Path("assets/styles.css"))
    storage = _get_session_storage()
    active_view = render_sidebar(storage)

    if active_view == "Portrait & Print Studio":
        render_studio_workspace(storage)
    elif active_view == "Session Job Queue":
        render_job_queue_view(storage)
    else:
        render_revenue_view(storage)


if __name__ == "__main__":
    main()
