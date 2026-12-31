"""Drive the real UI (no demo mode) against a mocked pywebview bridge in headless Chrome.

Run:  python tests/ui_bridge_test.py
"""

from __future__ import annotations

import copy
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright  # noqa: E402

INDEX = (ROOT / "terabox_sync" / "web" / "index.html").as_uri()


def make_state(**over):
    state = {
        "revision": 1,
        "version": "1.0.0",
        "config": {
            "local_root": "", "remote_base": "/TeraboxSync", "mirror_deletes": True,
            "minimize_to_tray": True, "start_with_windows": False, "visible_browser": False, "auto_sync": True,
            "pace_preset": "balanced", "upload_gap_min": 2.0, "upload_gap_max": 6.0, "op_delay_min": 0.6, "op_delay_max": 1.8,
            "batch_size": 8, "batch_break_min": 45.0, "batch_break_max": 120.0, "startup_delay": 20.0,
            "watch_debounce_seconds": 1.6, "retry_base_seconds": 20.0, "retry_max_seconds": 300.0, "login_wait_minutes": 30,
        },
        "setup": {"has_folder": False, "folder_missing": False, "local_root": "", "local_name": "", "remote_root": "", "remote_base": "/TeraboxSync"},
        "connection": {"connected": False, "login_active": False, "has_saved_session": False, "visible_browser": False},
        "sync": {"paused": False, "busy": False, "phase": "idle", "current": ""},
        "progress": {"phase": "idle", "current": "", "file_index": 0, "file_total": 0, "file_progress": 0.0, "done": 0, "total": 0,
                     "uploaded": 0, "deleted": 0, "skipped": 0, "failed": 0, "created_dirs": 0, "bytes_uploaded": 0, "bytes_total": 0, "trigger": ""},
        "stats": {"files": 0, "bytes": 0, "dirs": 0, "last_sync_at": None, "last_result": "idle", "last_error": ""},
        "logs": [],
    }
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(state.get(key), dict):
            state[key] = {**state[key], **value}
        else:
            state[key] = value
    return state


def with_folder(**over):
    root = "C:\\Users\\Alex\\Documents\\Projects"
    base = make_state(
        revision=2,
        config={"local_root": root},
        setup={"has_folder": True, "local_root": root, "local_name": "Projects", "remote_root": "/TeraboxSync/Projects"},
    )
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key] = {**base[key], **value}
        else:
            base[key] = value
    return base


