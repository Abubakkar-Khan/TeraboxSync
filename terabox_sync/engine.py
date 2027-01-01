"""Sync engine: watches the local folder and mirrors it to Terabox.

The engine owns a single worker thread.  Everything that talks to Terabox or
touches local files happens on that thread; the UI only reads snapshots and
sends commands through a thread-safe queue.
"""

from __future__ import annotations

import fnmatch
import hashlib
import logging
import os
import queue
import random
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from . import __version__
from .config import Config, normalize_remote_base
from .paths import browser_profile_dir, app_data_dir
from .state import FileRecord, SyncState
from .terabox import (
    AuthExpired,
    RemoteEntry,
    RemoteNotFound,
    TeraboxError,
    TeraboxNetworkError,
    normalize_remote_path,
    redact_sensitive,
)

logger = logging.getLogger("terabox_sync")

IGNORE_FILE_NAMES = {"desktop.ini", "thumbs.db", ".ds_store"}
IGNORE_DIR_NAMES = {"$recycle.bin", "system volume information"}
# Office owner/lock files ("~$document.docx") are temporary and often locked.
IGNORE_FILE_PREFIXES = ("~$",)


def _parse_ignore_patterns(value: str) -> list[str]:
    out = []
    for raw in str(value or "").replace(",", "\n").splitlines():
        pat = raw.strip()
        if not pat or pat.startswith("#"):
            continue
        out.append(pat.replace("\\", "/"))
    return out


