"""Smoke test of the real desktop window (pywebview) without touching user data.

Run:  python tests/app_smoke_test.py
- Starts the app with an isolated TERABOX_SYNC_DATA folder
- Waits for the real window, brings it to the front and screenshots the screen
- Closes the window: (A) with minimize-to-tray off -> app exits cleanly
                    (B) with minimize-to-tray on  -> window hides, process keeps running
"""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TITLE = "Terabox Sync"
user32 = ctypes.windll.user32
WM_CLOSE = 0x0010

EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def find_window(title: str = TITLE):
    found: list[int] = []

    def cb(hwnd, _lparam):
        try:
            if user32.IsWindowVisible(hwnd):
                n = user32.GetWindowTextLengthW(hwnd)
                if n:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    user32.GetWindowTextW(hwnd, buf, n + 1)
                    if buf.value == title:
                        found.append(hwnd)
        except Exception:
            pass
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return found[0] if found else None


def wait_window(title: str = TITLE, timeout: float = 30.0, visible: bool = True):
    deadline = time.time() + timeout
    while time.time() < deadline:
        hwnd = find_window(title)
        if (hwnd is not None) == visible:
            return hwnd
        time.sleep(0.25)
    return None


def get_rect(hwnd):
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def launch(data_dir: Path, tag: str, exe: Path | None = None):
    env = dict(os.environ)
    env["TERABOX_SYNC_DATA"] = str(data_dir)
    env["PYTHONIOENCODING"] = "utf-8"
    env["TERABOX_SYNC_SMOKE"] = "1"
    env["TERABOX_SYNC_SMOKE_PW"] = "1"
    out = open(data_dir / f"stdout_{tag}.log", "w", encoding="utf-8")
    err = open(data_dir / f"stderr_{tag}.log", "w", encoding="utf-8")
    if exe is not None:
        cmd = [str(exe)]
        cwd = str(exe.parent)
    else:
        cmd = [sys.executable, str(ROOT / "run.py")]
        cwd = str(ROOT)
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=out, stderr=err)
    return proc, out, err


def kill_tree(proc: subprocess.Popen) -> None:
    """Kill a process and its children (a one-file PyInstaller exe runs as parent + child)."""
    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        proc.kill()
    except Exception:
        pass