def main() -> int:
    s0 = make_state()
    init_js = """
    window.__calls = [];
    window.__api_responses = %s;
    window.pywebview = {
      api: new Proxy({}, {
        get(target, name) {
          if (name === 'then' || typeof name !== 'string') return undefined;
          return (...args) => {
            window.__calls.push([name, ...args]);
            const r = window.__api_responses[name];
            if (typeof r === 'function') return Promise.resolve(r(...args));
            return Promise.resolve(r === undefined ? { ok: true } : r);
          };
        }
      })
    };
    """ % json.dumps({"ui_ready": s0, "get_state": s0, "choose_folder": {"ok": True, "path": "C:\\\\Users\\\\Alex\\\\Documents\\\\Projects"}, "import_session": {"ok": True}}, ensure_ascii=False)

    problems: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1140, "height": 780})
        page.add_init_script(init_js)
        console: list[str] = []
        page.on("console", lambda m: console.append(f"{m.type}: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: console.append(f"pageerror: {e}"))
        page.goto(INDEX, wait_until="load")
        page.wait_for_function("document.querySelector('#heroTitle').textContent.includes('Mirror a folder')", timeout=5000)

        def calls(name=None):
            all_calls = page.evaluate("window.__calls")
            return [c for c in all_calls if name is None or c[0] == name]

        def push(state):
            page.evaluate("s => window.__tsEvent('state', s)", state)
            page.wait_for_timeout(120)

        def text(sel):
            return page.locator(sel).inner_text().strip()

        def expect(cond, msg):
            if not cond:
                problems.append(msg)

        # 0. Clean top bar: Nothing-style dot-matrix TERABOX SYNC title, no icon or extra copy; three page tabs.
        expect(page.locator("#brandMark svg").get_attribute("aria-label") == "TERABOX SYNC", "topbar wordmark reads TERABOX SYNC")
        expect(page.locator("#brandMark .wm-dot").count() > 100, f"dot-matrix wordmark rendered, got {page.locator('#brandMark .wm-dot').count()}")
        expect(page.locator(".brand-icon").count() == 0, "top-left brand icon removed")
        expect(page.locator(".brand-sub").count() == 0, "top-left brand subtitle removed")
        expect(page.locator("#btnLogs").count() == 0, "bottom Open logs file-open button removed")
        expect(text("#tabSync") == "Sync" and "Terabox Files" in text("#tabFiles") and text("#tabLogs") == "Logs", "three page tabs")

        # 1. Onboarding -> choose folder
        expect(text("#heroTitle") == "Mirror a folder to Terabox", f"onboarding title, got {text('#heroTitle')!r}")
        expect(text("#btnPrimary") == "Choose folder", f"primary label, got {text('#btnPrimary')!r}")
        expect(not page.locator("#folderInfo").is_visible(), "folder info hidden in onboarding")
        expect(not page.locator("#statsRow").is_visible(), "stats hidden in onboarding")
        page.click("#btnPrimary")
        page.wait_for_timeout(250)
        expect(len(calls("choose_folder")) == 1, "choose_folder called from hero")
        expect(page.locator(".toast").count() >= 1, "toast shown after choosing folder")

        # 2. Folder chosen, account not connected
        s = with_folder(connection={"connected": False, "has_saved_session": False}, logs=[{"id": 1, "ts": 1700000000, "level": "info", "message": "Folder selected."}])
        page.evaluate("window.__api_responses.get_state = s => s", s)
        push(s)
        expect(text("#heroTitle") == "Connect your Terabox account", f"needs_connect title, got {text('#heroTitle')!r}")
        expect(text("#btnPrimary") == "Connect Terabox", f"connect label, got {text('#btnPrimary')!r}")
        expect(text("#connPillText") == "Not connected", f"pill, got {text('#connPillText')!r}")
        expect(text("#localPath") == "C:\\Users\\Alex\\Documents\\Projects", "local path shown")
        expect(text("#remotePath") == "/TeraboxSync/Projects", "remote path shown")
        expect(text("#btnConnect").replace("\n", " ") .endswith("Connect Terabox"), f"account button, got {text('#btnConnect')!r}")
        expect(text("#statsRow .stat-value >> nth=4") == "0", "synced files 0")
        page.click("#btnConnect")
        page.wait_for_timeout(150)
        expect(len(calls("connect_terabox")) == 1, "connect_terabox called")

        # 2b. Session key fallback (last-resort sign-in)
        expect(page.locator("#btnSessionKey").is_visible(), "session key link shown while not connected")
        page.click("#btnSessionKey")
        page.wait_for_timeout(200)
        expect(page.locator("#sessionModal").is_visible(), "session key modal visible")
        page.click("#btnSessionConnect")
        page.wait_for_timeout(120)
        expect(len(calls("import_session")) == 0, "empty key never calls the API")
        expect(page.locator("#sessionKeyError").is_visible() and "Paste your Terabox session key" in text("#sessionKeyError"), f"inline error: {text('#sessionKeyError')!r}")
        page.fill("#sessionKeyInput", "ndus=abc123; lang=en")
        expect(not page.locator("#sessionKeyError").is_visible(), "typing clears the session key error")
        page.click("#btnSessionConnect")
        page.wait_for_timeout(200)
        imported = calls("import_session")
        expect(len(imported) == 1 and imported[0][1] == "ndus=abc123; lang=en", f"import_session payload: {imported}")
        expect(not page.locator("#sessionModal").is_visible(), "session key modal closes after submit")
        expect("Checking your session key" in text("#toastStack"), f"checking toast: {text('#toastStack')!r}")
        page.click("#btnSessionKey")
        page.wait_for_timeout(150)
        expect(page.input_value("#sessionKeyInput") == "", "session key input cleared on reopen")
        page.keyboard.press("Escape")
        page.wait_for_timeout(120)
        expect(not page.locator("#sessionModal").is_visible(), "Escape closes the session key modal")

        # While a pasted key is being verified the draft shows a dedicated checking state.
        s_key = with_folder(revision=2, connection={"connected": False, "login_active": True, "login_method": "key", "has_saved_session": False})
        push(s_key)
        expect(text("#heroTitle") == "Checking your session key…", f"key checking title, got {text('#heroTitle')!r}")
        expect(not page.locator("#btnPrimary").is_visible() and not page.locator("#btnSessionKey").is_visible(), "hero action and key link hidden while checking key")
        expect(text("#accountBadge") == "Checking key…", f"key checking badge, got {text('#accountBadge')!r}")

        # 3. Login in progress -> cancel
        s = with_folder(revision=3, connection={"connected": False, "login_active": True, "has_saved_session": True})
        push(s)
        expect(text("#heroTitle") == "Finish signing in to Terabox", f"login title, got {text('#heroTitle')!r}")
        expect("indeterminate" in page.get_attribute("#progressTrack", "class"), "indeterminate progress during login")
        expect(text("#btnPrimary") == "Cancel sign-in", f"cancel label, got {text('#btnPrimary')!r}")
        page.click("#btnPrimary")
        page.wait_for_timeout(150)
        expect(len(calls("cancel_login")) == 1, "cancel_login called from hero")
        page.click("#btnConnect")
        page.wait_for_timeout(150)
        expect(len(calls("cancel_login")) == 2, "cancel_login called from account card while signing in")

        # 4. Syncing (uploading) state
        s = with_folder(
            revision=4,
            connection={"connected": True, "login_active": False, "has_saved_session": True},
            sync={"paused": False, "busy": True, "phase": "uploading", "current": "design/logo.png"},
            progress={"phase": "uploading", "current": "design/logo.png", "file_index": 3, "file_total": 7, "file_progress": 0.5,
                      "done": 4, "total": 7, "uploaded": 3, "deleted": 1, "skipped": 10, "failed": 0, "created_dirs": 1,
                      "bytes_uploaded": 1048576, "bytes_total": 4194304, "trigger": "manual"},
            stats={"files": 12, "last_sync_at": None, "last_result": "syncing"},
            logs=[
                {"id": 1, "ts": 1700000000, "level": "folder", "message": "Created folder on Terabox: design"},
                {"id": 2, "ts": 1700000060, "level": "upload", "message": "Uploaded: a.txt"},
                {"id": 3, "ts": 1700000120, "level": "error", "message": "Could not upload 'x.bin': boom"},
            ],
        )
        push(s)
        expect(text("#heroTitle") == "Uploading to Terabox…", f"syncing title, got {text('#heroTitle')!r}")
        sub = text("#heroSub")
        expect("design/logo.png" in sub and "file 3 of 7" in sub and "64%" in sub, f"syncing subtitle: {sub!r}")
        expect(text("#progressPct") == "64%", f"progress pct, got {text('#progressPct')!r}")
        expect("indeterminate" not in page.get_attribute("#progressTrack", "class"), "determinate progress while uploading")
        width = page.evaluate("document.querySelector('#progressFill').style.width")
        expect(width == "64%", f"progress fill width {width!r}")
        expect("1.0 MB of 4.0 MB uploaded" in text("#progressLabel"), f"progress label: {text('#progressLabel')!r}")
        expect(text("#statUploaded") == "3" and text("#statDeleted") == "1" and text("#statRemaining") == "3" and text("#statFailed") == "0" and text("#statSynced") == "12",
               f"stat values {text('#statUploaded')},{text('#statDeleted')},{text('#statRemaining')},{text('#statFailed')},{text('#statSynced')}")
        expect(text("#connPillText") == "Syncing…", f"pill syncing, got {text('#connPillText')!r}")
        expect(page.locator("#progressArea").is_visible(), "progress area visible")
        expect(page.locator(".log-item").count() == 3, f"3 log items, got {page.locator('.log-item').count()}")
        expect(page.locator("#syncFlight").is_visible() and page.locator("#syncFlight .flight-packet").count() == 5,
               "lively transfer animation shown while syncing")
        expect("is-syncing" in page.get_attribute("#hero", "class"), "animated sync state class")
        expect("64%" in page.title() and "Uploading" in page.title(), f"document title: {page.title()!r}")
        expect(page.locator("#btnPrimary").is_disabled(), "primary disabled while syncing")
        expect("spinner" in page.inner_html("#btnPrimary"), "spinner shown in primary while syncing")
        expect(text("#btnSecondary") == "Pause", f"secondary label, got {text('#btnSecondary')!r}")
        page.click("#btnSecondary")
        page.wait_for_timeout(150)
        expect(len(calls("pause_sync")) == 1, "pause_sync called")

        # 5. Older revision is ignored
        push(with_folder(revision=3, connection={"connected": True}, sync={"busy": False, "paused": False}))
        expect(text("#heroTitle") == "Uploading to Terabox…", "stale revision ignored")

        # 5b. Human-paced rest is shown as an active break, not a stalled app.
        resting = copy.deepcopy(s)
        resting["revision"] = 4
        resting["progress"]["phase"] = "resting"
        push(resting)
        expect(text("#heroTitle") == "Taking a short break…", f"resting title, got {text('#heroTitle')!r}")
        expect("Resting between uploads" in text("#progressLabel"), f"resting progress label: {text('#progressLabel')!r}")
        expect("spinner" in page.inner_html("#btnPrimary"), "spinner still active during a rest")
        push(s)

        # 6. Clear logs, then a new log arrives
        page.click("#btnClearLog")
        page.wait_for_timeout(100)
        expect(page.locator(".log-item").count() == 0, "logs cleared")
        s2 = copy.deepcopy(s)
        s2["revision"] = 5
        s2["logs"].append({"id": 4, "ts": 1700000180, "level": "success", "message": "Fresh entry"})
        push(s2)
        expect(page.locator(".log-item").count() == 1, f"only new log after clear, got {page.locator('.log-item').count()}")
        expect("Fresh entry" in text("#activityList"), "fresh log visible")

        # 7. In sync state
        s = with_folder(
            revision=6,
            connection={"connected": True, "has_saved_session": True},
            sync={"paused": False, "busy": False},
            stats={"files": 12, "last_sync_at": 1700000600, "last_result": "ok", "last_error": ""},
            logs=s2["logs"],
        )
        push(s)
        expect(text("#heroTitle") == "Everything is in sync", f"in-sync title, got {text('#heroTitle')!r}")
        expect(text("#connPillText") == "Connected", f"pill connected, got {text('#connPillText')!r}")
        expect(not page.locator("#btnSessionKey").is_visible(), "session key link hidden once connected")
        expect(not page.locator("#progressArea").is_visible(), "progress hidden in sync")
        expect("Last synced" in text("#heroLast"), f"last synced line: {text('#heroLast')!r}")
        expect(page.title() == "In sync · Terabox Sync", f"title in sync: {page.title()!r}")
        page.click("#btnPrimary")
        page.wait_for_timeout(150)
        expect(len(calls("sync_now")) == 1, "sync_now called")
        expect(text("#btnPrimary") == "Starting sync…" and "spinner" in page.inner_html("#btnPrimary"), "optimistic click feedback while engine catches up")

        # 8. Paused state
        s = with_folder(revision=7, connection={"connected": True, "has_saved_session": True}, sync={"paused": True, "busy": False},
                        stats={"files": 12, "last_sync_at": 1700000600, "last_result": "ok"}, logs=s2["logs"])
        push(s)
        expect(text("#heroTitle") == "Sync is paused", f"paused title, got {text('#heroTitle')!r}")
        expect(text("#btnPrimary") == "Resume sync" and text("#btnSecondary") == "Sync now", "paused buttons")
        expect(text("#connPillText") == "Paused", f"pill paused, got {text('#connPillText')!r}")
        page.click("#btnPrimary")
        page.wait_for_timeout(150)
        expect(len(calls("resume_sync")) == 1, "resume_sync called")

        # 9. Attention (partial) state
        s = with_folder(revision=8, connection={"connected": True, "has_saved_session": True}, sync={"paused": False, "busy": False},
                        stats={"files": 12, "last_sync_at": 1700000600, "last_result": "partial", "last_error": "Timed out."}, logs=s2["logs"])
        push(s)
        expect(text("#heroTitle") == "Some items couldn’t be synced", f"attention title, got {text('#heroTitle')!r}")
        expect("Timed out." in text("#heroSub"), "error text shown as subtitle")

        # 10. Reconnect state
        s = with_folder(revision=9, connection={"connected": False, "login_active": False, "has_saved_session": True},
                        stats={"files": 12, "last_sync_at": 1700000600, "last_result": "auth"}, logs=s2["logs"])
        push(s)
        expect(text("#heroTitle") == "Reconnect your Terabox account", f"reconnect title, got {text('#heroTitle')!r}")
        expect(text("#btnPrimary") == "Reconnect Terabox", f"reconnect label, got {text('#btnPrimary')!r}")

        # 11. Settings modal
        s = with_folder(
            revision=10,
            connection={"connected": True, "has_saved_session": True},
            sync={"paused": False, "busy": False},
            stats={"files": 12, "last_sync_at": 1700000600, "last_result": "ok", "last_error": ""},
            logs=s2["logs"],
            config={"start_with_windows": True, "mirror_deletes": True},
        )
        page.evaluate("window.__api_responses.save_settings = v => ({ok: true, settings: v, changed_remote: true, autostart_failed: false})")
        push(s)
        page.click("#btnSettings")
        page.wait_for_timeout(300)
        expect(page.locator("#settingsModal").is_visible(), "settings modal visible")
        expect(page.input_value("#setRemoteBase") == "TeraboxSync", f"remote base field: {page.input_value('#setRemoteBase')!r}")
        expect(page.is_checked("#setMirrorDeletes") and page.is_checked("#setTray") and page.is_checked("#setAutostart") and not page.is_checked("#setVisible"), "toggle states")
        expect(text("#remotePreview") == "/TeraboxSync/Projects", f"preview: {text('#remotePreview')!r}")
        page.fill("#setRemoteBase", "Backups/My PC/")
        expect(text("#remotePreview") == "/Backups/My PC/Projects", f"preview after edit: {text('#remotePreview')!r}")

        # Human-like pace controls: preset fills the numbers, typing switches to Custom, summary updates.
        expect(page.is_checked("#setPaceBalanced"), "balanced preset selected by default")
        expect(page.input_value("#setUploadGapMin") == "2" and page.input_value("#setBatchSize") == "8", "balanced values loaded")
        expect("one file at a time" in text("#paceSummary") and "2s–6s" in text("#paceSummary") and "every 8 files" in text("#paceSummary"), f"pace summary: {text('#paceSummary')!r}")
        expect(page.input_value("#setLoginWait") == "30" and page.input_value("#setWatchDebounce") == "1.6", "extra numeric settings loaded")

        # Manual session key inside Settings (with inline guide)
        expect(page.locator("#settingsSessionGuide .session-step").count() == 3, f"settings guide steps, got {page.locator('#settingsSessionGuide .session-step').count()}")
        guide = text("#settingsSessionGuide")
        expect("ndus" in guide and "F12" in guide and "terabox.com" in guide, f"settings guide copy: {guide!r}")
        expect(page.locator("#setSessionKey").is_visible() and page.locator("#btnSettingsSessionConnect").is_visible(), "settings session key field + button visible")
        expect("Connected — pasting a new key" in text("#settingsSessionStatus"), f"settings connected hint: {text('#settingsSessionStatus')!r}")
        before_import = len(calls("import_session"))
        page.click("#btnSettingsSessionConnect")
        page.wait_for_timeout(120)
        expect(len(calls("import_session")) == before_import, "empty settings key never calls the API")
        expect(page.locator("#setSessionKeyError").is_visible() and "Paste your Terabox session key" in text("#setSessionKeyError"), f"settings empty key error: {text('#setSessionKeyError')!r}")
        page.fill("#setSessionKey", "ndus=fromsettings; lang=en")
        expect(not page.locator("#setSessionKeyError").is_visible(), "typing clears the settings session key error")
        page.click("#btnSettingsSessionConnect")
        page.wait_for_timeout(200)
        imported = calls("import_session")
        expect(len(imported) == before_import + 1 and imported[-1][1] == "ndus=fromsettings; lang=en", f"settings import_session payload: {imported}")
        expect(page.input_value("#setSessionKey") == "", "settings key field cleared after submit")
        expect(page.locator("#settingsModal").is_visible(), "settings modal stays open after submitting a key")
        expect("Checking your session key with Terabox…" in text("#settingsSessionStatus"), f"settings checking status: {text('#settingsSessionStatus')!r}")
        expect(page.locator("#btnSettingsSessionConnect").is_disabled(), "settings connect button disabled while checking")
        expect("Checking your session key" in text("#toastStack"), "settings submit shows checking toast")
        # Engine settles the check: the next state re-enables the field.
        s_settled = copy.deepcopy(s)
        s_settled["revision"] = 11
        push(s_settled)
        expect(not page.locator("#btnSettingsSessionConnect").is_disabled(), "settings connect button re-enabled once state settles")
        expect("Connected — pasting a new key" in text("#settingsSessionStatus"), f"settings status after settle: {text('#settingsSessionStatus')!r}")
        page.click("label:has(#setPaceGentle)")
        page.wait_for_timeout(100)
        expect(page.is_checked("#setPaceGentle"), "gentle preset selected")
        expect(page.input_value("#setUploadGapMin") == "6" and page.input_value("#setUploadGapMax") == "15" and page.input_value("#setBatchSize") == "5"
               and page.input_value("#setUploadGapMax") != "" and page.input_value("#setStartupDelay") == "45", "gentle preset fills pace fields")
        expect("6s–15s" in text("#paceSummary") and "every 5 files" in text("#paceSummary"), f"gentle summary: {text('#paceSummary')!r}")
        page.fill("#setUploadGapMin", "4")
        page.wait_for_timeout(80)
        expect(page.is_checked("#setPaceCustom"), "editing a number switches to Custom")
        expect("4s–15s" in text("#paceSummary"), f"custom summary: {text('#paceSummary')!r}")
        page.click("label:has(#setPaceBrisk)")
        page.wait_for_timeout(80)
        expect(page.input_value("#setUploadGapMin") == "0.3" and page.input_value("#setBatchSize") == "20", "brisk preset fills pace fields")
        page.click("label:has(#setPaceCustom)")
        expect(page.input_value("#setUploadGapMin") == "0.3", "custom keeps the current numbers")
        page.fill("#setUploadGapMin", "4")

        page.click("label:has(#setMirrorDeletes)")
        page.click("#btnSaveSettings")
        page.wait_for_timeout(300)
        saved = calls("save_settings")
        expect(len(saved) == 1, "save_settings called")
        if saved:
            values = saved[0][1]
            expect(values.get("remote_base") == "/Backups/My PC" and values.get("mirror_deletes") is False and values.get("minimize_to_tray") is True
                   and values.get("start_with_windows") is True and values.get("visible_browser") is False, f"save payload: {values}")
            expect(values.get("pace_preset") == "custom" and values.get("upload_gap_min") == 4 and values.get("upload_gap_max") == 1.2
                   and values.get("batch_size") == 20 and values.get("startup_delay") == 5 and values.get("login_wait_minutes") == 30
                   and values.get("watch_debounce_seconds") == 1.6 and values.get("retry_base_seconds") == 20 and values.get("retry_max_seconds") == 300,
                   f"pace payload: {values}")
        expect(not page.locator("#settingsModal").is_visible(), "settings modal closed after save")
        expect("Destination changed" in text("#toastStack"), f"destination toast: {text('#toastStack')!r}")

        # 12. Escape closes modal, toast event from Python
        page.click("#btnSettings")
        page.wait_for_timeout(200)
        page.keyboard.press("Escape")
        page.wait_for_timeout(150)
        expect(not page.locator("#settingsModal").is_visible(), "Escape closes settings")
        page.evaluate("window.__tsEvent('toast', {kind: 'success', message: 'Connected to Terabox'})")
        page.wait_for_timeout(150)
        expect("Connected to Terabox" in text("#toastStack"), "toast event displayed")

        # 13. Folder missing state
        s = with_folder(revision=11, setup={"has_folder": False, "folder_missing": True, "local_root": "E:\\Gone", "local_name": "Gone", "remote_root": "/TeraboxSync/Gone"},
                        connection={"connected": True, "has_saved_session": True}, logs=s2["logs"])
        push(s)
        expect(text("#heroTitle") == "We can’t find your sync folder", f"folder missing title: {text('#heroTitle')!r}")
        expect("E:\\\\Gone" in text("#heroSub") or "E:\\Gone" in text("#heroSub"), f"missing path in subtitle: {text('#heroSub')!r}")

        # 14. External link buttons + in-app Logs page with CSV export
        s_links = with_folder(revision=11, connection={"connected": True, "has_saved_session": True},
                              stats={"files": 12, "last_sync_at": 1700000600, "last_result": "ok"}, logs=s2["logs"])
        for sel, api_name in (("#btnOpenLocal", "open_local_folder"), ("#btnOpenRemote", "open_remote_folder")):
            push(s_links)
            if page.locator(sel).is_visible():
                page.click(sel)
                page.wait_for_timeout(120)
        expect(len(calls("open_local_folder")) == 1 and len(calls("open_remote_folder")) == 1, "external link buttons called")
        s14 = copy.deepcopy(s)
        s14["revision"] = 11
        s14["logs"] = [
            {"id": 9001, "ts": 1700000000, "level": "info", "message": "Folder check complete."},
            {"id": 9002, "ts": 1700000060, "level": "upload", "message": "Uploaded: photo.png"},
        ]
        push(s14)
        page.click("#tabLogs")
        page.wait_for_timeout(120)
        expect(page.locator("#logsView").is_visible() and not page.locator("#content").is_visible(), "Logs page shown in app")
        expect(page.locator("#logsList .log-row").count() == 2, "Logs page lists activity entries")
        page.evaluate("() => { window.__api_responses.export_logs_csv = rows => ({ok: true, count: rows.length}); }")
        page.click("#btnExportLogsCsv")
        page.wait_for_timeout(120)
        csv_calls = calls("export_logs_csv")
        expect(len(csv_calls) == 1 and len(csv_calls[0][1]) == 2, f"CSV export rows: {csv_calls}")
        expect("Exported" in text("#toastStack"), "CSV export toast shown")
        page.click("#tabSync")
        page.wait_for_timeout(120)
        expect(page.locator("#content").is_visible(), "Sync view restored from Logs")

        # 15. Terabox Files page: browse, create folder, copy and move
        fm_entries = {
            "/": [
                {"name": "TeraboxSync", "path": "/TeraboxSync", "is_dir": True, "size": 0, "mtime": 1700000000},
                {"name": "Archive", "path": "/Archive", "is_dir": True, "size": 0, "mtime": 1700000000},
                {"name": "welcome.txt", "path": "/welcome.txt", "is_dir": False, "size": 128, "mtime": 1700000000},
            ],
            "/TeraboxSync": [
                {"name": "Projects", "path": "/TeraboxSync/Projects", "is_dir": True, "size": 0, "mtime": 1700000000},
                {"name": "notes.md", "path": "/TeraboxSync/notes.md", "is_dir": False, "size": 4096, "mtime": 1700000000},
            ],
        }
        page.evaluate("""entries => {
          window.__api_responses.fm_list = path => ({ ok: true, path, entries: entries[path] || [] });
          window.__api_responses.fm_mkdir = (parent, name) => ({ ok: true, path: parent.replace(/\\/$/, '') + '/' + name });
          window.__api_responses.fm_copy = (paths, dest) => ({ ok: true, path: dest });
          window.__api_responses.fm_move = (paths, dest) => ({ ok: true, path: dest });
          window.__api_responses.open_terabox_path = () => ({ ok: true });
        }""", fm_entries)
        s = with_folder(revision=12, connection={"connected": True, "has_saved_session": True},
                        setup={"has_folder": True, "local_root": "C:\\Users\\Alex\\Documents\\Projects",
                               "local_name": "Projects", "remote_root": "/TeraboxSync/Projects", "remote_base": "/TeraboxSync"})
        push(s)
        page.click("#tabFiles")
        page.wait_for_timeout(200)
        expect(not page.locator("#content").is_visible() and page.locator("#filesView").is_visible(), "Terabox Files view shown")
        expect(page.locator(".view-tab.active").count() == 1 and "Terabox Files" in text("#tabFiles"), "files tab active")
        expect(page.locator("#fmList .fm-row").count() == 0 and "No matching" not in text("#fmState"), "empty folder state for unmocked path")
        page.click("#fmPlaceRoot")
        page.wait_for_timeout(150)
        expect(page.locator("#fmList .fm-row").count() == 3, f"root lists 3 entries, got {page.locator('#fmList .fm-row').count()}")
        expect(page.locator("#fmList .fm-row >> nth=0").get_attribute("data-path") == "/Archive", "folders sorted first")
        expect(page.locator("#fmList .fm-row >> nth=2").get_attribute("data-path") == "/welcome.txt", "files after folders")
        expect(text("#fmFootPath") == "/", "breadcrumb/foot path at root")
        # Cache: switching away and back reuses the recent listing instead of refetching.
        page.click("#fmPlaceBase")
        page.wait_for_timeout(120)
        page.click("#fmPlaceRoot")
        page.wait_for_timeout(120)
        expect(len([c for c in calls("fm_list") if c[1] == "/"]) == 1, "Files tab reuses cached folder listing")
        # Select a row -> copy via destination picker
        page.click("#fmList .fm-row >> nth=1")
        page.wait_for_timeout(100)
        expect(text("#btnFmCopy") == "Copy (1)" and not page.locator("#btnFmCopy").is_disabled(), "copy button reflects selection")
        page.click("#btnFmCopy")
        page.wait_for_timeout(150)
        expect(page.locator("#fmDestModal").is_visible() and text("#fmDestTitle") == "Copy to folder", "destination picker visible")
        expect(page.locator("#btnFmDestChoose").is_disabled(), "copying a folder into itself is disabled")
        page.click("#fmDestList .fm-dest-row >> nth=0")
        page.wait_for_timeout(150)
        expect(text("#fmDestPath") == "/Archive", "destination navigated into folder")
        page.click("#btnFmDestChoose")
        page.wait_for_timeout(200)
        fm_copy = calls("fm_copy")
        expect(len(fm_copy) == 1 and fm_copy[0][1] == ["/TeraboxSync"] and fm_copy[0][2] == "/Archive",
               f"fm_copy payload: {fm_copy}")
        expect(not page.locator("#fmDestModal").is_visible(), "destination picker closed after copy")
        # Row action -> move
        page.click("#fmList .fm-row >> nth=2 >> [data-row-action=move]")
        page.wait_for_timeout(150)
        expect(text("#fmDestTitle") == "Move to folder", "move picker opened from row action")
        expect(page.locator("#btnFmDestChoose").is_disabled(), "same-folder move is disabled")
        page.click("#fmDestList .fm-dest-row >> nth=0")
        page.wait_for_timeout(150)
        page.click("#btnFmDestChoose")
        page.wait_for_timeout(200)
        fm_move = calls("fm_move")
        expect(len(fm_move) == 1 and fm_move[0][1] == ["/welcome.txt"] and fm_move[0][2] == "/Archive",
               f"fm_move payload: {fm_move}")
        # New folder dialog
        page.click("#btnFmNewFolder")
        page.wait_for_timeout(120)
        expect(page.locator("#fmFolderModal").is_visible() and text("#fmFolderParent") == "/", "new folder modal at root")
        page.click("#btnFmFolderCreate")
        page.wait_for_timeout(100)
        expect("Enter a folder name" in text("#fmFolderError"), "empty folder name rejected")
        page.fill("#fmFolderName", "Backups")
        page.click("#btnFmFolderCreate")
        page.wait_for_timeout(200)
        fm_mkdir = calls("fm_mkdir")
        expect(len(fm_mkdir) == 1 and fm_mkdir[0][1] == "/" and fm_mkdir[0][2] == "Backups", f"fm_mkdir payload: {fm_mkdir}")
        expect(not page.locator("#fmFolderModal").is_visible(), "folder modal closed after create")
        page.keyboard.press("Escape")
        page.wait_for_timeout(100)
        page.click("#tabSync")
        page.wait_for_timeout(150)
        expect(page.locator("#content").is_visible() and not page.locator("#filesView").is_visible(), "sync view restored")

        # 16. Copy activity and errors (redacted), including the toast copy button
        page.evaluate("""() => {
          window.__clipboard = '';
          Object.defineProperty(navigator, 'clipboard', {
            configurable: true,
            value: { writeText: t => { window.__clipboard = t; return Promise.resolve(); } }
          });
          window.__api_responses.copy_text = t => { window.__clipboard = t; return { ok: true }; };
        }""")
        log_id = int(time.time() * 1000) + 10000
        leaky = with_folder(
            revision=13,
            connection={"connected": True, "has_saved_session": True},
            stats={"last_result": "attention", "last_error": "Failed with ndus=LEAK_ME_TOKEN"},
            logs=[
                {"id": log_id + 1, "ts": 1700000000, "level": "info", "message": "Folder selected. ndus=SECRET_NDUS_123"},
                {"id": log_id + 2, "ts": 1700000010, "level": "warn", "message": "Cookie: ndus=SECRET_NDUS_123; csrftoken=TOP_SECRET_CSRF"},
                {"id": log_id + 3, "ts": 1700000020, "level": "error", "message": "Request failed: - 'cookie: ndus=ANOTHER_SECRET'"},
            ],
        )
        page.evaluate("window.__api_responses.get_state = s => s", leaky)
        push(leaky)
        expect(page.locator("#btnCopyErrors").is_visible(), "Copy errors button appears when errors exist")
        page.click("#btnCopyErrors")
        page.wait_for_timeout(150)
        copied = page.evaluate("window.__clipboard")
        expect("Copied error details" in text("#toastStack"), "copy-errors toast shown")
        expect("cookie: <redacted>" in copied and "ndus=<redacted>" in copied, f"error copy redacts cookie lines: {copied!r}")
        expect("SECRET_NDUS_123" not in copied and "TOP_SECRET_CSRF" not in copied and "ANOTHER_SECRET" not in copied and "LEAK_ME_TOKEN" not in copied,
               f"no raw secrets in copied errors: {copied!r}")
        expect("Status: Failed with ndus=<redacted>" in copied, f"last_error included and redacted: {copied!r}")

        page.click("#btnCopyLog")
        page.wait_for_timeout(150)
        activity = page.evaluate("window.__clipboard")
        expect("Folder selected." in activity and "Request failed" in activity, f"activity copy contains log entries: {activity!r}")
        expect("SECRET_NDUS_123" not in activity and "TOP_SECRET_CSRF" not in activity and "ANOTHER_SECRET" not in activity,
               f"activity copy redacts secrets: {activity!r}")

        # Toast copy affordance for an error toast.
        page.evaluate("""() => {
          window.__clipboard = '';
          window.__api_responses.export_logs_csv = () => ({ ok: false, error: 'Could not export CSV: Cookie: ndus=TOAST_SECRET' });
          return undefined;
        }""")
        page.click("#tabLogs")
        page.wait_for_timeout(120)
        page.click("#btnExportLogsCsv")
        page.wait_for_timeout(150)
        expect(page.locator(".toast.error .t-copy").count() >= 1, "error toast has a Copy button")
        page.locator(".toast.error .t-copy").first.click()
        page.wait_for_timeout(150)
        toast_copied = page.evaluate("window.__clipboard")
        expect("TOAST_SECRET" not in toast_copied and "cookie: <redacted>" in toast_copied,
               f"toast copy uses redacted text: {toast_copied!r}")
        page.click("#tabSync")
        page.wait_for_timeout(120)

        # Python bridge fallback when browser clipboard API is unavailable.
        page.evaluate("""() => {
          window.__clipboard = '';
          Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined });
          document.execCommand = () => false;
        }""")
        before_fallback = len(calls("copy_text"))
        page.click("#btnCopyLog")
        page.wait_for_timeout(150)
        fallback = calls("copy_text")
        expect(len(fallback) == before_fallback + 1 and "ndus=<redacted>" in fallback[-1][1] and "SECRET_NDUS_123" not in fallback[-1][1],
               f"copy_text bridge receives redacted activity: {fallback}")

        # 17. Full file-system behavior in Terabox Files
        s = with_folder(revision=14, connection={"connected": True, "has_saved_session": True},
                        stats={"last_result": "ok", "last_error": ""}, logs=[])
        page.evaluate("window.__api_responses.get_state = s => s", s)
        push(s)
        page.evaluate("""() => {
          window.__api_responses.fm_rename = (path, name) => ({ ok: true, path });
          window.__api_responses.fm_delete = paths => ({ ok: true });
        }""")
        page.click("#tabFiles")
        page.wait_for_timeout(200)
        page.click("#fmPlaceRoot")
        page.wait_for_timeout(150)
        expect(page.locator("#btnFmUp").is_disabled() and page.locator("#btnFmForward").is_disabled(),
               "Up and Forward disabled at root")

        # Double-click opens a folder; Back / Forward / Up navigate history.
        page.locator("#fmList .fm-row").nth(0).dblclick()
        page.wait_for_timeout(150)
        expect(text("#fmFootPath") == "/Archive", f"double-click opens folder: {text('#fmFootPath')!r}")
        expect(not page.locator("#btnFmBack").is_disabled() and text("#fmSummary") == "0 folders · 0 files", "history and empty folder shown")
        page.click("#btnFmBack")
        page.wait_for_timeout(150)
        expect(text("#fmFootPath") == "/" and page.locator("#fmList .fm-row").count() == 3, "Back returns to root")
        expect(not page.locator("#btnFmForward").is_disabled(), "Forward enabled after Back")
        page.click("#btnFmForward")
        page.wait_for_timeout(150)
        expect(text("#fmFootPath") == "/Archive", "Forward goes into folder again")
        page.click("#btnFmUp")
        page.wait_for_timeout(150)
        expect(text("#fmFootPath") == "/", "Up goes to parent folder")

        # Multi-select via Ctrl and Shift, Ctrl+A, and Copy/Paste with Ctrl+C / Ctrl+V.
        page.locator("#fmList .fm-row").nth(0).click()
        page.locator("#fmList .fm-row").nth(2).click(modifiers=["Control"])
        page.wait_for_timeout(100)
        expect(text("#btnFmCopy") == "Copy (2)" and text("#btnFmCut") == "Cut (2)", f"Ctrl multi-select: {text('#btnFmCopy')!r}")
        page.locator("#fmList .fm-row").nth(1).click(modifiers=["Shift"])
        page.wait_for_timeout(100)
        expect(text("#btnFmDelete") == "Delete (2)", f"Shift range selection: {text('#btnFmDelete')!r}")
        page.keyboard.press("Control+a")
        page.wait_for_timeout(100)
        expect(text("#btnFmCopy") == "Copy (3)", f"Ctrl+A selects all: {text('#btnFmCopy')!r}")

        page.locator("#fmList .fm-row").nth(1).click()
        page.keyboard.press("Control+c")
        page.wait_for_timeout(100)
        expect(text("#btnFmPaste") == "Paste (1)" and "Copied 1 item" in text("#fmSummary"), "Ctrl+C fills clipboard")
        page.locator("#fmList .fm-row").nth(0).dblclick()
        page.wait_for_timeout(150)
        page.keyboard.press("Control+v")
        page.wait_for_timeout(200)
        fm_copy2 = calls("fm_copy")
        expect(len(fm_copy2) == 2 and fm_copy2[-1][1] == ["/TeraboxSync"] and fm_copy2[-1][2] == "/Archive",
               f"Ctrl+V copies into current folder: {fm_copy2}")

        # Cut + Paste moves the item and clears the clipboard.
        page.click("#btnFmBack")
        page.wait_for_timeout(150)
        page.locator("#fmList .fm-row").nth(2).click()
        page.keyboard.press("Control+x")
        page.wait_for_timeout(100)
        expect(text("#btnFmCut") == "Cut (1)" and "Cut 1 item" in text("#fmSummary"), f"Ctrl+X marks clipboard as cut: {text('#fmSummary')!r}")
        page.locator("#fmList .fm-row").nth(0).dblclick()
        page.wait_for_timeout(150)
        page.keyboard.press("Control+v")
        page.wait_for_timeout(200)
        fm_move2 = calls("fm_move")
        expect(len(fm_move2) == 2 and fm_move2[-1][1] == ["/welcome.txt"] and fm_move2[-1][2] == "/Archive",
               f"Ctrl+V after cut moves item: {fm_move2}")
        expect(text("#btnFmPaste") == "Paste" and page.locator("#btnFmPaste").is_disabled(), "cut clipboard cleared after paste")

        # Rename via row action, then Delete via keyboard.
        page.click("#btnFmBack")
        page.wait_for_timeout(150)
        page.locator("#fmList .fm-row").nth(0).click()
        page.wait_for_timeout(100)
        expect(text("#btnFmRename") == "Rename" and not page.locator("#btnFmRename").is_disabled(), "Rename enabled for one selection")
        page.click("#btnFmRename")
        page.wait_for_timeout(120)
        expect(page.locator("#fmRenameModal").is_visible() and text("#fmRenameSub") == "In /", "rename modal shows parent")
        expect(page.input_value("#fmRenameInput") == "Archive", "rename input prefilled")
        page.fill("#fmRenameInput", "Vault")
        page.click("#btnFmRenameConfirm")
        page.wait_for_timeout(200)
        fm_rename = calls("fm_rename")
        expect(len(fm_rename) == 1 and fm_rename[0][1] == "/Archive" and fm_rename[0][2] == "Vault", f"fm_rename payload: {fm_rename}")
        expect(not page.locator("#fmRenameModal").is_visible(), "rename modal closed")

        page.locator("#fmList .fm-row").nth(2).click()
        page.keyboard.press("Delete")
        page.wait_for_timeout(120)
        expect(page.locator("#fmDeleteModal").is_visible() and "/welcome.txt" in text("#fmDeleteList"), "Delete key opens confirmation")
        page.click("#btnFmDeleteCancel")
        page.wait_for_timeout(100)
        expect(not page.locator("#fmDeleteModal").is_visible(), "delete modal cancels cleanly")
        page.keyboard.press("Delete")
        page.wait_for_timeout(120)
        page.click("#btnFmDeleteConfirm")
        page.wait_for_timeout(200)
        fm_delete = calls("fm_delete")
        expect(len(fm_delete) == 1 and fm_delete[0][1] == ["/welcome.txt"], f"fm_delete payload: {fm_delete}")
        expect(not page.locator("#fmDeleteModal").is_visible(), "delete modal closed")
        page.click("#tabSync")
        page.wait_for_timeout(120)

        for c in console:
            problems.append("console: " + c)
        browser.close()

    if problems:
        print("UI BRIDGE TEST FAILURES:")
        for pr in problems:
            print(" -", pr)
        return 1
    print("PASS  ui_bridge_test")
    return 0


if __name__ == "__main__":
    sys.exit(main())
