"""End-to-end tests for the sync engine against an in-memory fake Terabox.

Run:  python tests/mock_sync_test.py
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from terabox_sync.config import Config  # noqa: E402
from terabox_sync.engine import SyncEngine, scan_local  # noqa: E402
from terabox_sync.state import SyncState  # noqa: E402
from terabox_sync.terabox import (  # noqa: E402
    AuthExpired,
    RemoteEntry,
    RemoteNotFound,
    TeraboxApiError,
    TeraboxError,
    TeraboxNetworkError,
    redact_sensitive,
)


# --------------------------------------------------------------------------- fakes
class FakeRemote:
    def __init__(self):
        self.lock = threading.RLock()
        self.dirs: set[str] = {"/"}
        self.files: dict[str, bytes] = {}
        self.uploads: list[str] = []
        self.delete_calls: list[list[str]] = []
        self.list_calls: list[str] = []
        self.fail_upload_names: set[str] = set()
        self.fail_delete_paths: set[str] = set()
        self.copy_calls: list[list[str]] = []
        self.move_calls: list[list[str]] = []
        self.rename_calls: list[tuple[str, str]] = []
        self.raise_auth = False
        self.raise_network = False
        self.network_error = "Network error: getaddrinfo ENOTFOUND www.terabox.com; cookie: ndus=SECRET_NDUS_VALUE_123; csrftoken=TOPSECRET456"

    def check_failure(self) -> None:
        if self.raise_network:
            raise TeraboxNetworkError(self.network_error)
        if self.raise_auth:
            raise AuthExpired("Your Terabox session has expired.")

    # helpers used by tests
    def add_dir(self, path: str) -> None:
        with self.lock:
            self.dirs.add(path.rstrip("/") or "/")

    def add_file(self, path: str, data: bytes) -> None:
        with self.lock:
            self.files[path] = data

    def content(self, path: str):
        with self.lock:
            return self.files.get(path)

    def paths(self) -> set[str]:
        with self.lock:
            return set(self.files) | set(self.dirs)

    def tree(self, base: str) -> dict[str, object]:
        with self.lock:
            out: dict[str, object] = {}
            for d in self.dirs:
                if d == base or d.startswith(base + "/"):
                    out[d] = "<dir>"
            for f, data in self.files.items():
                if f.startswith(base + "/"):
                    out[f] = data
            return out


class FakeBackend:
    def __init__(self, remote: FakeRemote):
        self.remote = remote
        self.valid_session = True
        self.login_mode = "ok"  # "ok" | "cancel"
        self.login_calls = 0
        self.login_timeouts: list[int | None] = []
        self.import_calls: list[str] = []
        self.import_ok = True
        self.visible_browser = False
        self.aborted = False
        self.shutdown_called = False
        self.browser_releases = 0

    # session
    def has_saved_session(self) -> bool:
        return self.valid_session

    def ensure_connected(self):
        if self.remote.raise_network:
            return None
        if self.remote.raise_auth:
            return False
        return self.valid_session

    def login(self, cancel_event, timeout_s=None) -> bool:
        self.login_calls += 1
        self.login_timeouts.append(timeout_s)
        if self.login_mode == "cancel":
            cancel_event.wait(5)
            return False
        if self.login_mode == "hang":
            cancel_event.wait(5)
            return False
        time.sleep(0.05)
        self.valid_session = True
        return True

    def import_session(self, text: str) -> bool:
        self.import_calls.append(text)
        if not self.import_ok:
            raise TeraboxError("Terabox did not accept that session key.")
        self.valid_session = True
        return True

    def sign_out(self) -> None:
        self.valid_session = False

    def set_visible_browser(self, visible: bool) -> None:
        self.visible_browser = bool(visible)

    def abort(self) -> None:
        self.aborted = True

    def shutdown(self) -> None:
        self.shutdown_called = True

    def release_browser(self) -> None:
        self.browser_releases += 1

    # remote ops
    def list_dir(self, remote_path: str):
        r = self.remote
        with r.lock:
            r.check_failure()
            r.list_calls.append(remote_path)
            if remote_path not in r.dirs:
                raise RemoteNotFound("Folder not found", -9)
            prefix = remote_path.rstrip("/") + "/"
            out = []
            seen = set()
            for d in sorted(r.dirs):
                if d == "/" or not d.startswith(prefix):
                    continue
                rest = d[len(prefix):]
                if "/" in rest or rest in seen:
                    continue
                seen.add(rest)
                out.append(RemoteEntry(rest, d, True, 0, 0, 0))
            for f in sorted(r.files):
                if not f.startswith(prefix):
                    continue
                rest = f[len(prefix):]
                if "/" in rest or rest in seen:
                    continue
                seen.add(rest)
                out.append(RemoteEntry(rest, f, False, len(r.files[f]), 0, 0))
            return out

    def mkdir(self, remote_path: str) -> None:
        r = self.remote
        with r.lock:
            r.check_failure()
            path = "/" + remote_path.strip("/")
            if path in r.dirs:
                raise TeraboxApiError("A file or folder with that name already exists on Terabox.", -8)
            if path in r.files:
                raise TeraboxApiError("A file or folder with that name already exists on Terabox.", -8)
            parent = path.rsplit("/", 1)[0] or "/"
            if parent not in r.dirs:
                raise TeraboxApiError("The parent folder does not exist on Terabox.", -11)
            r.dirs.add(path)

    def delete_paths(self, remote_paths: list[str]) -> None:
        r = self.remote
        with r.lock:
            r.check_failure()
            r.delete_calls.append(list(remote_paths))
            for p in remote_paths:
                p = "/" + p.strip("/")
                if p in r.fail_delete_paths:
                    raise TeraboxApiError("That action is not allowed right now.", -12)
                if p in r.files:
                    del r.files[p]
                    continue
                if p in r.dirs and p != "/":
                    for d in [d for d in r.dirs if d == p or d.startswith(p + "/")]:
                        r.dirs.discard(d)
                    for f in [f for f in r.files if f.startswith(p + "/")]:
                        del r.files[f]

    def copy_paths(self, remote_paths: list[str], dest: str) -> None:
        r = self.remote
        with r.lock:
            r.check_failure()
            r.copy_calls.append(list(remote_paths))
            for src in remote_paths:
                clean = "/" + src.strip("/")
                if dest == clean or dest.startswith(clean + "/"):
                    raise TeraboxError("Cannot copy a folder into itself or one of its subfolders.")
            if dest not in r.dirs:
                raise TeraboxApiError("The destination folder does not exist on Terabox.", -11)
            for src in remote_paths:
                src = "/" + src.strip("/")
                if src not in r.files and src not in r.dirs:
                    continue
                base = src.rsplit("/", 1)[-1]
                target = ("" if dest == "/" else dest) + "/" + base
                if src in r.dirs:
                    for d in [d for d in r.dirs if d == src or d.startswith(src + "/")]:
                        r.dirs.add(target + d[len(src):])
                    for f, data in list(r.files.items()):
                        if f.startswith(src + "/"):
                            r.files[target + f[len(src):]] = data
                else:
                    r.files[target] = r.files[src]

    def move_paths(self, remote_paths: list[str], dest: str) -> None:
        r = self.remote
        with r.lock:
            r.check_failure()
            r.move_calls.append(list(remote_paths))
            for src in remote_paths:
                clean = "/" + src.strip("/")
                if dest == clean or dest.startswith(clean + "/"):
                    raise TeraboxError("Cannot move a folder into itself or one of its subfolders.")
            if dest not in r.dirs:
                raise TeraboxApiError("The destination folder does not exist on Terabox.", -11)
            for src in remote_paths:
                src = "/" + src.strip("/")
                base = src.rsplit("/", 1)[-1]
                target = ("" if dest == "/" else dest) + "/" + base
                if src in r.dirs:
                    for d in [d for d in r.dirs if d == src or d.startswith(src + "/")]:
                        r.dirs.discard(d)
                        r.dirs.add(target + d[len(src):])
                    for f, data in list(r.files.items()):
                        if f.startswith(src + "/"):
                            del r.files[f]
                            r.files[target + f[len(src):]] = data
                elif src in r.files:
                    r.files[target] = r.files.pop(src)

    def rename_path(self, remote_path: str, new_name: str) -> None:
        r = self.remote
        with r.lock:
            r.check_failure()
            src = "/" + remote_path.strip("/")
            target = (src.rsplit("/", 1)[0] if "/" in src.rstrip("/") else "") + "/" + new_name
            r.rename_calls.append((src, new_name))
            if src in r.files:
                r.files[target] = r.files.pop(src)
            elif src in r.dirs:
                for d in [d for d in r.dirs if d == src or d.startswith(src + "/")]:
                    r.dirs.discard(d)
                    r.dirs.add(target + d[len(src):])
                for f, data in list(r.files.items()):
                    if f.startswith(src + "/"):
                        r.files[target + f[len(src):]] = r.files.pop(f)

    def upload_file(self, local_path, remote_dir: str, progress_cb=None):
        r = self.remote
        local_path = Path(local_path)
        name = local_path.name
        if name in r.fail_upload_names:
            raise TeraboxError(f"Simulated upload failure for {name}")
        with r.lock:
            r.check_failure()
            if remote_dir not in r.dirs:
                raise TeraboxApiError("The parent folder does not exist on Terabox.", -11)
            target = remote_dir.rstrip("/") + "/" + name
            if target in r.dirs:
                raise TeraboxError("A folder with that name is in the way.")
            data = local_path.read_bytes()
            if progress_cb:
                progress_cb(0.4)
            r.files[target] = data
            if progress_cb:
                progress_cb(1.0)
            r.uploads.append(target)
            return RemoteEntry(name, target, False, len(data), 0, 0)


# --------------------------------------------------------------------------- harness
class Harness:
    def __init__(self, base: Path, folder_name: str = "MyProject", remote_base: str = "/TeraboxSync"):
        self.base = base
        self.local = base / folder_name
        self.local.mkdir(parents=True, exist_ok=True)
        self.remote = FakeRemote()
        self.backend = FakeBackend(self.remote)
        self.cfg = Config(base / "config.json")
        # Tests run at full speed; human pacing has its own test below.
        self.cfg.update({
            "local_root": str(self.local), "remote_base": remote_base, "auto_sync": True, "mirror_deletes": True,
            "upload_gap_min": 0.0, "upload_gap_max": 0.0, "op_delay_min": 0.0, "op_delay_max": 0.0,
            "batch_size": 0, "batch_break_min": 0.0, "batch_break_max": 0.0, "startup_delay": 0.0,
        })
        self.state = SyncState(base / "state.db")
        self.events: list[tuple[str, dict]] = []
        self.lock = threading.Lock()
        self.engine = SyncEngine(self.cfg, self.state, self.backend, self._emit)
        self.engine._settle_seconds = 0.0
        self.remote_root = f"{remote_base}/{folder_name}"
        self._started = False

    def _emit(self, type_, payload):
        with self.lock:
            self.events.append((type_, payload))

    def start(self, wait_initial: bool = True):
        self.engine.start()
        self._started = True
        if wait_initial:
            self.wait(lambda: not self.engine.busy and self.engine._cmd_q.empty() and self.engine.connected, 10)
            time.sleep(0.15)
            self.wait(lambda: not self.engine.busy and self.engine._cmd_q.empty(), 20)

    def stop(self):
        if self._started:
            self.engine.stop(timeout=5)
            self._started = False
        self.state.close()

    def write(self, rel: str, data: bytes) -> Path:
        p = self.local / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        # avoid mtime collisions with previous versions
        st = p.stat()
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))
        return p

    def wait(self, cond, timeout: float = 15.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if cond():
                return True
            time.sleep(0.03)
        return False

    def pass_(self, verify: bool = False, trigger: str = "manual", timeout: float = 30.0):
        seq = self.engine._pass_seq
        self.engine.cmd_q.put(("run_pass", verify, trigger))
        ok = self.wait(lambda: self.engine._pass_seq > seq and not self.engine.busy and self.engine._cmd_q.empty(), timeout)
        assert ok, "sync pass did not finish in time"
        time.sleep(0.05)

    def last_state(self) -> dict:
        with self.lock:
            for t, p in reversed(self.events):
                if t == "state":
                    return p
        return {}

    def logs(self) -> list[dict]:
        return list(self.engine.logs)


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


TESTS = []


def test(fn):
    TESTS.append(fn)
    return fn


# --------------------------------------------------------------------------- tests
@test
def test_initial_nested_upload_and_extras(tmp: Path):
    h = Harness(tmp / "t1")
    # Pre-existing unrelated content on Terabox must never be touched.
    h.remote.add_dir("/TeraboxSync")
    h.remote.add_file("/TeraboxSync/unrelated.txt", b"keep me")
    h.write("a.txt", b"alpha")
    h.write("sub/b.txt", b"bravo")
    h.write("deep/x/y/z/c.bin", bytes(range(256)) * 10)
    (h.local / "empty_dir").mkdir()
    (h.local / "nested_empty" / "inner").mkdir(parents=True)
    h.write("Thumbs.db", b"junk")
    h.write("desktop.ini", b"junk")
    h.write("~$report.docx", b"lock")
    h.write("sub/.DS_Store", b"junk")
    try:
        h.start()
        r = h.remote_root
        check(h.remote.content(f"{r}/a.txt") == b"alpha", "a.txt uploaded")
        check(h.remote.content(f"{r}/sub/b.txt") == b"bravo", "sub/b.txt uploaded")
        check(h.remote.content(f"{r}/deep/x/y/z/c.bin") == bytes(range(256)) * 10, "deep file uploaded")
        check(f"{r}/empty_dir" in h.remote.dirs, "empty dir created")
        check(f"{r}/nested_empty/inner" in h.remote.dirs, "nested empty dirs created")
        check(f"{r}/Thumbs.db" not in h.remote.files, "Thumbs.db ignored")
        check(f"{r}/desktop.ini" not in h.remote.files, "desktop.ini ignored")
        check(f"{r}/~$report.docx" not in h.remote.files, "office lock ignored")
        check(f"{r}/sub/.DS_Store" not in h.remote.files, ".DS_Store ignored")
        check(h.remote.content("/TeraboxSync/unrelated.txt") == b"keep me", "unrelated remote file untouched")
        st = h.engine.snapshot()
        check(st["stats"]["files"] == 3, f"3 files tracked, got {st['stats']['files']}")
        check(st["stats"]["dirs"] == 8, f"8 dirs tracked, got {st['stats']['dirs']}")
        check(st["stats"]["last_result"] == "ok", f"last_result ok, got {st['stats']['last_result']}")
        check(h.engine.connected, "connected")
        # Unknown remote extras inside the mirror are kept too.
        h.remote.add_file(f"{r}/sub/extra-unknown.txt", b"someone else's file")
        h.remote.add_dir(f"{r}/extra_dir")
        uploads_before = len(h.remote.uploads)
        h.pass_(verify=True)
        check(len(h.remote.uploads) == uploads_before, "second pass uploads nothing")
        check(h.remote.content(f"{r}/sub/extra-unknown.txt") == b"someone else's file", "unknown extra kept")
        check(f"{r}/extra_dir" in h.remote.dirs, "unknown extra dir kept")
        check(not any("extra-unknown" in c or "extra_dir" in c for call in h.remote.delete_calls for c in call), "no deletes of extras")
        msgs = [l["message"] for l in h.logs()]
        check(any("already in sync" in m for m in msgs), "reports already in sync")
    finally:
        h.stop()


@test
def test_watch_new_modify_touch_delete(tmp: Path):
    h = Harness(tmp / "t2")
    h.write("one.txt", b"one")
    h.write("docs/two.txt", b"two-two")
    try:
        h.start()
        r = h.remote_root
        check(h.remote.content(f"{r}/one.txt") == b"one", "initial one")
        check(h.remote.content(f"{r}/docs/two.txt") == b"two-two", "initial two")

        # --- new file detected by the live watcher (debounce)
        h.write("docs/three.txt", b"three")
        check(h.wait(lambda: h.remote.content(f"{r}/docs/three.txt") == b"three", 12), "watcher uploaded new file")
        check(h.wait(lambda: not h.engine.busy and h.engine._cmd_q.empty(), 5), "engine idle")

        # --- modified, same size, different content -> replaced
        uploads = len(h.remote.uploads)
        h.write("docs/two.txt", b"TWO-TWO")
        h.pass_(verify=False)
        check(h.remote.content(f"{r}/docs/two.txt") == b"TWO-TWO", "same-size modification replaced")
        check(len(h.remote.uploads) == uploads + 1, "exactly one upload for modification")
        check(f"{r}/docs/two.txt" in h.remote.files, "still single remote entry")

        # --- modified, different size -> replaced
        h.write("one.txt", b"one plus more")
        h.pass_(verify=False)
        check(h.remote.content(f"{r}/one.txt") == b"one plus more", "modified content replaced")

        # --- touched only (same bytes, new mtime) -> NOT uploaded
        uploads = len(h.remote.uploads)
        p = h.local / "one.txt"
        st = p.stat()
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 30_000_000))
        h.pass_(verify=False)
        check(len(h.remote.uploads) == uploads, "touch-only change did not upload")
        rec = h.state.get_file("one.txt")
        check(rec is not None and rec.local_mtime_ns == p.stat().st_mtime_ns, "state mtime updated after touch")

        # --- deleted local file -> removed remotely and from state
        (h.local / "one.txt").unlink()
        h.pass_(verify=False)
        check(f"{r}/one.txt" not in h.remote.files, "deleted file removed from remote")
        check(h.state.get_file("one.txt") is None, "deleted file removed from state")
        check(h.remote.content(f"{r}/docs/two.txt") == b"TWO-TWO", "other files untouched")

        # --- deleted local folder -> removed recursively
        shutil.rmtree(h.local / "docs")
        h.pass_(verify=False)
        check(f"{r}/docs" not in h.remote.dirs, "deleted folder removed from remote")
        check(not any(k.startswith(f"{r}/docs/") for k in h.remote.files), "nested remote files removed")
        check(not any(k.startswith("docs") for k in h.state.get_files()), "nested files removed from state")
        check(not any(k.startswith("docs") for k in h.state.get_dirs()), "nested dirs removed from state")
        check(h.engine.snapshot()["stats"]["files"] == 0, "no tracked files remain")
    finally:
        h.stop()


@test
def test_remote_drift_and_conflicts(tmp: Path):
    h = Harness(tmp / "t3")
    h.write("keep.txt", b"keep")
    h.write("drift.txt", b"drift-data")
    h.write("changed-size.txt", b"12345")
    h.write("item.txt", b"i am a file")
    h.write("folder/inner.txt", b"inner")
    try:
        h.start()
        r = h.remote_root
        check(h.remote.content(f"{r}/drift.txt") == b"drift-data", "initial drift")

        # Remote drift: missing file, resized file, file replaced by folder
        del h.remote.files[f"{r}/drift.txt"]
        h.remote.files[f"{r}/changed-size.txt"] = b"12"
        del h.remote.files[f"{r}/item.txt"]
        h.remote.dirs.add(f"{r}/item.txt")
        h.remote.files[f"{r}/item.txt/inside.txt"] = b"who put this here"
        # Remote folder replaced by a file
        for d in [d for d in h.remote.dirs if d == f"{r}/folder" or d.startswith(f"{r}/folder/")]:
            h.remote.dirs.discard(d)
        h.remote.files.pop(f"{r}/folder/inner.txt", None)
        h.remote.files[f"{r}/folder"] = b"i am a file blocking the folder"

        h.pass_(verify=True)
        check(h.remote.content(f"{r}/drift.txt") == b"drift-data", "missing remote file restored")
        check(h.remote.content(f"{r}/changed-size.txt") == b"12345", "size-drifted remote file restored")
        check(h.remote.content(f"{r}/item.txt") == b"i am a file", "remote folder in the way replaced by file")
        check(f"{r}/item.txt" not in h.remote.dirs and f"{r}/item.txt/inside.txt" not in h.remote.files, "conflicting remote folder removed")
        check(f"{r}/folder" in h.remote.dirs, "remote file in the way replaced by folder")
        check(h.remote.content(f"{r}/folder/inner.txt") == b"inner", "nested file restored under recreated folder")
        check(h.remote.content(f"{r}/keep.txt") == b"keep", "untouched file intact")
        st = h.engine.snapshot()
        check(st["stats"]["last_result"] == "ok", f"conflict pass ok, got {st['stats']['last_result']}")
        check(st["stats"]["files"] == 5, f"5 files tracked, got {st['stats']['files']}")

        # A watch-triggered pass (no verify) after remote drift cannot see the drift;
        # a manual verify pass must repair it again.
        del h.remote.files[f"{r}/keep.txt"]
        h.pass_(verify=True)
        check(h.remote.content(f"{r}/keep.txt") == b"keep", "restored again on verify")
    finally:
        h.stop()


@test
def test_mirror_deletes_off_and_delete_replace(tmp: Path):
    h = Harness(tmp / "t4")
    h.cfg.update({"mirror_deletes": False})
    h.write("a.txt", b"a")
    h.write("b.txt", b"b")
    try:
        h.start()
        r = h.remote_root
        check(h.remote.content(f"{r}/a.txt") == b"a", "a uploaded")
        (h.local / "a.txt").unlink()
        h.pass_(verify=False)
        check(h.remote.content(f"{r}/a.txt") == b"a", "remote file kept when mirror deletes off")
        check(h.state.get_file("a.txt") is None, "state row dropped for kept remote file")
        # re-create with different content -> replaces remote
        h.write("a.txt", b"a-new")
        h.pass_(verify=False)
        check(h.remote.content(f"{r}/a.txt") == b"a-new", "re-created file replaces kept remote copy")
        # deleted folder stays remotely too
        (h.local / "b.txt").unlink()
        h.pass_(verify=False)
        check(h.remote.content(f"{r}/b.txt") == b"b", "b kept remotely")
        check(h.engine.snapshot()["stats"]["files"] == 1, "only re-created file tracked")
        msgs = [l["message"] for l in h.logs()]
        check(any("Kept on Terabox" in m for m in msgs), "logs kept remote mention")
    finally:
        h.stop()


@test
def test_pause_resume_and_retry(tmp: Path):
    h = Harness(tmp / "t5")
    h.write("first.txt", b"first")
    try:
        h.start()
        r = h.remote_root
        check(h.remote.content(f"{r}/first.txt") == b"first", "initial upload")

        # pause -> new local file must not sync automatically
        h.engine.request_pause()
        check(h.wait(lambda: h.engine.paused and h.engine._cmd_q.empty(), 5), "pause command processed")
        h.write("while-paused.txt", b"paused")
        time.sleep(2.2)  # longer than the watcher debounce
        check(h.remote.content(f"{r}/while-paused.txt") is None, "no upload while paused")
        seq = h.engine._pass_seq
        h.engine.cmd_q.put(("run_pass", False, "watch"))
        check(h.wait(lambda: h.engine._cmd_q.empty() and not h.engine.busy, 5), "watch command processed")
        time.sleep(0.2)
        check(h.engine._pass_seq == seq, "non-manual pass skipped while paused")
        check(h.remote.content(f"{r}/while-paused.txt") is None, "still no upload while paused")

        # resume -> queued pass picks it up
        h.engine.request_resume()
        check(h.wait(lambda: h.remote.content(f"{r}/while-paused.txt") == b"paused", 10), "uploaded after resume")

        # failed upload -> partial result, no state row, automatic retry path works
        h.remote.fail_upload_names.add("flaky.txt")
        h.write("flaky.txt", b"flaky")
        h.pass_(verify=False)
        check(h.remote.content(f"{r}/flaky.txt") is None, "failed upload not on remote")
        check(h.state.get_file("flaky.txt") is None, "failed upload not tracked as synced")
        st = h.engine.snapshot()
        check(st["stats"]["last_result"] == "partial", f"partial result expected, got {st['stats']['last_result']}")
        check(h.engine._retry_at > 0, "retry scheduled")
        h.remote.fail_upload_names.clear()
        h.pass_(verify=False, trigger="retry")
        check(h.remote.content(f"{r}/flaky.txt") == b"flaky", "retry uploaded the file")
        st = h.engine.snapshot()
        check(st["stats"]["last_result"] == "ok", f"ok after retry, got {st['stats']['last_result']}")
    finally:
        h.stop()


@test
def test_auth_expiry_reconnect_and_login_cancel(tmp: Path):
    h = Harness(tmp / "t6")
    h.write("a.txt", b"a")
    try:
        h.start()
        r = h.remote_root
        check(h.engine.connected, "initially connected")

        # Session expires mid-flight
        h.remote.raise_auth = True
        h.backend.valid_session = False
        h.write("b.txt", b"b")
        h.pass_(verify=True)
        st = h.engine.snapshot()
        check(not st["connection"]["connected"], "disconnected after auth expiry")
        check(st["connection"]["has_saved_session"] is False, "no valid session")
        check(st["stats"]["last_result"] == "auth", f"auth result, got {st['stats']['last_result']}")
        h.remote.raise_auth = False

        # Cancel a sign-in attempt
        h.backend.login_mode = "hang"
        h.engine.request_connect()
        check(h.wait(lambda: h.engine.login_active, 5), "login became active")
        h.engine.request_cancel_login()
        check(h.wait(lambda: not h.engine.login_active and h.engine._cmd_q.empty(), 8), "login cancelled")
        check(not h.engine.connected, "still disconnected after cancel")
        check(h.backend.login_calls == 1, "login called once")

        # Successful reconnect resumes automatically and syncs
        h.backend.login_mode = "ok"
        h.engine.request_connect()
        check(h.wait(lambda: h.engine.connected and h.remote.content(f"{r}/b.txt") == b"b", 12), "reconnected and synced")
        st = h.engine.snapshot()
        check(st["stats"]["last_result"] == "ok", f"ok after reconnect, got {st['stats']['last_result']}")
        check(h.backend.login_calls == 2, "login called twice")
    finally:
        h.stop()


@test
def test_change_folder_and_base_conflicts(tmp: Path):
    h = Harness(tmp / "t7")
    h.write("a.txt", b"a")
    try:
        h.start()
        check(h.remote.content(f"{h.remote_root}/a.txt") == b"a", "first folder synced")
        old_root = h.remote_root

        # Change local folder -> state resets, new folder mirrors under <base>/<new name>
        old_local = str(h.local)
        h.local = tmp / "t7" / "SecondFolder"
        h.local.mkdir()
        (h.local / "s.txt").write_bytes(b"second")
        old_cfg = h.cfg.snapshot()
        h.cfg.update({"local_root": str(h.local)})
        h.engine.request_reload(old_cfg)
        check(h.wait(lambda: h.remote.content("/TeraboxSync/SecondFolder/s.txt") == b"second" and not h.engine.busy, 12), "new folder mirrored")
        check(h.remote.content(f"{old_root}/a.txt") == b"a", "old remote mirror left intact")
        st = h.engine.snapshot()
        check(st["stats"]["files"] == 1, f"state reset to 1 file, got {st['stats']['files']}")
        check(st["setup"]["remote_root"] == "/TeraboxSync/SecondFolder", "setup shows new remote root")

        # Changing the remote base moves the mirror (uploads from scratch there)
        old_cfg = h.cfg.snapshot()
        h.cfg.update({"remote_base": "/OtherBase"})
        h.engine.request_reload(old_cfg)
        check(h.wait(lambda: h.remote.content("/OtherBase/SecondFolder/s.txt") == b"second", 12), "new base mirrored")
        h.pass_(verify=True)
        check(h.remote.content("/OtherBase/SecondFolder/s.txt") == b"second", "new base content persists")
        check(h.remote.content("/TeraboxSync/SecondFolder/s.txt") == b"second", "previous base left intact")
        check(h.remote.content("/TeraboxSync/unrelated.txt") if "/TeraboxSync/unrelated.txt" in h.remote.files else True, "extras untouched")
    finally:
        h.stop()


@test
def test_base_folder_blocked_by_remote_file(tmp: Path):
    h = Harness(tmp / "t8")
    h.write("a.txt", b"a")
    h.remote.add_file("/TeraboxSync", b"a remote file named like the base folder")
    try:
        h.start()
        # Must NOT delete the pre-existing remote file that collides with the base folder.
        check(h.remote.content("/TeraboxSync") == b"a remote file named like the base folder", "pre-existing file kept")
        check(not any("/TeraboxSync" in c for call in h.remote.delete_calls for c in call), "no delete attempted for base")
        st = h.engine.snapshot()
        check(st["stats"]["last_result"] == "partial", f"partial expected, got {st['stats']['last_result']}")
        msgs = [l["message"] for l in h.logs()]
        check(any("already exists" in m for m in msgs), "explains the conflict")
    finally:
        h.stop()


@test
def test_pace_config_presets_and_bounds(tmp: Path):
    cfg = Config(tmp / "config.json")
    check(cfg.get("pace_preset") == "balanced", "default preset balanced")
    check(cfg.get("batch_size") == 8 and cfg.get("upload_gap_min") == 2.0, "balanced defaults")
    snap = cfg.update({"pace_preset": "gentle"})
    check(snap["upload_gap_min"] == 6.0 and snap["batch_size"] == 5 and snap["batch_break_max"] == 240.0, f"gentle preset applied: {snap}")
    # Selecting a preset and passing explicit numbers: the explicit numbers win.
    snap = cfg.update({"pace_preset": "brisk", "upload_gap_min": 9.0})
    check(snap["upload_gap_min"] == 9.0 and snap["batch_size"] == 20, f"explicit value overrides preset: {snap}")
    # min/max pairs are repaired, values clamped, unknown keys ignored.
    snap = cfg.update({"pace_preset": "custom", "upload_gap_min": 12, "upload_gap_max": 1, "batch_size": 9999,
                       "login_wait_minutes": 1, "op_delay_min": -5, "unknown_key": "x"})
    check(snap["upload_gap_max"] == 12.0, f"max raised to min: {snap}")
    check(snap["batch_size"] == 500, f"batch size clamped: {snap['batch_size']}")
    check(snap["login_wait_minutes"] == 3, f"login wait clamped: {snap['login_wait_minutes']}")
    check(snap["op_delay_min"] == 0.0, f"negative delay clamped: {snap['op_delay_min']}")
    check("unknown_key" not in snap, "unknown keys ignored")
    # Persisted and reloaded.
    cfg2 = Config(tmp / "config.json")
    check(cfg2.get("pace_preset") == "custom" and cfg2.get("upload_gap_max") == 12.0, "persisted")
    check(cfg2.get("login_wait_minutes") == 3, "persisted login wait")


@test
def test_human_pace_gaps_breaks_and_pause(tmp: Path):
    h = Harness(tmp / "t10")
    h.write("p1.txt", b"1")
    h.write("p2.txt", b"2")
    try:
        h.start()
        r = h.remote_root
        check(h.remote.content(f"{r}/p1.txt") == b"1", "initial files uploaded")

        # Gaps + batch breaks slow the pass down and are announced in the log.
        h.cfg.update({"upload_gap_min": 0.04, "upload_gap_max": 0.04, "batch_size": 2,
                      "batch_break_min": 0.18, "batch_break_max": 0.18})
        for i in range(5):
            h.write(f"batch/f{i}.txt", f"file {i}".encode())
        t0 = time.time()
        h.pass_(verify=False)
        elapsed = time.time() - t0
        check(all(h.remote.content(f"{r}/batch/f{i}.txt") == f"file {i}".encode() for i in range(5)), "all paced files uploaded")
        check(elapsed >= 0.50, f"pacing took at least 5 gaps + 2 breaks (~0.56s), took {elapsed:.2f}s")
        msgs = [l["message"] for l in h.logs()]
        check(sum("Short break after" in m for m in msgs) == 2, f"two batch breaks logged: {msgs[-6:]}")
        check(any("Short break after 2 files" in m for m in msgs) and any("Short break after 4 files" in m for m in msgs), "break messages name the batch size")

        # Pausing during a rest stops the pass quickly and resumes later.
        h.cfg.update({"upload_gap_min": 5.0, "upload_gap_max": 5.0, "batch_size": 0, "watch_debounce_seconds": 60.0})
        h.write("later/a.txt", b"a")
        h.write("later/b.txt", b"b")
        seq = h.engine._pass_seq
        h.engine.cmd_q.put(("run_pass", False, "watch"))
        check(h.wait(lambda: h.engine.busy, 5), "paced pass started")
        t0 = time.time()
        time.sleep(0.25)
        h.engine.request_pause()
        check(h.wait(lambda: not h.engine.busy and h.engine._pass_seq > seq and h.engine._cmd_q.empty(), 4), "paused pass ended quickly")
        check(time.time() - t0 < 2.5, f"pause interrupted the 5s rest, took {time.time() - t0:.2f}s")
        check(h.remote.content(f"{r}/later/a.txt") is None and h.remote.content(f"{r}/later/b.txt") is None, "nothing uploaded after pause during rest")
        st = h.engine.snapshot()
        check(st["stats"]["last_result"] == "paused", f"last_result paused, got {st['stats']['last_result']}")

        h.cfg.update({"upload_gap_min": 0.03, "upload_gap_max": 0.03})
        h.engine.request_resume()
        check(h.wait(lambda: h.remote.content(f"{r}/later/a.txt") == b"a" and h.remote.content(f"{r}/later/b.txt") == b"b", 10), "uploads completed after resume")
    finally:
        h.stop()


@test
def test_login_uses_configured_wait(tmp: Path):
    h = Harness(tmp / "t11")
    h.backend.valid_session = False  # no saved session: Connect starts a fresh sign-in
    h.cfg.update({"login_wait_minutes": 17})
    try:
        h.start(wait_initial=False)
        h.engine.request_connect()
        check(h.wait(lambda: h.backend.login_calls == 1 and not h.engine.login_active and h.engine.connected, 8), "login finished")
        check(h.backend.login_timeouts == [17 * 60], f"login timeout passed: {h.backend.login_timeouts}")
        msgs = [l["message"] for l in h.logs()]
        check(any("Take your time" in m for m in msgs), f"reassuring sign-in log: {msgs[:4]}")
    finally:
        h.stop()


@test
def test_import_session_key_last_resort(tmp: Path):
    from terabox_sync.terabox import SessionKeyError, parse_session_key

    # Parsing: full header, single pair, bare value, Cookie: prefix, JSON export.
    by_name = {c["name"]: c for c in parse_session_key("ndus=abc123; lang=en")}
    check(set(by_name) == {"ndus", "lang"} and by_name["ndus"]["value"] == "abc123", f"cookie header parse: {list(by_name)}")
    check(by_name["ndus"]["domain"] == ".terabox.com" and by_name["ndus"]["secure"], "cookie scoped to terabox")
    check(parse_session_key("ndus=abc123")[0]["value"] == "abc123", "single name=value pair")
    bare = parse_session_key("0123456789abcdef0123")
    check(len(bare) == 1 and bare[0]["name"] == "ndus" and bare[0]["value"] == "0123456789abcdef0123", "bare value treated as ndus")
    check(parse_session_key("Cookie: ndus=xyz; BAIDUID=q")[0]["value"] == "xyz", "Cookie: prefix stripped")
    check(parse_session_key('{"cookies": [{"name": "ndus", "value": "jval"}]}')[0]["value"] == "jval", "JSON cookies list")
    check(parse_session_key('{"ndus": "kval"}')[0]["value"] == "kval", "JSON name/value object")
    for bad in ("", "   ", "hello world", "a=b; c=d", '[{"name": "", "value": "x"}]'):
        try:
            parse_session_key(bad)
            check(False, f"bad session key accepted: {bad!r}")
        except SessionKeyError:
            pass

    h = Harness(tmp / "keyok")
    h.backend.valid_session = False
    h.write("a.txt", b"alpha")
    try:
        h.start(wait_initial=False)
        check(not h.engine.connected, "starts disconnected without a session")
        h.engine.request_import_session("ndus=abc123; lang=en")
        check(h.wait(lambda: h.backend.import_calls and not h.engine.login_active and h.engine.connected, 8), "session key connected")
        check(h.backend.import_calls == ["ndus=abc123; lang=en"], f"key text passed through: {h.backend.import_calls}")
        check(h.backend.valid_session, "backend session marked valid")
        check(h.wait(lambda: h.remote.content(f"{h.remote_root}/a.txt") == b"alpha", 10), "sync starts after key import")
        msgs = [l["message"] for l in h.logs()]
        check(any("Checking your session key" in m for m in msgs), f"checking log: {msgs[:5]}")
        check(any("connected with your session key" in m for m in msgs), f"success log: {msgs[:8]}")
        toasts = [p for t, p in h.events if t == "toast"]
        check(any(t.get("kind") == "success" and "Connected to Terabox" in t.get("message", "") for t in toasts), f"success toast: {toasts}")
        check(h.last_state().get("connection", {}).get("login_method") == "", "login_method cleared after import")
    finally:
        h.stop()

    h2 = Harness(tmp / "keybad")
    h2.backend.valid_session = False
    h2.backend.import_ok = False
    try:
        h2.start(wait_initial=False)
        h2.engine.request_import_session("ndus=expired")
        check(h2.wait(lambda: h2.backend.import_calls and not h2.engine.login_active and h2.engine._cmd_q.empty(), 8), "failed import settled")
        check(not h2.engine.connected, "stays disconnected after a rejected key")
        msgs = [l["message"] for l in h2.logs()]
        check(any("Session key sign-in failed" in m and "did not accept" in m for m in msgs), f"failure log: {msgs[-4:]}")
        toasts = [p for t, p in h2.events if t == "toast"]
        check(any(t.get("kind") == "error" and "did not accept" in t.get("message", "") for t in toasts), f"error toast: {toasts}")
        # Retrying with a good key afterwards still works.
        h2.backend.import_ok = True
        h2.engine.request_import_session("ndus=fresh")
        check(h2.wait(lambda: h2.engine.connected and not h2.engine.login_active, 8), "retry with a fresh key connects")
    finally:
        h2.stop()


@test
def test_scan_ignores_and_helpers(tmp: Path):
    root = tmp / "scanroot"
    root.mkdir()
    (root / "f.txt").write_bytes(b"hello")
    (root / "sub").mkdir()
    (root / "sub" / "g.txt").write_bytes(b"world")
    files, dirs = scan_local(str(root), settle_seconds=0)
    check(set(files) == {"f.txt", "sub/g.txt"}, f"scan files: {set(files)}")
    check(dirs == {"sub"}, f"scan dirs: {dirs}")


@test
def test_idle_is_event_driven_and_releases_browser(tmp: Path):
    h = Harness(tmp / "idle")
    h.write("a.txt", b"a")
    try:
        h.start()
        check(h.engine._tick() is None, "no periodic work scheduled while idle")
        h.write("b.txt", b"b")
        h.engine.notify_fs_change()
        check(h.wait(lambda: h.remote.content(f"{h.remote_root}/b.txt") == b"b", 5), "wakeup event starts the sync promptly")
        check(h.engine._tick() is None, "returns to zero-wakeup idle after sync")
    finally:
        h.stop()


@test
def test_file_manager_engine_commands(tmp: Path):
    h = Harness(tmp / "fm")
    h.write("a.txt", b"alpha")
    h.write("sub/b.txt", b"bravo")
    try:
        h.start()
        root = h.remote_root

        listed = h.engine.fm_list("/")
        check(listed.get("ok"), f"fm_list root: {listed}")
        check(any(e["name"] == "TeraboxSync" and e["is_dir"] for e in listed["entries"]), f"root entries: {listed['entries']}")

        made = h.engine.fm_mkdir("/", "Archive")
        check(made.get("ok") and made["path"] == "/Archive", f"fm_mkdir: {made}")
        check("/Archive" in h.remote.dirs, "Archive created on fake remote")

        copied = h.engine.fm_copy([f"{root}/a.txt"], "/Archive")
        check(copied.get("ok"), f"fm_copy: {copied}")
        check(h.remote.content("/Archive/a.txt") == b"alpha" and h.remote.content(f"{root}/a.txt") == b"alpha", "copy keeps source and creates target")

        moved = h.engine.fm_move([f"{root}/sub"], "/Archive")
        check(moved.get("ok"), f"fm_move: {moved}")
        check(h.remote.content("/Archive/sub/b.txt") == b"bravo" and f"{root}/sub/b.txt" not in h.remote.files, "folder move relocates contents")

        renamed = h.engine.fm_rename("/Archive/a.txt", "alpha-2.txt")
        check(renamed.get("ok"), f"fm_rename: {renamed}")
        check(h.remote.content("/Archive/alpha-2.txt") == b"alpha" and "/Archive/a.txt" not in h.remote.files, "rename preserves content")

        deleted = h.engine.fm_delete(["/Archive/alpha-2.txt"])
        check(deleted.get("ok"), f"fm_delete: {deleted}")
        check("/Archive/alpha-2.txt" not in h.remote.files, "delete removes the item")

        bad_name = h.engine.fm_mkdir("/", "no/slash")
        check(not bad_name.get("ok") and "slashes" in bad_name["error"], f"invalid folder name rejected: {bad_name}")
        bad_dest = h.engine.fm_copy(["/Archive"], "/Archive/inside")
        check(not bad_dest.get("ok") and "into itself" in bad_dest["error"], f"copy into itself rejected: {bad_dest}")
        stale = h.engine.fm_list("/DoesNotExist")
        check(not stale.get("ok"), f"missing folder returns error: {stale}")

        # Interactive calls run on the engine thread even during an active sync.
        h.write("c.txt", b"charlie")
        h.engine.notify_fs_change()
        fm = h.engine.fm_list("/Archive")
        check(fm.get("ok") and any(e["name"] == "sub" for e in fm["entries"]), f"fm_list responds during sync: {fm}")
        check(h.wait(lambda: h.remote.content(f"{root}/c.txt") == b"charlie", 10), "sync resumes after file-manager call")

        h.remote.raise_auth = True
        expired = h.engine.fm_list("/")
        check(not expired.get("ok") and expired.get("auth"), f"auth expiry surfaced to UI: {expired}")
        check(not h.engine.connected, "auth expiry disconnects engine")
        h.remote.raise_auth = False
    finally:
        h.stop()


@test
def test_offline_keeps_session_and_redacts_errors(tmp: Path):
    h = Harness(tmp / "offline")
    h.write("a.txt", b"alpha")
    try:
        h.start()
        check(h.wait(lambda: h.remote.content(f"{h.remote_root}/a.txt") == b"alpha", 5), "initial sync succeeds")

        h.remote.raise_network = True
        offline = h.engine.fm_list("/")
        check(not offline.get("ok") and offline.get("offline"), f"network failure reported as offline: {offline}")
        check(h.engine.connected, "network error does not disconnect the saved session")
        snap = h.engine.snapshot()
        check(snap["stats"]["last_result"] == "offline", f"offline state recorded: {snap['stats']}")
        check(snap["connection"]["has_saved_session"], "saved session marker intact")
        blob = json.dumps(snap, ensure_ascii=False)
        check("SECRET_NDUS_VALUE_123" not in blob and "ndus=" not in blob and "TOPSECRET456" not in blob,
              "cookies and tokens are redacted from engine state and logs")

        # A manual sync attempt while offline also keeps the session.
        h.engine.request_sync_now()
        time.sleep(0.4)
        check(h.engine.connected, "offline sync pass does not disconnect the saved session")

        h.remote.raise_network = False
        h.engine.request_sync_now()
        check(h.wait(lambda: h.engine.snapshot()["stats"]["last_result"] == "ok", 5), "sync recovers once online")
        check(h.engine.connected, "session still connected after recovery")
    finally:
        h.stop()


@test
def test_redact_sensitive(tmp: Path):
    raw = "Error invoking Python: getaddrinfo ENOTFOUND www.terabox.com\nCookie: ndus=abcDEF123; csrftoken=xyz789; lang=en\nndus=secondTOKEN"
    clean = redact_sensitive(raw)
    check("abcDEF123" not in clean and "xyz789" not in clean and "secondTOKEN" not in clean, f"secrets stripped: {clean}")
    check("cookie: <redacted>" in clean and "ndus=<redacted>" in clean, f"redaction markers present: {clean}")


@test
def test_ignore_patterns(tmp: Path):
    h = Harness(tmp / "t_ignore")
    h.cfg.update({"ignore_patterns": "*.tmp, node_modules, logs/"})
    h.write("keep.txt", b"keep")
    h.write("scratch.tmp", b"temp")
    h.write("node_modules/lib.js", b"lib")
    h.write("logs/run.log", b"log")
    h.write("nested/inner.tmp", b"temp2")
    try:
        h.start()
        r = h.remote_root
        check(h.remote.content(f"{r}/keep.txt") == b"keep", "normal file uploaded")
        check(f"{r}/scratch.tmp" not in h.remote.files, "*.tmp ignored")
        check(f"{r}/nested/inner.tmp" not in h.remote.files, "*.tmp ignored in subfolder")
        check(f"{r}/node_modules" not in h.remote.dirs, "node_modules folder ignored")
        check(f"{r}/logs" not in h.remote.dirs, "logs/ folder ignored")
        # .teraboxignore inside the sync folder also works.
        h.write(".teraboxignore", b"*.bak\nprivate/\n")
        h.write("notes.bak", b"backup")
        h.write("private/secret.txt", b"secret")
        h.pass_()
        check(f"{r}/notes.bak" not in h.remote.files, ".teraboxignore pattern applied")
        check(f"{r}/private" not in h.remote.dirs, ".teraboxignore folder applied")
        # Removing patterns makes the skipped files eligible.
        h.cfg.update({"ignore_patterns": ""})
        h.pass_()
        check(h.remote.content(f"{r}/scratch.tmp") == b"temp", "unignored file uploaded")
    finally:
        h.stop()


@test
def test_local_move_uses_remote_move(tmp: Path):
    h = Harness(tmp / "t_move")
    h.write("report.txt", b"important report data")
    try:
        h.start()
        r = h.remote_root
        check(h.remote.content(f"{r}/report.txt") == b"important report data", "initial upload")
        before_uploads = len(h.remote.uploads)
        before_moves = len(h.remote.move_calls)
        before_deletes = len(h.remote.delete_calls)
        # Move locally into a new folder.
        src = h.local / "report.txt"
        dst = h.local / "docs" / "report.txt"
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.replace(dst)
        h.pass_()
        check(len(h.remote.move_calls) > before_moves, "remote move used")
        check(len(h.remote.uploads) == before_uploads, "no re-upload for a move")
        check(len(h.remote.delete_calls) == before_deletes, "no remote delete for a move")
        check(h.remote.content(f"{r}/docs/report.txt") == b"important report data", "file at new remote path")
        check(f"{r}/report.txt" not in h.remote.files, "old remote path gone")
        st = h.state.get_files()
        check("docs/report.txt" in st and "report.txt" not in st, "state updated for move")
    finally:
        h.stop()


# --------------------------------------------------------------------------- runner
def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="tbsync_test_"))
    failed = 0
    try:
        for fn in TESTS:
            tmp = base / fn.__name__
            tmp.mkdir(parents=True, exist_ok=True)
            t0 = time.time()
            try:
                fn(tmp)
                print(f"PASS  {fn.__name__}  ({time.time() - t0:.1f}s)")
            except Exception as exc:
                failed += 1
                import traceback

                print(f"FAIL  {fn.__name__}  ({time.time() - t0:.1f}s): {exc}")
                traceback.print_exc()
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print(f"\n{len(TESTS) - failed}/{len(TESTS)} tests passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