def read_log(data_dir: Path) -> str:
    try:
        return (data_dir / "logs" / "app.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def main() -> int:
    exe: Path | None = None
    if "--exe" in sys.argv:
        exe = Path(sys.argv[sys.argv.index("--exe") + 1]).resolve()
        if not exe.exists():
            print("exe not found:", exe)
            return 1
        print("testing exe:", exe, f"({exe.stat().st_size / 1048576:.1f} MB)")
    base = Path(tempfile.mkdtemp(prefix="tbsync_smoke_"))
    problems: list[str] = []
    procs: list[subprocess.Popen] = []
    try:
        # ---------------- Phase A: close quits the app (minimize to tray disabled)
        data_a = base / "a"
        data_a.mkdir()
        (data_a / "config.json").write_text(json.dumps({"minimize_to_tray": False, "local_root": ""}), encoding="utf-8")
        proc, out, err = launch(data_a, "a", exe)
        procs.append(proc)
        hwnd = wait_window(timeout=35)
        if not hwnd:
            problems.append("window did not appear within 35s")
            out.flush()
            print("stderr:", (data_a / "stderr_a.log").read_text(encoding="utf-8", errors="replace")[-2000:])
            print("log:", read_log(data_a)[-2000:])
        else:
            time.sleep(3.0)
            rect = get_rect(hwnd)
            print("window rect:", rect, "size:", (rect[2] - rect[0], rect[3] - rect[1]))
            # Give the UI time to load and the smoke probe (TERABOX_SYNC_SMOKE=1) to report
            # what the real WebView2 window rendered.
            probe = False
            probe_deadline = time.time() + 40
            while time.time() < probe_deadline:
                log_now = read_log(data_a)
                if "SMOKE_UI" in log_now and "SMOKE_PW" in log_now:
                    probe = True
                    break
                time.sleep(0.3)
            time.sleep(0.6)
            log_probe = read_log(data_a)
            for line in log_probe.splitlines():
                if "SMOKE_UI" in line or "SMOKE_PW" in line:
                    print("probe:", line)
            if not probe:
                problems.append("real window did not report rendered UI + bundled browser check (SMOKE_UI / SMOKE_PW missing)")
            elif "Mirror a folder to Terabox" not in log_probe or "Terabox Sync v1.0.0" not in log_probe:
                problems.append("real window did not render the expected onboarding UI")
            if "SMOKE_PW_ERROR" in log_probe:
                problems.append("bundled browser driver failed: " + log_probe[log_probe.find("SMOKE_PW_ERROR"):][:300])
            elif "SMOKE_PW:" not in log_probe:
                problems.append("bundled browser driver did not launch Chrome")
            try:
                from PIL import ImageGrab

                # Best-effort visual capture of the window's own pixels.
                try:
                    img = ImageGrab.grab(window=hwnd)
                except Exception:
                    img = ImageGrab.grab(bbox=rect)
                extrema = img.convert("L").getextrema()
                print("window capture:", img.size, "luma range:", extrema)
                if extrema[1] - extrema[0] > 40:
                    (ROOT / "inspect").mkdir(exist_ok=True)
                    img.save(ROOT / "inspect" / "app_smoke.png")
            except Exception as exc:
                print("capture skipped:", exc)
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            try:
                code = proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                code = None
                problems.append("app did not exit after WM_CLOSE (minimize_to_tray off)")
            log = read_log(data_a)
            print("exit code:", code)
            if code != 0:
                problems.append(f"unexpected exit code {code}")
            for needle in ("Starting Terabox Sync", "System tray icon started", "Engine started", "Close requested", "Quitting application", "Engine stopped"):
                if needle not in log:
                    problems.append(f"log missing {needle!r}")
            if exe is not None and "frozen=True" not in log:
                problems.append("exe build did not report frozen=True")
            for bad in ("Traceback", "Unhandled exception", "ERROR"):
                if bad in log:
                    idx = log.find(bad)
                    problems.append(f"log contains {bad!r}: {log[max(0, idx - 100):idx + 500]!r}")
            stderr_text = (data_a / "stderr_a.log").read_text(encoding="utf-8", errors="replace")
            for bad in ("Traceback", "maximum recursion", "Error while processing"):
                if bad in stderr_text:
                    problems.append(f"stderr contains {bad!r}")
        out.close()
        err.close()

        # ---------------- Phase B: close hides to tray (minimize to tray enabled by default)
        data_b = base / "b"
        data_b.mkdir()
        (data_b / "config.json").write_text(json.dumps({"minimize_to_tray": True, "local_root": ""}), encoding="utf-8")
        proc2, out2, err2 = launch(data_b, "b", exe)
        procs.append(proc2)
        hwnd2 = wait_window(timeout=35)
        if not hwnd2:
            problems.append("phase B: window did not appear")
        else:
            time.sleep(2.5)
            user32.PostMessageW(hwnd2, WM_CLOSE, 0, 0)
            hidden = False
            deadline = time.time() + 6
            while time.time() < deadline:
                if find_window(TITLE) is None:
                    hidden = True
                    break
                time.sleep(0.2)
            time.sleep(0.8)
            still_running = proc2.poll() is None
            log_b = read_log(data_b)
            print("phase B: still running =", still_running, "| window hidden =", hidden)
            if not still_running:
                problems.append("phase B: app exited instead of hiding to tray")
            if not hidden:
                problems.append("phase B: window still visible after close")
            if "Quitting application" in log_b:
                problems.append("phase B: app quit instead of hiding")
            if "Traceback" in log_b or "Unhandled exception" in log_b:
                problems.append("phase B: traceback in log")
            if "Close requested" not in log_b:
                problems.append("phase B: close handler did not run")
            kill_tree(proc2)
            try:
                proc2.wait(timeout=5)
            except Exception:
                pass
        out2.close()
        err2.close()
    finally:
        for pr in procs:
            try:
                if pr.poll() is None:
                    kill_tree(pr)
            except Exception:
                pass
        time.sleep(0.4)
        shutil.rmtree(base, ignore_errors=True)

    if problems:
        print("APP SMOKE TEST FAILURES:")
        for pr in problems:
            print(" -", pr)
        return 1
    print("PASS  app_smoke_test")
    return 0


if __name__ == "__main__":
    sys.exit(main())
