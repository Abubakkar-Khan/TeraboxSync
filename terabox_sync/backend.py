"""Adapter that exposes the Terabox client through the interface the engine expects."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

from .paths import app_data_dir, browser_profile_dir
from .terabox import RemoteEntry, TeraboxClient


class TeraboxBackend:
    def __init__(self, visible_browser: bool = False, profile_dir: Optional[Path] = None, marker_path: Optional[Path] = None):
        self.profile_dir = profile_dir or browser_profile_dir()
        self.marker_path = marker_path or (app_data_dir() / "session.json")
        self.visible_browser = bool(visible_browser)
        self.client = TeraboxClient(self.profile_dir, visible_browser=self.visible_browser)

    # ------------------------------------------------------------------ session
    def has_saved_session(self) -> bool:
        try:
            return self.marker_path.exists() and (self.profile_dir / "Default").exists()
        except OSError:
            return False

    def _mark_connected(self) -> None:
        try:
            self.marker_path.write_text(
                json.dumps({"connected_at": time.time(), "profile": str(self.profile_dir)}, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            pass

    def ensure_connected(self) -> Optional[bool]:
        """True=signed in, False=logged out, None=Terabox unreachable (session may be valid)."""
        ok = self.client.check_session()
        if ok is True:
            self._mark_connected()
        return ok

    def login(self, cancel_event, timeout_s: Optional[int] = None) -> bool:
        ok = self.client.login_interactive(cancel_event, timeout_s=timeout_s)
        if ok:
            self._mark_connected()
        return ok

    def import_session(self, text: str) -> bool:
        """Last-resort sign-in: adopt a Terabox cookie pasted by the user."""
        ok = self.client.import_session(text)
        if ok:
            self._mark_connected()
        return ok

    def sign_out(self) -> None:
        try:
            self.client.sign_out()
        finally:
            try:
                self.marker_path.unlink(missing_ok=True)
            except OSError:
                pass

    def set_visible_browser(self, visible: bool) -> None:
        visible = bool(visible)
        if visible != self.visible_browser:
            self.visible_browser = visible
            self.client.visible_browser = visible
            self.client.close()

    def release_browser(self) -> None:
        """Close the idle browser context; the signed-in profile stays on disk."""
        self.client.close()

    def abort(self) -> None:
        try:
            self.client.abort()
        except Exception:
            pass

    def shutdown(self) -> None:
        try:
            self.client.shutdown()
        except Exception:
            pass

    # ------------------------------------------------------------------ remote operations
    def list_dir(self, remote_path: str) -> list[RemoteEntry]:
        return self.client.list_dir(remote_path)

    def mkdir(self, remote_path: str) -> None:
        self.client.mkdir(remote_path)

    def delete_paths(self, remote_paths: list[str]) -> None:
        self.client.delete_paths(remote_paths)

    def copy_paths(self, remote_paths: list[str], dest: str) -> None:
        self.client.copy_paths(remote_paths, dest)

    def move_paths(self, remote_paths: list[str], dest: str) -> None:
        self.client.move_paths(remote_paths, dest)

    def rename_path(self, remote_path: str, new_name: str) -> None:
        self.client.rename_path(remote_path, new_name)

    def download_file(self, remote_path: str, dest_dir: Path | str) -> dict:
        return self.client.download_file(remote_path, dest_dir)

    def upload_file(self, local_path, remote_dir: str, progress_cb=None) -> RemoteEntry:
        return self.client.upload_file(local_path, remote_dir, progress_cb=progress_cb)