def _load_ignore_patterns(root: str, configured: str = "") -> list[str]:
    pats = _parse_ignore_patterns(configured)
    for name in (".teraboxignore", ".terabox-sync-ignore"):
        try:
            p = Path(root) / name
            if p.is_file():
                pats.extend(_parse_ignore_patterns(p.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            continue
    # de-dupe while preserving order
    seen = set()
    out = []
    for p in pats:
        k = p.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(p)
    return out


def _is_ignored(rel: str, name: str, is_dir: bool, patterns: list[str]) -> bool:
    if not patterns:
        return False
    rel_n = rel.replace("\\", "/")
    name_n = name
    for pat in patterns:
        p = pat.rstrip("/")
        if not p:
            continue
        # basename match
        if fnmatch.fnmatch(name_n.lower(), p.lower()):
            return True
        # relative path match
        if fnmatch.fnmatch(rel_n.lower(), p.lower()):
            return True
        # directory prefix match (pattern like logs/ or logs/**)
        if is_dir and (rel_n.lower() == p.lower() or rel_n.lower().startswith(p.lower() + "/")):
            return True
        if p.endswith("/**") and rel_n.lower().startswith(p[:-3].lower().rstrip("/") + "/"):
            return True
    return False

DEBOUNCE_SECONDS = 1.6
MAX_DEBOUNCE_SECONDS = 25.0
RETRY_BASE_SECONDS = 20.0
RETRY_MAX_SECONDS = 300.0


# --------------------------------------------------------------------------- helpers
def remote_root_for(cfg: dict) -> str:
    base = normalize_remote_base(str(cfg.get("remote_base") or ""))
    name = local_folder_name(str(cfg.get("local_root") or ""))
    return f"{base}/{name}" if base != "/" else f"/{name}"


def local_folder_name(root: str) -> str:
    raw = (root or "").rstrip("\\/")
    if not raw:
        return "Sync"
    name = os.path.basename(raw)
    if not name:
        # Drive root such as "C:\"
        drive = raw.split(":")[0].replace("\\", "").replace("/", "")
        name = drive or "Sync"
    return name


def join_remote(base: str, rel: str) -> str:
    base = base.rstrip("/")
    rel = rel.strip("/")
    if not rel:
        return base or "/"
    return f"{base}/{rel}" if base else f"/{rel}"


def dirname_remote(path: str) -> str:
    parent = path.rsplit("/", 1)[0]
    return parent or "/"


def basename_remote(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def content_hash(path: str) -> str:
    h = hashlib.blake2b(digest_size=16)
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


@dataclass
class LocalFile:
    rel: str
    path: str
    size: int
    mtime_ns: int

    @property
    def name(self) -> str:
        return self.rel.rsplit("/", 1)[-1]


def scan_local(root: str, settle_seconds: float = 0.9, ignore_patterns: list[str] | None = None) -> tuple[dict[str, LocalFile], set[str]]:
    """Return (files by relative path, directories as relative paths)."""
    files: dict[str, LocalFile] = {}
    dirs: set[str] = set()
    patterns = list(ignore_patterns or [])
    now = time.time()
    stack: list[tuple[str, str]] = [("", root)]
    while stack:
        rel_dir, abs_dir = stack.pop()
        try:
            iterator = os.scandir(abs_dir)
        except OSError:
            continue
        try:
            with iterator:
                for entry in iterator:
                    name = entry.name
                    low = name.lower()
                    rel = f"{rel_dir}/{name}" if rel_dir else name
                    if low in IGNORE_FILE_NAMES or name.startswith(IGNORE_FILE_PREFIXES):
                        continue
                    if _is_ignored(rel, name, False, patterns):
                        continue
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if low in IGNORE_DIR_NAMES:
                                continue
                            if _is_ignored(rel, name, True, patterns):
                                continue
                            full = entry.path
                            if hasattr(os.path, "isjunction") and os.path.isjunction(full):
                                continue
                            dirs.add(rel)
                            stack.append((rel, full))
                        elif entry.is_file(follow_symlinks=False):
                            st = entry.stat(follow_symlinks=False)
                            # A file that was modified a split second ago may still be
                            # being written by another program; the watcher will pick
                            # it up again once it settles.
                            if settle_seconds and 0 <= (now - st.st_mtime) < settle_seconds:
                                continue
                            try:
                                with open(entry.path, "rb"):
                                    pass
                            except OSError:
                                continue
                            files[rel] = LocalFile(rel, entry.path, st.st_size, st.st_mtime_ns)
                    except OSError:
                        continue
        except OSError:
            continue
    return files, dirs


class _RemoteCache:
    def __init__(self, backend):
        self.backend = backend
        self._cache: dict[str, Optional[dict[str, Any]]] = {}

    def get(self, rpath: str, fresh: bool = False) -> Optional[dict[str, Any]]:
        if not fresh and rpath in self._cache:
            return self._cache[rpath]
        try:
            entries = self.backend.list_dir(rpath)
            mapping = {e.name: e for e in entries}
        except RemoteNotFound:
            mapping = None
        self._cache[rpath] = mapping
        return mapping

    def put(self, rpath: str, mapping: Optional[dict[str, Any]]) -> None:
        self._cache[rpath] = mapping

    def invalidate(self, rpath: str) -> None:
        self._cache.pop(rpath, None)


@dataclass
class UploadTask:
    rel: str
    path: str
    remote_dir: str
    remote_path: str
    name: str
    size: int
    mtime_ns: int
    reason: str  # "new" | "changed" | "restore"
    content_hash: Optional[str] = None


class _CommandQueue(queue.Queue):
    """Command queue that wakes the idle engine on every put."""

    def __init__(self, wake: threading.Event):
        super().__init__()
        self._wake = wake

    def put(self, item, *args, **kwargs) -> None:
        super().put(item, *args, **kwargs)
        self._wake.set()

    def pending(self) -> bool:
        with self.mutex:
            return bool(self.queue)


@dataclass
class DeleteTask:
    remote_path: str
    rel_path: str
    is_dir: bool


# --------------------------------------------------------------------------- pacing
class _PassInterrupted(Exception):
    """Raised when a sync pass must stop at a safe boundary."""

    def __init__(self, reason: str = "pause"):
        super().__init__(reason)
        self.reason = reason


class _Pacer:
    """Human-like rests between remote actions (configurable in Settings → Sync pace).

    Uploads happen one file at a time with a random gap in between.  After every
    ``batch_size`` uploads the engine takes a longer, random break.  Metadata
    actions (folder creation, deletes, replacing a file) get a short pause too.
    All waits are short interruptible slices so Pause / Quit react immediately.
    """

    def __init__(self, engine, cfg: dict):
        self.engine = engine
        self.upload_gap = (self._num(cfg, "upload_gap_min", 0.0), self._num(cfg, "upload_gap_max", 0.0))
        self.op_delay = (self._num(cfg, "op_delay_min", 0.0), self._num(cfg, "op_delay_max", 0.0))
        self.batch_size = int(self._num(cfg, "batch_size", 0))
        self.batch_break = (self._num(cfg, "batch_break_min", 0.0), self._num(cfg, "batch_break_max", 0.0))

    def configure(self, cfg: dict) -> None:
        self.upload_gap = (self._num(cfg, "upload_gap_min", 0.0), self._num(cfg, "upload_gap_max", 0.0))
        self.op_delay = (self._num(cfg, "op_delay_min", 0.0), self._num(cfg, "op_delay_max", 0.0))
        self.batch_size = int(self._num(cfg, "batch_size", 0))
        self.batch_break = (self._num(cfg, "batch_break_min", 0.0), self._num(cfg, "batch_break_max", 0.0))

    @staticmethod
    def _num(cfg: dict, key: str, default: float) -> float:
        try:
            val = float(cfg.get(key, default))
        except (TypeError, ValueError):
            return default
        return max(0.0, val)

    @staticmethod
    def _between(bounds: tuple[float, float]) -> float:
        lo, hi = bounds
        return random.uniform(lo, hi) if hi > lo else lo

    def rest(self, seconds: float) -> None:
        if seconds <= 0:
            return
        # Interactive file management gets the browser immediately: skip human pacing.
        if self.engine._fm_waiting.is_set() and not self.engine.paused and not self.engine._stop.is_set():
            return
        deadline = time.monotonic() + seconds
        while True:
            if self.engine._stop.is_set() or self.engine.paused:
                raise _PassInterrupted()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(0.12, remaining))

    def op(self) -> None:
        """Short pause before a single metadata action."""
        self.rest(self._between(self.op_delay))

    def before_upload(self, index: int, total: int) -> None:
        """Rest before upload ``index`` (0-based) of ``total`` in this pass."""
        if self.batch_size > 0 and index > 0 and index % self.batch_size == 0:
            brk = self._between(self.batch_break)
            if brk > 0:
                noun = "file" if index == 1 else "files"
                self.engine.log("info", f"Short break after {index} {noun} (about {int(round(brk))}s) — keeping a human pace.")
                self.engine._set_progress(phase="resting", current="")
                self.rest(brk)
                self.engine._set_progress(phase="uploading")
        self.rest(self._between(self.upload_gap))


# --------------------------------------------------------------------------- engine
class SyncEngine:
    def __init__(
        self,
        config: Config,
        state: SyncState,
        backend,
        emit: Callable[[str, dict], None],
    ):
        self.config = config
        self.state = state
        self.backend = backend
        self._emit_raw = emit
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._cmd_q: "queue.Queue[tuple]" = _CommandQueue(self._wake)
        self._fm_q: "queue.Queue[tuple]" = _CommandQueue(self._wake)
        self._fm_waiting = threading.Event()
        self._fm_resume = False
        self._thread: Optional[threading.Thread] = None

        # status (guarded by _lock)
        self.connected = False
        self.paused = False
        self.login_active = False
        self.login_method = ""  # "browser" while the Chrome window is open, "key" while checking a pasted cookie
        self.login_cancel = threading.Event()
        self.busy = False
        self.phase = "idle"
        self.current = ""
        self.progress: dict[str, Any] = self._empty_progress("")
        self.logs: deque[dict[str, Any]] = deque(maxlen=160)
        self._log_seq = 0
        self.last_result = "idle"
        self.last_error = ""
        self._last_emit = 0.0
        self._emit_pending = False
        self._revision = 0

        # watcher / scheduling (worker thread only, except notify_fs_change)
        self._observer = None
        self._watched_root: Optional[str] = None
        self._dirty = False
        self._dirty_since = 0.0
        self._last_event = 0.0
        self._retry_at = 0.0
        self._retry_delay = RETRY_BASE_SECONDS
        self._startup_at = 0.0
        self._force_full = False
        self._root = ""
        self._remote_root = ""
        self._created_dirs: set[str] = set()
        self._first_pass_done = False
        self._settle_seconds = 0.9
        self._pass_seq = 0
        self._pacer = _Pacer(self, {})

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="terabox-sync-engine", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 8.0) -> None:
        self._stop.set()
        try:
            self.backend.abort()
        except Exception:
            pass
        self.cmd_q.put(("quit",))
        # Release any in-flight file-manager calls so the UI is never left waiting.
        while True:
            try:
                _, done, box, _ = self._fm_q.get_nowait()
            except queue.Empty:
                break
            box["result"] = {"ok": False, "error": "Terabox Sync is closing."}
            done.set()
        self._fm_waiting.clear()
        th = self._thread
        if th and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=timeout)

    @property
    def cmd_q(self) -> "queue.Queue[tuple]":
        return self._cmd_q

    def _run(self) -> None:
        logger.info("Engine started (v%s)", __version__)
        self._restart_watcher()
        cfg = self.config.snapshot()
        self._retry_delay = self._retry_base()
        if cfg.get("local_root") and not cfg.get("auto_sync", True):
            self.paused = True
        self.log("info", "Terabox Sync is ready.")
        self._queue(("autoconnect",))
        while not self._stop.is_set():
            # Interactive file-manager requests run ahead of sync work.
            while True:
                try:
                    cmd = self._fm_q.get_nowait()
                except queue.Empty:
                    break
                if not self._fm_q.pending():
                    self._fm_waiting.clear()
                try:
                    self._handle_fm_command(cmd)
                except Exception as exc:  # never let the worker die
                    logger.exception("File manager command failed: %r", cmd)
                    _, done, box, _ = cmd
                    box["result"] = {"ok": False, "error": f"Unexpected error: {exc}"}
                    done.set()
                if self._stop.is_set():
                    break
            while True:
                try:
                    cmd = self._cmd_q.get_nowait()
                except queue.Empty:
                    break
                try:
                    self._handle_command(cmd)
                except Exception as exc:  # never let the worker die
                    logger.exception("Command failed: %r", cmd)
                    self.log("error", f"Unexpected error: {exc}")
                if self._stop.is_set():
                    break
            if self._stop.is_set():
                break
            if self._fm_resume and not self.paused and not self.login_active and self.connected and self._has_root():
                self._fm_resume = False
                self._queue(("run_pass", False, "resume"))
            try:
                next_at = self._tick()
            except Exception:
                logger.exception("Tick failed")
                next_at = None
            self._flush_emit()
            # Sleep until a command, a filesystem event, or the next scheduled tick.
            self._wake.wait(timeout=None if next_at is None else max(0.0, next_at - time.monotonic()))
            self._wake.clear()
        self._teardown()

    def _teardown(self) -> None:
        try:
            self._stop_watcher()
        except Exception:
            pass
        try:
            self.backend.shutdown()
        except Exception:
            pass
        logger.info("Engine stopped")

    def _queue(self, cmd: tuple) -> None:
        self._cmd_q.put(cmd)

    def _handle_command(self, cmd: tuple) -> None:
        name = cmd[0]
        if name == "quit":
            return
        if name == "autoconnect":
            self._auto_connect(initial=True)
        elif name == "connect":
            self._do_login()
        elif name == "import_session":
            self._do_import_session(cmd[1] if len(cmd) > 1 else "")
        elif name == "cancel_login":
            self.login_cancel.set()
        elif name == "sign_out":
            if self.login_active:
                self.login_cancel.set()
                return
            self.connected = False
            try:
                self.backend.sign_out()
            except Exception as exc:
                logger.warning("sign_out failed: %s", exc)
            self.log("info", "Signed out of Terabox.")
            self._throttled_emit()
        elif name == "pause":
            self.log("info", "Auto-sync paused. New changes will sync when you resume.")
            self._emit_state(force=True)
        elif name == "resume":
            self.log("info", "Auto-sync resumed.")
            self._startup_at = 0.0
            self._emit_state(force=True)
            if self.connected and self._has_root():
                # Verify on resume: a pause may have interrupted a replace between
                # removing the old copy and uploading the new one.
                self._queue(("run_pass", True, "resume"))
            elif self._has_root() and self.backend.has_saved_session():
                self._auto_connect(initial=False)
        elif name == "sync_now":
            self._handle_sync_now()
        elif name == "run_pass":
            verify, trigger = cmd[1], cmd[2]
            if trigger != "manual" and self.paused:
                return
            self._run_pass(verify, trigger)
        elif name == "reload":
            self._handle_reload(previous=cmd[1] if len(cmd) > 1 else None)
        elif name == "fs_changed":
            self._mark_dirty()
        elif name == "initial_wait":
            pass

    # ------------------------------------------------------------------ watcher
    def _has_root(self) -> bool:
        root = self.config.get("local_root") or ""
        return bool(root) and os.path.isdir(root)

    def _restart_watcher(self) -> None:
        self._stop_watcher()
        root = self.config.get("local_root") or ""
        if not root or not os.path.isdir(root):
            self._watched_root = None
            return
        try:
            from watchdog.events import FileSystemEventHandler
            from watchdog.observers import Observer

            engine = self

            class _Handler(FileSystemEventHandler):
                def on_any_event(self, event):
                    try:
                        if getattr(event, "event_type", "") in ("opened", "closed_no_write"):
                            return
                    except Exception:
                        pass
                    engine.notify_fs_change()

            observer = Observer()
            observer.daemon = True
            observer.schedule(_Handler(), root, recursive=True)
            observer.start()
            self._observer = observer
            self._watched_root = root
        except Exception as exc:
            logger.warning("Could not start folder watcher: %s", exc)
            self.log("warn", "Live folder watching is unavailable. Use Sync Now after making changes.")

    def _stop_watcher(self) -> None:
        obs = self._observer
        self._observer = None
        if obs is not None:
            try:
                obs.stop()
                obs.join(timeout=2.0)
            except Exception:
                pass

    def notify_fs_change(self) -> None:
        """Called from watchdog's thread."""
        with self._lock:
            self._dirty = True
            now = time.monotonic()
            if self._dirty_since == 0.0:
                self._dirty_since = now
            self._last_event = now
        self._wake.set()

    def _mark_dirty(self) -> None:
        self.notify_fs_change()

    def _retry_base(self) -> float:
        try:
            return max(1.0, float(self.config.get("retry_base_seconds", RETRY_BASE_SECONDS) or RETRY_BASE_SECONDS))
        except (TypeError, ValueError):
            return RETRY_BASE_SECONDS

    def _retry_cap(self) -> float:
        try:
            cap = float(self.config.get("retry_max_seconds", RETRY_MAX_SECONDS) or RETRY_MAX_SECONDS)
        except (TypeError, ValueError):
            cap = RETRY_MAX_SECONDS
        return max(self._retry_base(), cap)

    def _tick(self) -> Optional[float]:
        """Process due work and return the next deadline (or None when idle)."""
        now = time.monotonic()
        with self._lock:
            dirty = self._dirty
            dirty_since = self._dirty_since
            last_event = self._last_event
        next_at: Optional[float] = None
        # First sync after launch waits for the configured startup delay so the app
        # does not start hammering Terabox the instant Windows signs in.
        if self._startup_at:
            if now >= self._startup_at:
                if self._has_root() and self.connected and not self.paused and not self.login_active and not self._stop.is_set():
                    self._startup_at = 0.0
                    self._queue(("run_pass", True, "startup"))
            else:
                next_at = self._startup_at
        if (
            dirty
            and self._has_root()
            and self.connected
            and not self.paused
            and not self.login_active
            and not self._stop.is_set()
        ):
            try:
                debounce = max(0.2, float(self.config.get("watch_debounce_seconds", DEBOUNCE_SECONDS)))
            except (TypeError, ValueError):
                debounce = DEBOUNCE_SECONDS
            quiet = now - last_event
            cap = max(MAX_DEBOUNCE_SECONDS, debounce * 3.0)
            if quiet >= debounce or (now - dirty_since) >= cap:
                with self._lock:
                    self._dirty = False
                    self._dirty_since = 0.0
                self._queue(("run_pass", False, "watch"))
            else:
                for at in (last_event + debounce, dirty_since + cap):
                    if next_at is None or at < next_at:
                        next_at = at
        if self._retry_at:
            if now >= self._retry_at:
                if self._has_root() and self.connected and not self.paused and not self.login_active:
                    self._retry_at = 0.0
                    self._queue(("run_pass", False, "retry"))
            elif next_at is None or self._retry_at < next_at:
                next_at = self._retry_at
        return next_at

    # ------------------------------------------------------------------ connection
    def _auto_connect(self, initial: bool = False) -> bool:
        if self.connected:
            return True
        if self.login_active:
            return False
        if not self.backend.has_saved_session():
            self.connected = False
            self._throttled_emit()
            return False
        try:
            result = self.backend.ensure_connected()
        except TeraboxNetworkError as exc:
            self._handle_network_error(exc.message, initial=initial)
            return False
        except Exception as exc:
            logger.warning("Auto-connect failed: %s", exc)
            result = False
            if initial:
                self.log("warn", f"Could not reach Terabox automatically: {redact_sensitive(exc)}")
        if result is None:
            self._handle_network_error("Terabox could not be reached.", initial=initial)
            return False
        ok = result is True
        self.connected = ok
        if ok:
            self.last_error = ""
            self.log("success", "Connected to Terabox.")
            if self._has_root() and not self.paused:
                try:
                    startup_delay = max(0.0, float(self.config.get("startup_delay", 0.0) or 0.0))
                except (TypeError, ValueError):
                    startup_delay = 0.0
                if initial and startup_delay > 0:
                    self._startup_at = time.monotonic() + startup_delay
                    if startup_delay >= 3:
                        self.log("info", f"First sync starts in {int(round(startup_delay))}s. Press Sync Now to start right away.")
                else:
                    self._queue(("run_pass", True, "connect"))
        elif not initial:
            self.log("warn", "Your Terabox session has expired. Click 'Connect Terabox' to sign in again.")
        self._emit_state(force=True)
        return ok

    def _handle_network_error(self, message: str, initial: bool = False) -> None:
        """Terabox is unreachable: keep the saved session and retry automatically."""
        clean = redact_sensitive(message or "Terabox could not be reached.")
        was_offline = self.last_result == "offline"
        with self._lock:
            self.connected = bool(self.connected or self.backend.has_saved_session())
            self.last_result = "offline"
            self.last_error = clean
            self.phase = "idle"
            self.current = ""
        self._retry_at = time.monotonic() + max(15.0, self._retry_base())
        if not was_offline:
            self.log("warn", f"Terabox is unreachable — {clean} Your sign-in is still saved; retrying automatically.")
        elif initial:
            logger.debug("Offline on startup: %s", clean)
        self._emit_state(force=True)

    def _do_login(self) -> None:
        if self.login_active:
            return
        with self._lock:
            self.login_active = True
            self.login_method = "browser"
            self.login_cancel.clear()
            self.phase = "connecting"
            self.current = ""
        try:
            wait_minutes = int(float(self.config.get("login_wait_minutes", 30) or 30))
        except (TypeError, ValueError):
            wait_minutes = 30
        wait_minutes = max(3, min(240, wait_minutes))
        self.log("info", "Opening Chrome — sign in to Terabox in the window that appears. Take your time; the window waits for you.")
        self._emit_state(force=True)
        ok = False
        error: Optional[str] = None
        try:
            ok = bool(self.backend.login(self.login_cancel, timeout_s=wait_minutes * 60))
        except Exception as exc:
            error = str(exc)
            logger.exception("Login failed")
        finally:
            with self._lock:
                self.login_active = False
                self.login_method = ""
        offline = False
        if ok and not self.login_cancel.is_set():
            try:
                check = self.backend.ensure_connected()
                offline = check is None
                ok = check is True or offline
            except TeraboxNetworkError as exc:
                offline = True
                ok = bool(self.backend.has_saved_session())
                error = redact_sensitive(exc.message)
            except Exception as exc:
                ok = False
                error = redact_sensitive(str(exc))
        else:
            ok = False
        with self._lock:
            self.connected = ok
            self.phase = "idle"
        if ok:
            self.last_error = ""
            if offline:
                self.log("info", "Sign-in complete, but Terabox is temporarily unreachable. Your session is saved; sync will resume automatically.")
            else:
                self.log("success", "Terabox account connected.")
                self._emit_raw("toast", {"kind": "success", "message": "Connected to Terabox"})
            if self._has_root() and not self.paused:
                self._retry_at = 0.0
                self._queue(("run_pass", True, "connect"))
        elif self.login_cancel.is_set():
            self.log("info", "Sign-in cancelled.")
        elif error:
            self.log("error", f"Could not connect: {error}")
            self._emit_raw("toast", {"kind": "error", "message": error})
        else:
            self.log("warn", "Sign-in was not completed. Click Connect Terabox to try again.")
        self._emit_state(force=True)

    def _do_import_session(self, text: str) -> None:
        """Adopt a session cookie pasted by the user (last-resort sign-in)."""
        if self.login_active:
            return
        with self._lock:
            self.login_active = True
            self.login_method = "key"
            self.login_cancel.clear()
            self.phase = "connecting"
            self.current = ""
        self.log("info", "Checking your session key with Terabox…")
        self._emit_state(force=True)
        ok = False
        offline = False
        error: Optional[str] = None
        try:
            ok = bool(self.backend.import_session(text))
            if ok:
                check = self.backend.ensure_connected()
                offline = check is None
                ok = check is True or offline
                if not ok:
                    error = "Terabox did not keep that session. Try copying a fresh `ndus` cookie."
        except TeraboxNetworkError as exc:
            offline = True
            ok = bool(self.backend.has_saved_session())
            error = redact_sensitive(exc.message)
            logger.warning("Session key check offline (saved session preserved): %s", error)
        except Exception as exc:
            error = redact_sensitive(str(exc)) or "That session key was not accepted by Terabox."
            logger.warning("Session key sign-in failed: %s", error)
        finally:
            with self._lock:
                self.login_active = False
                self.login_method = ""
                self.phase = "idle"
                self.connected = bool(ok)
        if ok:
            if offline:
                self.last_result = "offline"
                self.last_error = error or "Terabox is temporarily unreachable."
                self._retry_at = time.monotonic() + max(15.0, self._retry_base())
                self.log("warn", "Terabox is temporarily unreachable. Your sign-in is saved; retrying automatically.")
            else:
                self.last_error = ""
                self.log("success", "Terabox account connected with your session key.")
                self._emit_raw("toast", {"kind": "success", "message": "Connected to Terabox"})
            if self._has_root() and not self.paused:
                self._retry_at = 0.0
                self._queue(("run_pass", True, "connect"))
        else:
            msg = error or "That session key was not accepted by Terabox."
            self.log("error", f"Session key sign-in failed: {msg}")
            self._emit_raw("toast", {"kind": "error", "message": msg})
        self._emit_state(force=True)

    def _handle_auth_expired(self, message: str) -> None:
        clean = redact_sensitive(message or "Your Terabox session has expired.")
        # A one-off -6 / login redirect does not necessarily mean the cookies are gone:
        # re-check (including the local cookie backup) before asking the user to reconnect.
        try:
            recheck = self.backend.ensure_connected()
        except TeraboxNetworkError as exc:
            self._handle_network_error(exc.message)
            return
        except Exception:
            recheck = False
        if recheck is None:
            self._handle_network_error("Terabox could not be reached while checking your session.")
            return
        if recheck is True:
            self.connected = True
            self._retry_at = time.monotonic() + max(8.0, self._retry_base())
            self.log("info", "Terabox asked to sign in again, but your saved session is still valid. Retrying shortly.")
            self._emit_state(force=True)
            return
        with self._lock:
            self.connected = False
            self.last_result = "auth"
            self.last_error = clean
            self.phase = "idle"
            self.current = ""
            self._retry_at = 0.0
        self.log("warn", "Terabox session expired. Click 'Connect Terabox' to sign in again.")
        self._emit_raw("toast", {"kind": "warn", "message": "Terabox session expired — please reconnect."})
        self._emit_state(force=True)

    # ------------------------------------------------------------------ user actions
    def request_connect(self) -> None:
        self._queue(("connect",))

    def request_import_session(self, text: str) -> None:
        # If the sign-in window is open, close it first; the queued import runs right after.
        if self.login_active:
            self.login_cancel.set()
        self._queue(("import_session", str(text or "")))

    def request_cancel_login(self) -> None:
        self.login_cancel.set()

    def request_sign_out(self) -> None:
        self._queue(("sign_out",))

    def request_pause(self) -> None:
        # Set the flag right away so a pass that is already uploading stops
        # after the current file; the queued command updates the UI/log.
        with self._lock:
            if self.paused:
                return
            self.paused = True
        self._queue(("pause",))

    def request_resume(self) -> None:
        with self._lock:
            if not self.paused:
                return
            self.paused = False
        self._queue(("resume",))

    def request_sync_now(self) -> None:
        self._queue(("sync_now",))

    def request_reload(self, previous: Optional[dict] = None) -> None:
        self._queue(("reload", previous or {}))

    # ------------------------------------------------------------------ file manager
    def _fm_call(self, op: str, **kwargs) -> dict:
        """Run an interactive Terabox file-manager operation on the engine thread."""
        done = threading.Event()
        box: dict[str, Any] = {}
        self._fm_q.put((op, done, box, kwargs))
        self._fm_waiting.set()
        if not done.wait(timeout=120.0):
            return {"ok": False, "error": "Terabox is taking too long to respond. Please try again."}
        return box.get("result") or {"ok": False, "error": "Terabox did not respond."}

    def fm_list(self, path: str) -> dict:
        return self._fm_call("list", path=path)

    def fm_mkdir(self, parent: str, name: str) -> dict:
        return self._fm_call("mkdir", parent=parent, name=name)

    def fm_copy(self, paths: list[str], dest: str) -> dict:
        return self._fm_call("copy", paths=paths, dest=dest)

    def fm_move(self, paths: list[str], dest: str) -> dict:
        return self._fm_call("move", paths=paths, dest=dest)

    def fm_delete(self, paths: list[str]) -> dict:
        return self._fm_call("delete", paths=paths)

    def fm_rename(self, path: str, new_name: str) -> dict:
        return self._fm_call("rename", path=path, new_name=new_name)

    def fm_download(self, path: str) -> dict:
        return self._fm_call("download", path=path)

    def _handle_fm_command(self, cmd: tuple) -> None:
        op, done, box, kwargs = cmd
        if self._stop.is_set():
            box["result"] = {"ok": False, "error": "Terabox Sync is closing."}
            done.set()
            return
        try:
            result = self._do_fm(op, **kwargs)
        except AuthExpired as exc:
            self._handle_auth_expired(exc.message)
            result = {"ok": False, "error": exc.message, "auth": True}
        except TeraboxNetworkError as exc:
            self._handle_network_error(exc.message)
            result = {"ok": False, "error": exc.message, "offline": True}
        except ValueError as exc:
            result = {"ok": False, "error": redact_sensitive(str(exc))}
        except Exception as exc:
            clean = redact_sensitive(str(exc))
            logger.warning("File manager %s failed: %s", op, clean)
            result = {"ok": False, "error": clean or "Terabox could not complete that action."}
        box["result"] = result
        done.set()

    def _fm_ensure_connected(self) -> bool:
        if self.connected and not self.login_active:
            return True
        if self.login_active:
            return False
        return bool(self._auto_connect(initial=False))

    def _do_fm(self, op: str, **kwargs) -> dict:
        if not self._fm_ensure_connected():
            return {"ok": False, "error": "Connect your Terabox account first.", "auth": True}
        if op == "list":
            path = normalize_remote_path(kwargs.get("path") or "/")
            entries = self.backend.list_dir(path)
            return {
                "ok": True,
                "path": path,
                "entries": [
                    {
                        "name": e.name,
                        "path": e.path or ("" if path == "/" else path) + "/" + e.name,
                        "is_dir": bool(e.is_dir),
                        "size": int(e.size or 0),
                        "mtime": int(e.mtime or 0),
                    }
                    for e in entries
                ],
            }
        if op == "mkdir":
            parent = normalize_remote_path(kwargs.get("parent") or "/")
            name = str(kwargs.get("name") or "").strip()
            if not name or "/" in name or "\\" in name or name in (".", ".."):
                raise ValueError("Enter a folder name without slashes.")
            path = ("" if parent == "/" else parent) + "/" + name
            self.backend.mkdir(path)
            self.log("folder", f"Created folder on Terabox: {path}")
            return {"ok": True, "path": path}
        if op in ("copy", "move"):
            raw_paths = kwargs.get("paths") or []
            if not isinstance(raw_paths, (list, tuple)) or not raw_paths or len(raw_paths) > 50:
                raise ValueError("Select between 1 and 50 items.")
            paths = [normalize_remote_path(p) for p in raw_paths]
            dest = normalize_remote_path(kwargs.get("dest") or "/")
            if op == "copy":
                self.backend.copy_paths(paths, dest)
                verb = "Copied"
            else:
                self.backend.move_paths(paths, dest)
                verb = "Moved"
            noun = "item" if len(paths) == 1 else f"{len(paths)} items"
            self.log("info", f"{verb} {noun} on Terabox to {dest}.")
            return {"ok": True, "path": dest}
        if op == "delete":
            raw_paths = kwargs.get("paths") or []
            if not isinstance(raw_paths, (list, tuple)) or not raw_paths or len(raw_paths) > 50:
                raise ValueError("Select between 1 and 50 items.")
            paths = [normalize_remote_path(p) for p in raw_paths]
            if "/" in paths:
                raise ValueError("You cannot delete the Terabox root folder.")
            self.backend.delete_paths(paths)
            noun = "item" if len(paths) == 1 else f"{len(paths)} items"
            self.log("delete", f"Deleted {noun} on Terabox.")
            return {"ok": True}
        if op == "rename":
            path = normalize_remote_path(kwargs.get("path") or "")
            new_name = str(kwargs.get("new_name") or "").strip()
            if path == "/":
                raise ValueError("You cannot rename the Terabox root folder.")
            if not new_name or "/" in new_name or "\\" in new_name or new_name in (".", ".."):
                raise ValueError("Enter a valid name without slashes.")
            self.backend.rename_path(path, new_name)
            self.log("info", f"Renamed on Terabox: {path} → {new_name}")
            return {"ok": True, "name": new_name}
        if op == "download":
            path = normalize_remote_path(kwargs.get("path") or "")
            if path == "/":
                raise ValueError("Choose a file to download.")
            from .paths import downloads_dir  # noqa: PLC0415

            result = self.backend.download_file(path, downloads_dir())
            self.log("info", f"Downloaded from Terabox: {path}")
            return {"ok": True, **result}
        return {"ok": False, "error": "Unknown file-manager action."}

    def _handle_sync_now(self) -> None:
        if self.login_active:
            return
        if not self._has_root():
            self._emit_raw("toast", {"kind": "warn", "message": "Choose a folder to sync first."})
            return
        if self.paused:
            self.paused = False
        if not self.connected:
            if not self._auto_connect(initial=False):
                self._emit_raw("toast", {"kind": "warn", "message": "Connect your Terabox account first."})
                self._emit_state(force=True)
                return
        self._retry_at = 0.0
        self._retry_delay = self._retry_base()
        self._startup_at = 0.0
        self._queue(("run_pass", True, "manual"))

    def _handle_reload(self, previous: dict) -> None:
        cfg = self.config.snapshot()
        old = previous or {}
        root_changed = "local_root" in old and old.get("local_root") != cfg["local_root"]
        base_changed = "remote_base" in old and old.get("remote_base") != cfg["remote_base"]
        visible_changed = "visible_browser" in old and old.get("visible_browser") != cfg["visible_browser"]
        deletes_changed = "mirror_deletes" in old and old.get("mirror_deletes") != cfg["mirror_deletes"]
        ignore_changed = "ignore_patterns" in old and old.get("ignore_patterns") != cfg.get("ignore_patterns", "")
        if root_changed:
            self._restart_watcher()
            self._retry_at = 0.0
            self._retry_delay = self._retry_base()
            self._startup_at = 0.0
            with self._lock:
                self._dirty = False
                self._dirty_since = 0.0
            self._queue(("run_pass", True, "reconfigure"))
        elif base_changed and self._has_root() and self.connected and not self.paused:
            self._startup_at = 0.0
            self._queue(("run_pass", True, "reconfigure"))
        elif (deletes_changed or ignore_changed) and self._has_root() and self.connected and not self.paused:
            self._queue(("run_pass", True, "reconfigure"))
        if visible_changed:
            self.backend.set_visible_browser(bool(cfg["visible_browser"]))
            was_connected = self.connected
            self.connected = False
            if was_connected and self.backend.has_saved_session():
                self._auto_connect(initial=False)
        self._emit_state(force=True)

    # ------------------------------------------------------------------ progress / events
    @staticmethod
    def _empty_progress(trigger: str) -> dict[str, Any]:
        return {
            "phase": "idle",
            "current": "",
            "file_index": 0,
            "file_total": 0,
            "file_progress": 0.0,
            "done": 0,
            "total": 0,
            "uploaded": 0,
            "deleted": 0,
            "skipped": 0,
            "failed": 0,
            "created_dirs": 0,
            "bytes_uploaded": 0,
            "bytes_total": 0,
            "trigger": trigger,
        }

    def _set_progress(self, **updates) -> None:
        with self._lock:
            self.progress.update(updates)
            self.phase = str(self.progress.get("phase", self.phase))
            self.current = str(self.progress.get("current", ""))
        self._throttled_emit()

    def _throttled_emit(self) -> None:
        self._emit_state(force=False)

    def _emit_state(self, force: bool = False) -> None:
        now = time.time()
        with self._lock:
            if not force and now - self._last_emit < 0.2:
                self._emit_pending = True
                return
            self._last_emit = now
            self._emit_pending = False
            self._revision += 1
            payload = self._snapshot_locked()
        try:
            self._emit_raw("state", payload)
        except Exception:
            logger.debug("State emit failed", exc_info=True)

    def _flush_emit(self) -> None:
        with self._lock:
            pending = self._emit_pending
        if pending:
            self._emit_state(force=False)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._snapshot_locked()

    def _snapshot_locked(self) -> dict[str, Any]:
        cfg = self.config.snapshot()
        root = cfg.get("local_root") or ""
        has_root = bool(root) and os.path.isdir(root)
        remote_root = remote_root_for(cfg) if root else ""
        counts = self.state.counts()
        return {
            "revision": self._revision,
            "version": __version__,
            "config": cfg,
            "setup": {
                "has_folder": has_root,
                "folder_missing": bool(root) and not has_root,
                "local_root": root,
                "local_name": local_folder_name(root) if root else "",
                "remote_root": remote_root,
                "remote_base": cfg.get("remote_base", "/TeraboxSync"),
            },
            "connection": {
                "connected": self.connected,
                "login_active": self.login_active,
                "login_method": self.login_method,
                "has_saved_session": self.backend.has_saved_session(),
                "visible_browser": bool(cfg.get("visible_browser")),
            },
            "sync": {
                "paused": self.paused,
                "busy": self.busy,
                "phase": self.phase,
                "current": self.current,
            },
            "progress": dict(self.progress),
            "stats": {
                "files": counts["files"],
                "bytes": counts["bytes"],
                "dirs": counts["dirs"],
                "last_sync_at": float(self.state.get_meta("last_sync_at", "0") or 0) or None,
                "last_result": self.last_result,
                "last_error": self.last_error,
            },
            "logs": list(self.logs),
        }

    def log(self, level: str, message: str) -> None:
        with self._lock:
            self._log_seq += 1
            entry = {"id": self._log_seq, "ts": time.time(), "level": level, "message": message}
            self.logs.append(entry)
        level_map = {"success": logging.INFO, "warn": logging.WARNING, "error": logging.ERROR}
        logger.log(level_map.get(level, logging.INFO), "%s", message)
        self._throttled_emit()

    # ------------------------------------------------------------------ sync pass
    def _run_pass(self, verify_remote: bool, trigger: str) -> None:
        if self.busy:
            return
        with self._lock:
            self.busy = True
            self.phase = "scanning"
            self.progress = self._empty_progress(trigger)
            self.progress["phase"] = "scanning"
            self.last_result = "syncing"
        self._emit_state(force=True)
        try:
            self._pass(verify_remote, trigger)
        except AuthExpired as exc:
            self._handle_auth_expired(exc.message)
        except TeraboxNetworkError as exc:
            self._handle_network_error(exc.message)
        except _PassInterrupted as exc:
            # A file-manager request stepped in at a safe boundary; resume right after.
            if exc.reason == "fm":
                self._fm_resume = True
            else:
                self.last_result = "paused"
                self.log("info", "Sync paused. Remaining changes will continue when you resume.")
        except Exception as exc:
            clean = redact_sensitive(str(exc))
            logger.exception("Sync pass failed")
            self.last_error = clean
            self.last_result = "error"
            self._retry_at = time.monotonic() + self._retry_delay
            self._retry_delay = min(self._retry_delay * 2, self._retry_cap())
            self.log("error", f"Sync failed: {clean}")
        finally:
            with self._lock:
                self.busy = False
                self.phase = "idle"
                self.current = ""
                self.progress["phase"] = "idle"
                self.progress["current"] = ""
                self._pass_seq += 1
            self._emit_state(force=True)

    def _check_fm_interrupt(self) -> None:
        """Stop a sync pass at a safe boundary when interactive file management is waiting."""
        if self._fm_waiting.is_set() and not self.paused and not self._stop.is_set():
            raise _PassInterrupted("fm")

    def _pass(self, verify_remote: bool, trigger: str) -> None:
        self._check_fm_interrupt()
        cfg = self.config.snapshot()
        self._pacer.configure(cfg)
        root = cfg.get("local_root") or ""
        if not root or not os.path.isdir(root):
            self.log("warn", "The sync folder is not available. Choose a folder in Settings.")
            self.last_result = "idle"
            return
        canonical = os.path.normcase(os.path.abspath(root))
        self._root = os.path.abspath(root)
        self._remote_root = remote_root_for(cfg)
        self._created_dirs = set()
        hashes: dict[str, str] = {}

        if not self.connected:
            if not self._auto_connect(initial=False):
                self.last_result = "offline"
                return

        reset = self.state.bind_roots(canonical, self._remote_root)
        if reset:
            verify_remote = True

        quiet = trigger in ("watch", "retry")
        if trigger in ("manual", "startup", "connect", "reconfigure", "resume"):
            self.log("info", "Scanning your folder…")

        self._set_progress(phase="scanning", current="", file_progress=0.0, file_index=0, file_total=0)
        ignore_patterns = _load_ignore_patterns(self._root, str(cfg.get("ignore_patterns", "") or ""))
        local_files, local_dirs = scan_local(self._root, settle_seconds=self._settle_seconds, ignore_patterns=ignore_patterns)
        state_files = self.state.get_files()
        state_dirs = self.state.get_dirs()
        mirror_deletes = bool(cfg.get("mirror_deletes", True))

        rc = _RemoteCache(self.backend)
        uploads: list[UploadTask] = []
        file_deletes: list[DeleteTask] = []
        dir_deletes: list[DeleteTask] = []
        state_file_removals: list[str] = []
        state_dir_removals: list[str] = []
        touches: list[tuple[str, int, str]] = []
        skipped = 0
        retry_needed = False
        kept_remote_logs: list[str] = []

        # ---- classify local files ------------------------------------------------
        for rel in sorted(local_files):
            lf = local_files[rel]
            rec = state_files.get(rel)
            rpath = join_remote(self._remote_root, rel)
            reason = ""
            if rec is None:
                reason = "new"
            elif rec.local_size != lf.size or rec.local_mtime_ns != lf.mtime_ns:
                if rec.local_size == lf.size and rec.content_hash:
                    try:
                        cur_hash = hashes.get(rel) or content_hash(lf.path)
                    except OSError:
                        self.log("warn", f"Skipping '{rel}' for now — the file is in use.")
                        retry_needed = True
                        skipped += 1
                        continue
                    hashes[rel] = cur_hash
                    if cur_hash == rec.content_hash:
                        touches.append((rel, lf.mtime_ns, cur_hash))
                        skipped += 1
                        continue
                    reason = "changed"
                else:
                    reason = "changed"
            else:
                if verify_remote:
                    parent = dirname_remote(rpath)
                    entries = rc.get(parent)
                    ent = entries.get(lf.name) if entries is not None else None
                    if ent is None or ent.is_dir or ent.size != lf.size:
                        reason = "restore"
                if not reason:
                    skipped += 1
                    continue
            uploads.append(
                UploadTask(
                    rel=rel,
                    path=lf.path,
                    remote_dir=dirname_remote(rpath),
                    remote_path=rpath,
                    name=lf.name,
                    size=lf.size,
                    mtime_ns=lf.mtime_ns,
                    reason=reason,
                    content_hash=hashes.get(rel) or (rec.content_hash if rec and reason == "restore" else None),
                )
            )

        # ---- local files that were deleted / moved --------------------------------
        moved_new: set[str] = set()
        # Detect local moves/renames: same size + same content hash => remote move (no re-upload).
        new_by_sig: dict[tuple[int, str], list[UploadTask]] = {}
        for t in uploads:
            if t.reason != "new":
                continue
            try:
                if not t.content_hash:
                    t.content_hash = hashes.get(t.rel) or content_hash(t.path)
                    hashes[t.rel] = t.content_hash
            except OSError:
                continue
            new_by_sig.setdefault((t.size, t.content_hash), []).append(t)

        for rel in sorted(state_files):
            if rel in local_files:
                continue
            rec = state_files[rel]
            # Move/rename detection (works even when mirror_deletes is off).
            moved = False
            if rec.content_hash:
                candidates = [c for c in new_by_sig.get((rec.local_size, rec.content_hash), []) if c.rel not in moved_new]
                if len(candidates) == 1:
                    cand = candidates[0]
                    try:
                        self._ensure_dir_chain(cand.remote_dir, rc)
                        parent = dirname_remote(rec.remote_path)
                        src_entries = rc.get(parent, fresh=True)
                        src_ent = src_entries.get(basename_remote(rec.remote_path)) if src_entries is not None else None
                        if src_ent is not None and not src_ent.is_dir:
                            dest_entries = rc.get(cand.remote_dir)
                            dest_ent = dest_entries.get(cand.name) if dest_entries is not None else None
                            if dest_ent is None:
                                self._pacer.op()
                                self.backend.move_paths([src_ent.path or rec.remote_path], cand.remote_dir)
                                # Confirm move before updating local state.
                                src_after = rc.get(parent, fresh=True)
                                dst_after = rc.get(cand.remote_dir, fresh=True)
                                dst_name_hit = dst_after.get(cand.name) if dst_after is not None else None
                                src_gone = src_after is None or basename_remote(rec.remote_path) not in src_after
                                if src_gone and dst_name_hit is not None and not dst_name_hit.is_dir:
                                    self.state.remove_file(rel)
                                    self.state.upsert_file(cand.rel, dst_name_hit.path or cand.remote_path, cand.size, cand.mtime_ns, cand.content_hash, dst_name_hit.size)
                                    moved_new.add(cand.rel)
                                    moved = True
                                    self.log("info", f"Moved on Terabox: {rel} -> {cand.rel}")
                                else:
                                    rc.get(parent, fresh=True)
                                    rc.get(cand.remote_dir, fresh=True)
                    except (AuthExpired, TeraboxNetworkError, _PassInterrupted):
                        raise
                    except Exception as exc:
                        logger.warning("Move detection fallback for %s: %s", rel, redact_sensitive(exc))
            if moved:
                continue

            if not mirror_deletes:
                state_file_removals.append(rel)
                kept_remote_logs.append(rel)
                continue
            parent = dirname_remote(rec.remote_path)
            name = basename_remote(rec.remote_path)
            entries = rc.get(parent)
            if entries is None:
                state_file_removals.append(rel)
                continue
            ent = entries.get(name)
            if ent is None:
                state_file_removals.append(rel)
                continue
            file_deletes.append(DeleteTask(remote_path=ent.path or rec.remote_path, rel_path=rel, is_dir=bool(ent.is_dir)))

        # ---- local folders that were deleted -------------------------------------
        for rel in sorted(state_dirs):
            if rel in local_dirs:
                continue
            drec = state_dirs[rel]
            parent = dirname_remote(drec.remote_path)
            name = basename_remote(drec.remote_path)
            entries = rc.get(parent)
            ent = entries.get(name) if entries is not None else None
            if mirror_deletes and ent is not None:
                dir_deletes.append(DeleteTask(remote_path=ent.path or drec.remote_path, rel_path=rel, is_dir=True))
            else:
                state_dir_removals.append(rel)

        # File deletions covered by a folder deletion are handled by the folder delete.
        dir_delete_paths = [d.remote_path for d in dir_deletes]

        def covered_by_dir(path: str) -> bool:
            for dp in dir_delete_paths:
                if path == dp or path.startswith(dp + "/"):
                    return True
            return False

        covered_files: list[DeleteTask] = [d for d in file_deletes if covered_by_dir(d.remote_path)]
        file_deletes = [d for d in file_deletes if not covered_by_dir(d.remote_path)]

        # Folders to make sure exist remotely (all local folders + remote root).
        required_dirs: set[str] = {self._remote_root}
        for rel in local_dirs:
            required_dirs.add(join_remote(self._remote_root, rel))

        # Drop uploads that were handled as remote moves.
        if moved_new:
            uploads = [u for u in uploads if u.rel not in moved_new]

        file_total = len(uploads)
        delete_total = len(file_deletes) + len(dir_deletes)
        bytes_total = sum(u.size for u in uploads)
        self._set_progress(
            total=file_total + delete_total,
            file_total=file_total,
            bytes_total=bytes_total,
            skipped=skipped,
        )

        # ---- pause/interrupt request during planning: stop before touching anything
        self._check_fm_interrupt()
        if self.paused:
            self.last_result = "paused"
            self.log("info", "Paused before changes were made.")
            return

        summary_actions = 0
        failed = 0

        # ---- 1. deletes -----------------------------------------------------------
        if file_deletes or dir_deletes:
            self._set_progress(phase="deleting", current="")
            try:
                failed_files, failed_dirs = self._execute_deletes(file_deletes, dir_deletes, covered_files, rc)
            except _PassInterrupted as exc:
                if exc.reason == "fm":
                    raise
                self.last_result = "paused"
                self.log("info", "Sync paused. Remaining changes will continue when you resume.")
                self._set_progress(phase="idle", current="", file_progress=0.0)
                return
            failed += failed_files + failed_dirs
            summary_actions += self.progress.get("deleted", 0)
        else:
            failed_dirs = 0

        for rel in state_file_removals:
            self.state.remove_file(rel)
        for rel in state_dir_removals:
            self.state.remove_dir(rel)
        for rel, mtime_ns, h in touches:
            self.state.touch_file(rel, mtime_ns, h)
        if kept_remote_logs:
            names = ", ".join(kept_remote_logs[:3]) + ("…" if len(kept_remote_logs) > 3 else "")
            self.log("info", f"Kept on Terabox (delete mirroring is off): {names}")

        # ---- 2. folders -----------------------------------------------------------
        self._set_progress(phase="creating")
        try:
            for rpath in sorted(required_dirs, key=lambda p: (p.count("/"), p)):
                self._ensure_dir_chain(rpath, rc)
            for rel in sorted(local_dirs):
                self.state.upsert_dir(rel, join_remote(self._remote_root, rel))
        except (AuthExpired, TeraboxNetworkError):
            raise
        except _PassInterrupted as exc:
            if exc.reason == "fm":
                raise
            self.last_result = "paused"
            self.log("info", "Sync paused. Remaining changes will continue when you resume.")
            self._set_progress(phase="idle", current="", file_progress=0.0)
            return
        except Exception as exc:
            failed += 1
            self.log("error", f"Could not create Terabox folders: {redact_sensitive(exc)}")
            self.last_result = "partial"
            self._schedule_retry()
            return

        # ---- 3. uploads -----------------------------------------------------------
        if uploads:
            self._set_progress(phase="uploading", current="")
        uploaded = 0
        paused_mid = False
        for idx, task in enumerate(uploads):
            self._check_fm_interrupt()
            if self._stop.is_set() or self.paused:
                paused_mid = True
                break
            if not os.path.isfile(task.path):
                self.log("info", f"Skipped '{task.rel}' — it was removed before upload.")
                skipped += 1
                continue
            self._set_progress(current=task.rel, file_index=idx + 1, file_progress=0.0)
            try:
                # Human-like pacing: a random rest before every file and a longer
                # break after each batch (Settings → Sync pace).
                self._pacer.before_upload(idx, len(uploads))
                self._upload_one(task, rc, trigger)
                uploaded += 1
                summary_actions += 1
                with self._lock:
                    self.progress["done"] = int(self.progress.get("done", 0)) + 1
                    self.progress["uploaded"] = int(self.progress.get("uploaded", 0)) + 1
                    self.progress["bytes_uploaded"] = int(self.progress.get("bytes_uploaded", 0)) + task.size
                    self.progress["file_progress"] = 1.0
                self._throttled_emit()
            except (AuthExpired, TeraboxNetworkError):
                raise
            except _PassInterrupted as exc:
                if exc.reason == "fm":
                    raise
                paused_mid = True
                break
            except Exception as exc:
                failed += 1
                retry_needed = True
                # Drop the old "synced" bookkeeping so the next pass tries this
                # file again even if the remote copy was already removed.
                try:
                    self.state.remove_file(task.rel)
                except Exception:
                    pass
                with self._lock:
                    self.progress["done"] = int(self.progress.get("done", 0)) + 1
                    self.progress["failed"] = int(self.progress.get("failed", 0)) + 1
                self.log("error", f"Could not upload '{task.rel}': {redact_sensitive(exc)}")
                self._throttled_emit()

        # ---- 4. finish --------------------------------------------------------------
        with self._lock:
            if paused_mid:
                self.last_result = "paused"
            elif failed:
                self.last_result = "partial"
            else:
                self.last_result = "ok"
                self.last_error = ""
        now_wall = time.time()
        if self.last_result == "ok":
            self.state.set_meta("last_sync_at", str(now_wall))
            self._retry_at = 0.0
            self._retry_delay = self._retry_base()
            if summary_actions == 0 and not quiet:
                self.log("success", "Everything is already in sync.")
            elif summary_actions or not quiet:
                parts = []
                if uploaded:
                    parts.append(f"{uploaded} uploaded")
                deleted = int(self.progress.get("deleted", 0))
                if deleted:
                    parts.append(f"{deleted} deleted")
                if skipped:
                    parts.append(f"{skipped} unchanged")
                tail = f" ({', '.join(parts)})" if parts else ""
                self.log("success", f"Sync complete{tail}.")
        elif paused_mid:
            self.log("info", "Sync paused. Remaining changes will continue when you resume.")
        else:
            self.log("warn", f"Sync finished with {failed} issue{'s' if failed != 1 else ''}. It will retry automatically.")
            self._schedule_retry()
        if retry_needed and self.last_result == "ok":
            self._schedule_retry()
        self._first_pass_done = True
        self._set_progress(phase="idle", current="", file_progress=0.0)

    def _schedule_retry(self) -> None:
        self._retry_at = time.monotonic() + self._retry_delay
        self._retry_delay = min(self._retry_delay * 2, self._retry_cap())

    # ------------------------------------------------------------------ delete execution
    def _execute_deletes(
        self,
        file_deletes: list[DeleteTask],
        dir_deletes: list[DeleteTask],
        covered_files: list[DeleteTask],
        rc: _RemoteCache,
    ) -> tuple[int, int]:
        """Delete remote files/folders and verify. Returns (failed_files, failed_dirs)."""
        failed_files = 0
        failed_dirs = 0

        # --- files
        if file_deletes:
            tasks = file_deletes
            try:
                self._pacer.op()
                self.backend.delete_paths([t.remote_path for t in tasks])
            except (AuthExpired, TeraboxNetworkError):
                raise
            except _PassInterrupted:
                raise
            except Exception as exc:
                # Retry one-by-one so a single bad path does not block the rest.
                logger.warning("Batch delete failed (%s); retrying individually", exc)
                for t in tasks:
                    try:
                        self._pacer.op()
                        self.backend.delete_paths([t.remote_path])
                    except (AuthExpired, TeraboxNetworkError):
                        raise
                    except _PassInterrupted:
                        raise
                    except Exception as exc2:
                        logger.warning("Delete failed for %s: %s", t.remote_path, exc2)
            checks = [(dirname_remote(t.remote_path), basename_remote(t.remote_path)) for t in tasks]
            still = self._wait_absent(checks, rc)
            for i, t in enumerate(tasks):
                if i in still:
                    failed_files += 1
                    self.log("error", f"Could not delete '{t.rel_path}' on Terabox.")
                else:
                    self.state.remove_file(t.rel_path)
                    with self._lock:
                        self.progress["done"] = int(self.progress.get("done", 0)) + 1
                        self.progress["deleted"] = int(self.progress.get("deleted", 0)) + 1
                    self.log("delete", f"Deleted from Terabox: {t.rel_path}")
            self._throttled_emit()

        # --- folders (deepest first)
        if dir_deletes:
            tasks = sorted(dir_deletes, key=lambda t: t.remote_path.count("/"), reverse=True)
            try:
                self._pacer.op()
                self.backend.delete_paths([t.remote_path for t in tasks])
            except (AuthExpired, TeraboxNetworkError):
                raise
            except _PassInterrupted:
                raise
            except Exception as exc:
                logger.warning("Folder batch delete failed (%s); retrying individually", exc)
                for t in tasks:
                    try:
                        self._pacer.op()
                        self.backend.delete_paths([t.remote_path])
                    except (AuthExpired, TeraboxNetworkError):
                        raise
                    except _PassInterrupted:
                        raise
                    except Exception as exc2:
                        logger.warning("Folder delete failed for %s: %s", t.remote_path, exc2)
            checks = [(dirname_remote(t.remote_path), basename_remote(t.remote_path)) for t in tasks]
            still = self._wait_absent(checks, rc)
            still_dirs = {tasks[i].remote_path for i in still}
            for i, t in enumerate(tasks):
                if i in still:
                    failed_dirs += 1
                    self.log("error", f"Could not delete folder '{t.rel_path}' on Terabox.")
                else:
                    self.state.remove_dir(t.rel_path)
                    with self._lock:
                        self.progress["done"] = int(self.progress.get("done", 0)) + 1
                        self.progress["deleted"] = int(self.progress.get("deleted", 0)) + 1
                    self.log("delete", f"Deleted folder from Terabox: {t.rel_path}")
            # State rows for files that lived inside deleted folders.
            for t in covered_files:
                if any(t.remote_path == d or t.remote_path.startswith(d + "/") for d in still_dirs):
                    failed_files += 1
                else:
                    self.state.remove_file(t.rel_path)
                    with self._lock:
                        self.progress["done"] = int(self.progress.get("done", 0)) + 1
                        self.progress["deleted"] = int(self.progress.get("deleted", 0)) + 1
                    self.log("delete", f"Deleted from Terabox: {t.rel_path}")
            self._throttled_emit()

        return failed_files, failed_dirs

    def _wait_absent(self, checks: list[tuple[str, str]], rc: _RemoteCache, timeout: float = 20.0) -> set[int]:
        remaining: dict[int, tuple[str, str]] = dict(enumerate(checks))
        deadline = time.time() + timeout
        while True:
            by_parent: dict[str, list[tuple[int, str]]] = {}
            for idx, (parent, name) in remaining.items():
                by_parent.setdefault(parent, []).append((idx, name))
            still: dict[int, tuple[str, str]] = {}
            for parent, items in by_parent.items():
                entries = rc.get(parent, fresh=True)
                for idx, name in items:
                    if entries is not None and name in entries:
                        still[idx] = (parent, name)
            remaining = still
            if not remaining or time.time() >= deadline:
                break
            time.sleep(1.0)
        return set(remaining.keys())

    # ------------------------------------------------------------------ dirs
    def _ensure_dir_chain(self, rpath: str, rc: _RemoteCache) -> None:
        """Create ``rpath`` and any missing parents under the remote root."""
        rpath = "/" + rpath.strip("/")
        parts = [p for p in rpath.split("/") if p]
        cur = ""
        root_prefix = self._remote_root.rstrip("/") + "/"
        for part in parts:
            cur += "/" + part
            if cur in self._created_dirs:
                continue
            inside_root = cur == self._remote_root or cur.startswith(root_prefix)
            parent = dirname_remote(cur)
            parent_entries = rc.get(parent)
            ent = parent_entries.get(part) if parent_entries is not None else None
            if ent is not None and ent.is_dir:
                # Already exists on Terabox.
                self._created_dirs.add(cur)
                continue
            if ent is not None and not ent.is_dir:
                if not inside_root:
                    raise TeraboxError(
                        f"Cannot create the Terabox folder '{cur}' because a file with that name already exists. "
                        "Choose a different Remote base folder in Settings."
                    )
                # A remote file occupies one of our folder names: move it out of the way
                # (Terabox keeps it in the recycle bin) and create the folder instead.
                try:
                    self.backend.delete_paths([ent.path or cur])
                except (AuthExpired, TeraboxNetworkError):
                    raise
                except Exception as exc:
                    logger.warning("Delete before mkdir failed: %s", exc)
                still = self._wait_absent([(parent, part)], rc)
                if still:
                    raise TeraboxError(f"Could not replace the Terabox file '{cur}' with a folder.")
                parent_entries = rc.get(parent)
                if parent_entries is not None:
                    parent_entries.pop(part, None)
            self._pacer.op()  # small human pause before creating each folder
            try:
                self.backend.mkdir(cur)
            except (AuthExpired, TeraboxNetworkError):
                raise
            except _PassInterrupted:
                raise
            except Exception as exc:
                # Maybe it already exists (race or an "already exists" reply); confirm.
                if rc.get(cur, fresh=True) is None:
                    raise TeraboxError(f"Could not create the Terabox folder '{cur}': {exc}") from exc
            rc.put(cur, {})
            if parent_entries is not None:
                parent_entries[part] = RemoteEntry(name=part, path=cur, is_dir=True)
            self._created_dirs.add(cur)
            if inside_root:
                rel = cur[len(self._remote_root.rstrip("/")) :].strip("/")
                with self._lock:
                    self.progress["created_dirs"] = int(self.progress.get("created_dirs", 0)) + 1
                if rel:
                    self.log("folder", f"Created folder on Terabox: {rel}")
                else:
                    self.log("folder", f"Created folder on Terabox: {cur}")

    # ------------------------------------------------------------------ upload
    def _upload_one(self, task: UploadTask, rc: _RemoteCache, trigger: str) -> None:
        parent = task.remote_dir
        # Remember a content fingerprint so a later "touched but unchanged" file
        # (same size, new modification time) can be recognised without uploading.
        if not task.content_hash:
            try:
                task.content_hash = content_hash(task.path)
            except FileNotFoundError:
                raise TeraboxError("The local file disappeared before it could be uploaded.")
            except OSError as exc:
                raise TeraboxError(f"The local file could not be read ({exc}).")

        self._ensure_dir_chain(parent, rc)

        # Replace a conflicting remote file (old version or same-named file).
        entries = rc.get(parent, fresh=True)
        ent = entries.get(task.name) if entries is not None else None
        if ent is not None:
            already_good = (not ent.is_dir) and ent.size == task.size and task.reason == "restore"
            if already_good:
                self.state.upsert_file(task.rel, ent.path or task.remote_path, task.size, task.mtime_ns, task.content_hash, ent.size)
                self.log("upload", f"Already on Terabox: {task.rel}")
                return
            old_path = ent.path or task.remote_path
            self._pacer.op()  # small human pause before removing the old copy
            try:
                self.backend.delete_paths([old_path])
            except (AuthExpired, TeraboxNetworkError):
                raise
            except _PassInterrupted:
                raise
            except Exception as exc:
                logger.warning("Pre-upload delete failed for %s: %s", old_path, exc)
            still = self._wait_absent([(parent, task.name)], rc)
            if still:
                raise TeraboxError("Timed out waiting for Terabox to remove the previous version.")
            if task.reason == "changed":
                self.log("info", f"Replacing previous version of '{task.rel}' on Terabox…")

        def on_progress(frac: float) -> None:
            self._set_progress(file_progress=max(0.0, min(1.0, float(frac))))

        self._pacer.op()  # small human pause before handing the file to Terabox
        try:
            entry = self.backend.upload_file(task.path, parent, progress_cb=on_progress)
        except FileNotFoundError:
            raise TeraboxError("The local file disappeared before it could be uploaded.")
        remote_path = getattr(entry, "path", None) or task.remote_path
        remote_size = int(getattr(entry, "size", task.size) or 0)
        self.state.upsert_file(task.rel, remote_path, task.size, task.mtime_ns, task.content_hash, remote_size)
        entries = rc.get(parent)
        if entries is not None:
            entries[task.name] = entry
        self.log("upload", f"Uploaded: {task.rel}")

    # ------------------------------------------------------------------ misc
    def wait_idle(self, timeout: float = 60.0) -> bool:
        """Testing helper: wait until the engine is not busy and has no queued work."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not self.busy and self._cmd_q.empty() and self._fm_q.empty() and not self._fm_resume and not self.login_active:
                return True
            time.sleep(0.05)
        return False
