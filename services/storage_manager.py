from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import shutil
import tempfile
import time
from typing import Dict, List, Optional
import uuid

from config.settings import SETTINGS


@dataclass
class StudioJobRecord:
    job_id: str
    title: str
    created_at: str
    source_filename: str
    source_bytes: bytes
    preset_key: str
    width: float
    height: float
    unit: str
    dpi: int
    background_hex: str
    transparent_bg: bool
    remove_bg: bool
    brightness: float = 1.0
    contrast: float = 1.0
    sharpness: float = 1.0
    saturation: float = 1.0
    denoise_strength: int = 0
    paper_key: str = "4x6_in"
    copies: int = 6
    processed_jpeg: Optional[bytes] = None
    processed_png: Optional[bytes] = None
    sheet_jpeg: Optional[bytes] = None
    sheet_pdf: Optional[bytes] = None
    warnings: List[str] = field(default_factory=list)


class EphemeralSessionStorage:
    """Manages temporary session files and automatic TTL cleanup for customer privacy."""

    def __init__(self, session_token: Optional[str] = None, ttl_minutes: int = SETTINGS.temp_file_ttl_minutes):
        self.session_token = session_token or uuid.uuid4().hex[:12]
        self.ttl_seconds = max(60, int(ttl_minutes * 60))
        self.base_temp_root = Path(tempfile.gettempdir())
        self.session_dir = self.base_temp_root / f"{SETTINGS.temp_dir_prefix}{self.session_token}"
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.jobs: Dict[str, StudioJobRecord] = {}

    def write_temp_bytes(self, filename: str, data: bytes) -> Path:
        safe_name = Path(filename).name
        target = self.session_dir / f"{uuid.uuid4().hex[:8]}_{safe_name}"
        target.write_bytes(data)
        return target

    def cleanup_expired_sessions(self) -> int:
        """Delete temporary session directories older than ttl_seconds."""
        now = time.time()
        removed = 0
        for entry in self.base_temp_root.glob(f"{SETTINGS.temp_dir_prefix}*"):
            if not entry.is_dir():
                continue
            try:
                age = now - entry.stat().st_mtime
                if age > self.ttl_seconds:
                    shutil.rmtree(entry, ignore_errors=True)
                    removed += 1
            except OSError:
                continue
        return removed

    def clear_current_session(self) -> None:
        """Immediately wipe all temporary files and job records for this session."""
        self.jobs.clear()
        if self.session_dir.exists():
            shutil.rmtree(self.session_dir, ignore_errors=True)
        self.session_dir.mkdir(parents=True, exist_ok=True)

    def add_or_update_job(self, record: StudioJobRecord) -> StudioJobRecord:
        self.jobs[record.job_id] = record
        return record

    def rename_job(self, job_id: str, new_title: str) -> bool:
        cleaned = new_title.strip()
        if not cleaned or job_id not in self.jobs:
            return False
        self.jobs[job_id].title = cleaned
        return True

    def delete_job(self, job_id: str) -> bool:
        return self.jobs.pop(job_id, None) is not None

    def list_jobs(self) -> List[StudioJobRecord]:
        return list(reversed(list(self.jobs.values())))


def make_timestamp_label() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
