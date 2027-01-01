"""Desktop application shell: pywebview window, tray integration and JS API."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Optional

from . import APP_NAME, __version__
from .backend import TeraboxBackend
from .config import EDITABLE_KEYS, Config, normalize_remote_base
from .engine import SyncEngine
from .paths import app_data_dir, browser_profile_dir, is_frozen, launch_command, logs_dir, resource_path
from .state import SyncState
from .terabox import redact_sensitive
from .tray import TrayController, make_icon_image

logger = logging.getLogger("terabox_sync")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "TeraboxSync"
_MUTEX_HANDLE = None


# --------------------------------------------------------------------------- infra
class _RedactFormatter(logging.Formatter):
    """Never write session cookies or tokens into app.log."""

    def format(self, record: logging.LogRecord) -> str:
        return redact_sensitive(super().format(record))


def setup_logging(debug: bool = False) -> None:
    root = logging.getLogger("terabox_sync")
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    root.propagate = False
    if root.handlers:
        return
    try:
        fh = RotatingFileHandler(logs_dir() / "app.log", maxBytes=1_500_000, backupCount=3, encoding="utf-8")
        fh.setFormatter(_RedactFormatter("%(asctime)s  %(levelname)-7s %(message)s"))
        root.addHandler(fh)
    except Exception:
        pass
    if debug or not is_frozen():
        sh = logging.StreamHandler()
        sh.setFormatter(_RedactFormatter("%(levelname)s %(name)s: %(message)s"))
        sh.setLevel(logging.DEBUG if debug else logging.WARNING)
        root.addHandler(sh)


def acquire_single_instance():
    global _MUTEX_HANDLE
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, "Local\\TeraboxSyncSingleInstanceMutex")
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            return None
        _MUTEX_HANDLE = handle
        return handle
    except Exception:
        return True


def set_clipboard_text(text: str) -> bool:
    """Copy redacted text to the Windows clipboard (no external dependencies)."""
    import ctypes

    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p

        data = (text or "").encode("utf-16-le") + b"\x00\x00"
        handle = kernel32.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
        if not handle:
            return False
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            kernel32.GlobalFree(handle)
            return False
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(handle)
        if not user32.OpenClipboard(None):
            kernel32.GlobalFree(handle)
            return False
        try:
            user32.EmptyClipboard()
            if not user32.SetClipboardData(13, handle):  # CF_UNICODETEXT
                kernel32.GlobalFree(handle)
                return False
            handle = None
            return True
        finally:
            user32.CloseClipboard()
    except Exception:
        return False


def show_message(title: str, text: str) -> None:
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)
    except Exception:
        pass


def set_autostart(enabled: bool) -> bool:
    try:
        import winreg

        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, launch_command())
            else:
                try:
                    winreg.DeleteValue(key, RUN_VALUE)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        logger.exception("Could not update Windows autostart setting")
        return False


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002 - stdlib signature
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def start_static_server(directory: Path) -> tuple[ThreadingHTTPServer, int]:
    handler = partial(_QuietHandler, directory=str(directory))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, name="terabox-sync-web", daemon=True)
    thread.start()
    return server, port


def ensure_window_icon() -> Optional[str]:
    # New filename + always regenerate: older builds cached a blue icon at app.ico
    # that Windows kept showing even after the PHI mark was updated.
    ico = app_data_dir() / "app-window.ico"
    try:
        img = make_icon_image(256)
        img.save(ico, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        stale = app_data_dir() / "app.ico"
        if stale.exists():
            try:
                stale.unlink()
            except OSError:
                pass
        return str(ico)
    except Exception:
        logger.debug("Could not create window icon", exc_info=True)
        return None


# --------------------------------------------------------------------------- app
class App:
    def __init__(self, config: Config, state: SyncState, engine: SyncEngine):
        self.config = config
        self.state = state
        self.engine = engine
        self.window = None
        self.tray: Optional[TrayController] = None
        self.ui_ready = False
        self.quitting = False
        self._pending: list[tuple[str, dict]] = []
        self._pending_lock = threading.Lock()
        self._hide_notified = False

    # ---- engine -> UI events
    def emit(self, type_: str, payload: Optional[dict] = None) -> None:
        payload = payload or {}
        if not self.ui_ready:
            with self._pending_lock:
                if type_ == "state":
                    self._pending = [e for e in self._pending if e[0] != "state"]
                self._pending.append((type_, payload))
                self._pending = self._pending[-40:]
            return
        self._send(type_, payload)

    def _send(self, type_: str, payload: dict) -> None:
        win = self.window
        if win is None:
            return
        try:
            js = "window.__tsEvent && window.__tsEvent(%s, %s);" % (
                json.dumps(type_),
                json.dumps(payload, ensure_ascii=False, default=str),
            )
            win.evaluate_js(js)
        except Exception:
            logger.debug("evaluate_js failed", exc_info=True)

    def flush_pending(self) -> None:
        with self._pending_lock:
            pending = self._pending
            self._pending = []
        for type_, payload in pending:
            self._send(type_, payload)

    # ---- window / tray
    def show_window(self) -> None:
        win = self.window
        if win is None:
            return
        try:
            win.show()
        except Exception:
            pass
        try:
            win.restore()
        except Exception:
            pass

    def hide_to_tray(self) -> None:
        win = self.window
        if win is None:
            return
        try:
            win.hide()
        except Exception:
            logger.debug("hide failed", exc_info=True)
        if not self._hide_notified and self.tray is not None:
            self._hide_notified = True
            self.tray.notify("Terabox Sync", "Still syncing in the background. Click the tray icon to reopen.")

    def on_closing(self, *args):
        logger.info(
            "Close requested (quitting=%s, minimize_to_tray=%s, tray=%s)",
            self.quitting,
            self.config.get("minimize_to_tray"),
            bool(self.tray is not None and self.tray.available),
        )
        if self.quitting:
            return True
        if self.config.get("minimize_to_tray") and self.tray is not None and self.tray.available:
            self.hide_to_tray()
            return False
        threading.Thread(target=self.quit, name="terabox-sync-quit", daemon=True).start()
        return False

    def quit(self) -> None:
        if self.quitting:
            return
        self.quitting = True
        logger.info("Quitting application")
        try:
            if self.tray is not None:
                self.tray.stop()
        except Exception:
            pass
        try:
            self.engine.stop(timeout=6.0)
        except Exception:
            logger.debug("engine stop failed", exc_info=True)
        try:
            self.state.close()
        except Exception:
            pass
        try:
            win = self.window
            if win is not None:
                win.destroy()
        except Exception:
            logger.debug("window destroy failed", exc_info=True)

    def tray_toggle_pause(self) -> None:
        if self.engine.paused:
            self.engine.request_resume()
        else:
            self.engine.request_pause()
        if self.tray is not None:
            timer = threading.Timer(0.35, self.tray.refresh)
            timer.daemon = True
            timer.start()


# --------------------------------------------------------------------------- JS API
class Api:
    def __init__(self, app: App):
        self._app = app

    # ---- state
    def ui_ready(self) -> dict:
        self._app.ui_ready = True
        self._app.flush_pending()
        return self._app.engine.snapshot()

    def get_state(self) -> dict:
        return self._app.engine.snapshot()

    # ---- onboarding / settings
    def choose_folder(self) -> dict:
        win = self._app.window
        if win is None:
            return {"ok": False, "error": "Window is not ready."}
        try:
            import webview

            result = win.create_file_dialog(webview.FOLDER_DIALOG)
        except Exception as exc:
            logger.exception("Folder dialog failed")
            return {"ok": False, "error": f"Could not open the folder picker: {exc}"}
        if not result:
            return {"ok": False}
        chosen = result[0] if isinstance(result, (list, tuple)) else str(result)
        if not chosen:
            return {"ok": False}
        chosen = os.path.abspath(chosen)
        if not os.path.isdir(chosen):
            return {"ok": False, "error": "That folder does not exist."}
        try:
            data_dir = os.path.normcase(str(app_data_dir()))
            cand = os.path.normcase(chosen)
            if cand == data_dir or cand.startswith(data_dir + os.sep) or cand.startswith(os.path.normcase(str(browser_profile_dir())) + os.sep):
                return {"ok": False, "error": "Please choose a folder outside the Terabox Sync app-data folder."}
        except Exception:
            pass
        old = self._app.config.snapshot()
        if old.get("local_root") == chosen:
            self._app.engine.request_sync_now()
            return {"ok": True, "path": chosen, "unchanged": True}
        # Changing folder starts fresh bookkeeping for the new folder (mirroring into <base>/<folder name>).
        self._app.config.update({"local_root": chosen})
        self._app.engine.request_reload(old)
        return {"ok": True, "path": chosen}

    def save_settings(self, values: Any) -> dict:
        if not isinstance(values, dict):
            return {"ok": False, "error": "Invalid settings."}
        cfg = self._app.config
        old = cfg.snapshot()
        new_values: dict[str, Any] = {}
        for key in EDITABLE_KEYS:
            if key in values:
                new_values[key] = values[key]
        if not new_values:
            return {"ok": True}
        if "remote_base" in new_values:
            nb = normalize_remote_base(str(new_values["remote_base"] or ""))
            if len([p for p in nb.split("/") if p]) > 12:
                return {"ok": False, "error": "That remote folder path is too deep."}
            new_values["remote_base"] = nb
        if "start_with_windows" in new_values:
            want = bool(new_values["start_with_windows"])
            if want != bool(old.get("start_with_windows")):
                if not set_autostart(want):
                    new_values["start_with_windows"] = bool(old.get("start_with_windows"))
        updated = cfg.update(new_values)
        self._app.engine.request_reload(old)
        return {
            "ok": True,
            "settings": updated,
            "changed_remote": old.get("remote_base") != updated.get("remote_base"),
            "autostart_failed": "start_with_windows" in values and bool(values.get("start_with_windows")) != bool(updated.get("start_with_windows")),
        }

    # ---- Terabox connection
    def connect_terabox(self) -> dict:
        self._app.engine.request_connect()
        return {"ok": True}

    def import_session(self, text: Any) -> dict:
        if not isinstance(text, str) or not text.strip():
            return {"ok": False, "error": "Paste your Terabox session key first."}
        if len(text) > 20000:
            return {"ok": False, "error": "That text is too long to be a session key."}
        self._app.engine.request_import_session(text.strip())
        return {"ok": True}

    def cancel_login(self) -> dict:
        self._app.engine.request_cancel_login()
        return {"ok": True}

    def sign_out(self) -> dict:
        self._app.engine.request_sign_out()
        return {"ok": True}

    # ---- sync controls
    def sync_now(self) -> dict:
        self._app.engine.request_sync_now()
        return {"ok": True}

    def pause_sync(self) -> dict:
        self._app.engine.request_pause()
        self._refresh_tray_soon()
        return {"ok": True}

    def resume_sync(self) -> dict:
        self._app.engine.request_resume()
        self._refresh_tray_soon()
        return {"ok": True}

    def _refresh_tray_soon(self) -> None:
        tray = self._app.tray
        if tray is not None:
            timer = threading.Timer(0.35, tray.refresh)
            timer.daemon = True
            timer.start()

    # ---- misc
    def open_local_folder(self) -> dict:
        root = self._app.config.get("local_root") or ""
        try:
            if root and os.path.isdir(root):
                os.startfile(root)  # type: ignore[attr-defined]
                return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": redact_sensitive(str(exc))}
        return {"ok": False, "error": "The sync folder is not available."}

    def open_remote_folder(self) -> dict:
        cfg = self._app.config.snapshot()
        root = cfg.get("local_root") or ""
        base = normalize_remote_base(str(cfg.get("remote_base") or ""))
        name = ""
        if root:
            raw = root.rstrip("\\/")
            name = os.path.basename(raw) or raw.split(":")[0] or "Sync"
        remote = f"{base}/{name}" if base != "/" else f"/{name}"
        url = "https://www.terabox.com/main?category=all&path=" + urllib.parse.quote(remote, safe="/")
        try:
            webbrowser.open(url)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": redact_sensitive(str(exc))}

    # ---- Terabox file manager
    def fm_list(self, path: Any) -> dict:
        return self._app.engine.fm_list(str(path or "/"))

    def fm_mkdir(self, parent: Any, name: Any) -> dict:
        return self._app.engine.fm_mkdir(str(parent or "/"), str(name or ""))

    def fm_copy(self, paths: Any, dest: Any) -> dict:
        if not isinstance(paths, list) or not paths:
            return {"ok": False, "error": "Select at least one item to copy."}
        return self._app.engine.fm_copy([str(p) for p in paths], str(dest or "/"))

    def fm_move(self, paths: Any, dest: Any) -> dict:
        if not isinstance(paths, list) or not paths:
            return {"ok": False, "error": "Select at least one item to move."}
        return self._app.engine.fm_move([str(p) for p in paths], str(dest or "/"))

    def fm_delete(self, paths: Any) -> dict:
        if not isinstance(paths, list) or not paths:
            return {"ok": False, "error": "Select at least one item to delete."}
        return self._app.engine.fm_delete([str(p) for p in paths])

    def fm_rename(self, path: Any, new_name: Any) -> dict:
        return self._app.engine.fm_rename(str(path or ""), str(new_name or ""))

    def fm_download(self, path: Any) -> dict:
        return self._app.engine.fm_download(str(path or ""))

    def open_terabox_path(self, path: Any) -> dict:
        raw = str(path or "/").strip() or "/"
        encoded = urllib.parse.quote(raw if raw.startswith("/") else "/" + raw, safe="/")
        url = "https://www.terabox.com/main?category=all&path=" + encoded
        try:
            webbrowser.open(url)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": redact_sensitive(str(exc))}

    def export_logs_csv(self, rows: Any = None) -> dict:
        """Export the redacted activity log as a CSV file in Downloads."""
        source = rows if isinstance(rows, list) and rows else (self._app.engine.snapshot().get("logs") or [])
        downloads = Path(os.path.expanduser("~")) / "Downloads"
        try:
            downloads.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            target = downloads / f"terabox-sync-activity-{stamp}.csv"
            with target.open("w", encoding="utf-8-sig", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["Time", "Level", "Message"])
                for row in source:
                    if not isinstance(row, dict):
                        continue
                    when = row.get("time") or row.get("at") or ""
                    if isinstance(when, (int, float)):
                        when = datetime.fromtimestamp(float(when)).strftime("%Y-%m-%d %H:%M:%S")
                    w.writerow([
                        str(when),
                        str(row.get("level") or "info"),
                        redact_sensitive(str(row.get("message") or row.get("text") or "")),
                    ])
            return {"ok": True, "path": str(target), "count": len(source)}
        except Exception as exc:
            return {"ok": False, "error": redact_sensitive(str(exc))}

    def open_logs_folder(self) -> dict:
        try:
            os.startfile(str(logs_dir()))  # type: ignore[attr-defined]
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": redact_sensitive(str(exc))}

    def copy_text(self, text: Any) -> dict:
        clean = redact_sensitive(str(text or "")).strip()
        if not clean:
            return {"ok": False, "error": "Nothing to copy."}
        return {"ok": set_clipboard_text(clean)}

    def quit_app(self) -> dict:
        threading.Thread(target=self._app.quit, name="terabox-sync-quit", daemon=True).start()
        return {"ok": True}


# --------------------------------------------------------------------------- main
def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="TeraboxSync", add_help=True)
    parser.add_argument("--minimized", action="store_true", help="Start hidden in the system tray")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging and dev tools")
    args, _unknown = parser.parse_known_args(sys.argv[1:] if argv is None else argv)

    # Windowed (no console) builds have no stdout/stderr; give libraries a safe sink.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    setup_logging(args.debug)

    def _excepthook(exc_type, exc, tb):
        logger.error("Unhandled exception:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))

    sys.excepthook = _excepthook

    if acquire_single_instance() is None:
        show_message(APP_NAME, "Terabox Sync is already running.\n\nLook for the Terabox Sync icon in the system tray (bottom-right of the taskbar).")
        return 0

    config = Config()
    if config.get("start_with_windows"):
        # Keep the Run entry pointing at this exe (e.g. after the app was moved or updated).
        set_autostart(True)
    state = SyncState(app_data_dir() / "state.db")
    backend = TeraboxBackend(visible_browser=bool(config.get("visible_browser")))
    app_holder: dict[str, App] = {}

    def emit(type_: str, payload: dict) -> None:
        app = app_holder.get("app")
        if app is not None:
            app.emit(type_, payload)

    engine = SyncEngine(config, state, backend, emit)
    app = App(config, state, engine)
    app_holder["app"] = app
    api = Api(app)

    server, port = start_static_server(resource_path())
    url = f"http://127.0.0.1:{port}/index.html?v={__version__}"

    debug = args.debug or os.environ.get("TERABOX_SYNC_DEBUG") == "1"
    hidden = bool(args.minimized) and bool(config.get("local_root")) and os.path.isdir(config.get("local_root") or "")

    import webview

    window = webview.create_window(
        APP_NAME,
        url=url,
        js_api=api,
        width=1140,
        height=780,
        min_size=(980, 680),
        hidden=hidden,
        background_color="#f0efeb",  # PHI warm paper (matches the UI ground; no flash on load)
        text_select=False,
        confirm_close=False,
    )
    app.window = window
    window.events.closing += app.on_closing

    def _after_start():
        tray = TrayController(
            on_show=app.show_window,
            on_sync_now=engine.request_sync_now,
            on_toggle_pause=app.tray_toggle_pause,
            on_quit=app.quit,
            is_paused=lambda: engine.paused,
        )
        app.tray = tray
        started = tray.start()
        if started:
            logger.info("System tray icon started")
        else:
            logger.warning("System tray icon is not available; the window will close normally.")
            if hidden:
                try:
                    window.show()
                except Exception:
                    pass
        engine.start()
        if os.environ.get("TERABOX_SYNC_SMOKE") == "1":
            threading.Thread(target=_smoke_probe, name="terabox-sync-smoke", daemon=True).start()
        if os.environ.get("TERABOX_SYNC_SMOKE_PW") == "1":
            threading.Thread(target=_smoke_pw_check, name="terabox-sync-smoke-pw", daemon=True).start()

    def _smoke_pw_check():
        """Automated smoke-test hook: confirm the bundled Playwright driver can launch Chrome."""
        from .terabox import TeraboxClient

        client = None
        try:
            client = TeraboxClient(browser_profile_dir(), visible_browser=False)
            client._launch(headless=True)
            ua = client._page.evaluate("navigator.userAgent")
            logger.info("SMOKE_PW: %s", ua)
        except Exception as exc:
            logger.info("SMOKE_PW_ERROR: %r", exc)
        finally:
            if client is not None:
                try:
                    client.shutdown()
                except Exception:
                    pass

    def _smoke_probe():
        """Automated smoke-test hook: confirm the real window rendered our UI and API."""
        js = (
            "(function(){try{"
            "var t=document.getElementById('heroTitle');"
            "var f=document.getElementById('footerLeft');"
            "return JSON.stringify({title:t?t.textContent:'MISSING',footer:f?f.textContent:'',"
            "api:!!(window.pywebview&&window.pywebview.api)});"
            "}catch(e){return 'ERR '+e;}})()"
        )
        res = ""
        last_error = ""
        # Never call evaluate_js before the page is ready: it blocks the UI thread.
        try:
            if not window.events._pywebviewready.wait(30):
                last_error = "window did not become ready in time"
        except Exception as exc:
            last_error = repr(exc)
        deadline = time.time() + 20.0
        while time.time() < deadline and not last_error:
            try:
                res = str(window.evaluate_js(js) or "")
                last_error = ""
                if '"api":true' in res and "Getting things ready" not in res and '"title":""' not in res:
                    break
            except Exception as exc:  # window still starting up
                last_error = repr(exc)
            time.sleep(0.5)
        if last_error and not res:
            logger.info("SMOKE_UI_FAIL: %s", last_error)
        else:
            logger.info("SMOKE_UI: %s", res)

    icon = ensure_window_icon()
    logger.info("Starting %s v%s (frozen=%s, hidden=%s)", APP_NAME, __version__, is_frozen(), hidden)
    try:
        webview.start(_after_start, gui="edgechromium", debug=debug, icon=icon)
    except Exception:
        logger.exception("Webview failed with edgechromium; retrying with default GUI")
        try:
            webview.start(_after_start, debug=debug, icon=icon)
        except Exception:
            logger.exception("Webview failed to start")
            show_message(APP_NAME, "Terabox Sync could not open its window.\n\nMake sure the Microsoft Edge WebView2 runtime is installed, then try again.")
            return 1
    finally:
        try:
            server.shutdown()
        except Exception:
            pass
    # Make sure the engine is stopped even if the window was closed some other way.
    if not app.quitting:
        try:
            app.quitting = True
            engine.stop(timeout=5.0)
            state.close()
        except Exception:
            pass
    return 0
