"""Filesystem locations used by the app (kept outside the install folder)."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def app_data_dir() -> Path:
    override = os.environ.get("TERABOX_SYNC_DATA")
    if override:
        base = Path(override)
    else:
        local = os.environ.get("LOCALAPPDATA") or str(Path.home())
        base = Path(local) / "TeraboxSync"
    base.mkdir(parents=True, exist_ok=True)
    return base


def config_path() -> Path:
    return app_data_dir() / "config.json"


def state_db_path() -> Path:
    return app_data_dir() / "state.db"


def logs_dir() -> Path:
    d = app_data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def browser_profile_dir() -> Path:
    d = app_data_dir() / "browser_profile"
    d.mkdir(parents=True, exist_ok=True)
    return d


def downloads_dir() -> Path:
    d = Path(os.path.expanduser("~")) / "Downloads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def session_backup_path() -> Path:
    """Local-only backup of the signed-in Terabox cookies (never shared or committed)."""
    return app_data_dir() / "session_key.json"


def resource_path(*parts: str) -> Path:
    """Return the path of a bundled resource (works frozen with PyInstaller)."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        candidates = [base / "terabox_sync" / "web", base / "web"]
        for cand in candidates:
            if cand.exists():
                return cand.joinpath(*parts)
        return candidates[0].joinpath(*parts)
    return Path(__file__).resolve().parent.joinpath("web", *parts)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def launch_command() -> str:
    """Command line used for the 'Start with Windows' registry entry."""
    if is_frozen():
        return f'"{Path(sys.executable).resolve()}" --minimized'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    launcher = exe if not pythonw.exists() else pythonw
    entry = Path(__file__).resolve().parent.parent / "run.pyw"
    return f'"{launcher}" "{entry}" --minimized'
