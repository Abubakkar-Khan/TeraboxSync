# Terabox Sync

A lightweight Windows tray app that mirrors a folder on your PC to your
[Terabox](https://www.terabox.com/main?category=all) account, keeping the exact
folder structure. It runs quietly in the background, uses your own signed-in
Terabox web session (no passwords stored, no manual login every run), uploads
one file at a time with human-like pacing, and comes with a warm, paper-textured
dashboard (PHI design language: ink, warm paper, one signal red).

![Terabox Sync dashboard](docs/screenshot.png)

## What it does

- **One-way mirror (PC → Terabox)** into `/TeraboxSync/<your folder name>`.
- **Preserves nested folders** – empty folders are created too.
- **New files** are uploaded automatically (typically within ~2 seconds of being saved).
- **Edited files** replace their Terabox copy; a file that was only *touched*
  (same bytes, new timestamp) is not re-uploaded.
- **Deleted files/folders** are removed from Terabox as well (they go to
  Terabox's recycle bin). This can be turned off in Settings.
- **Safe by design** – it only deletes items *it previously uploaded itself*.
  Unrelated files that happen to live in the same Terabox folder are left alone.
- **Self-healing** – on startup and on *Sync Now* it verifies the remote side
  and re-uploads anything missing or changed there.
- **Resumable** – sync bookkeeping is stored in SQLite, so interruptions,
  failures and restarts pick up where they left off. Failed uploads retry
  automatically with backoff.
- **Session handling** – if the Terabox login truly expires, syncing pauses and
  the app asks you to reconnect with one click. Temporary network problems
  (offline, DNS, timeouts) are *not* treated as a logged-out session: your
  sign-in is kept and the app retries automatically. A local copy of the `ndus`
  cookie is kept in `%LOCALAPPDATA%\TeraboxSync\session_key.json` so a damaged
  browser profile can be restored without signing in again.
- **Sign in normally, at your own pace** – *Connect Terabox* opens an ordinary
  Chrome window (no automation flags), so Google, email or phone sign-in works
  just like your everyday browser. The app waits for you to finish (30 minutes
  by default) and only watches for the session; it never rushes the page.
  Fresh Chrome profiles need a fix for a Windows certificate-check quirk
  (`ChromeRootStoreUsed` is disabled) that otherwise leaves Terabox's login
  scripts half-loaded with the page stuck on a loading spinner.
- **Last-resort session key** – if the sign-in window still can't complete
  (blocked popup, Google refusing the browser, etc.), click **Use a session
  key** (or use the field with its step-by-step guide in **Settings → Manual
  session key**), paste the `ndus` cookie value from a browser where
  terabox.com is already signed in, and the app adopts that session. The key
  is verified with Terabox before it is accepted and is stored only in the
  app's private browser profile.
- **Human-like pace** – files are uploaded strictly one at a time with random
  waits in between, plus small pauses before folders/deletes and a longer
  breather after each batch. Three presets (Gentle, Balanced, Brisk) or custom
  numbers are available in Settings; zero waits are possible if you prefer
  maximum speed.
- **Terabox Files page** – switch from **Sync** to **Terabox Files** in the top
  bar for a full file-system view of your Terabox drive: double-click or press
  Enter to open folders, Back/Forward/Up navigation, multi-select with Ctrl/Shift
  or Ctrl+A, Copy / Cut / Paste (Ctrl+C / Ctrl+X / Ctrl+V), Rename (F2) and
  Delete (Del), plus a folder filter and new-folder creation. Interactive
  requests are serialized on the sync worker so browsing stays responsive
  without colliding with uploads.
- **Copyable errors and activity** – use **Copy errors** in the attention banner
  or **Copy activity** above the Activity list (and the **Copy** button on error
  toasts) to paste redacted diagnostics into a message. Cookies, `ndus` values
  and tokens are always stripped before anything reaches the clipboard or log.
- **Tray app** – closing the window keeps it running in the system tray
  (Open / Pause-Resume / Sync now / Quit). Start with Windows is a toggle.

## Quick start (installed app)

1. Start **Terabox Sync** from the Desktop / Start Menu shortcut (or
   `%LOCALAPPDATA%\Programs\TeraboxSync\TeraboxSync.exe`).
2. Click **Choose folder** and pick the folder you want to mirror.
3. Click **Connect Terabox**. A normal Chrome window opens on terabox.com —
   sign in there (Google, email or phone; complete any captcha if asked). Take
   your time: the window waits for you. The app notices the moment you are
   signed in, closes that window, and reuses the session.
4. Done. The first sync starts after a short settling delay (20 seconds by
   default — press **Sync Now** to skip it); afterwards changes are uploaded as
   they happen, one file at a time. The browser used for syncing runs hidden in
   the background.

### If the sign-in window gets stuck

Normally the Chrome window loads terabox.com fully and you sign in as usual.
If it ever hangs half-loaded or Google/email sign-in refuses to finish, use the
manual fallback:

1. Open **terabox.com** in your everyday browser and sign in there.
2. Press **F12** → **Application** → **Cookies** → `https://www.terabox.com`
   (Chrome) or **Storage** → **Cookies** (Firefox/Edge).
3. Copy the value of the cookie named **`ndus`**.
4. In Terabox Sync click **Use a session key** on the account card — or open
   **Settings → Manual session key**, where the same steps and the field are
   built in. Paste the value (or the whole `Cookie` header / a JSON cookie
   export) and press **Connect with key**. The app checks it with Terabox and
   starts syncing right away. The Settings dialog stays open and shows a live
   status line (*Checking…*, *Connected*, or why a key was rejected).

Treat the `ndus` value like a password: anyone who has it can open your Terabox
account. To revoke it, sign out of Terabox in that browser or use **Sign out**
in the app.

Your Terabox mirror is at **https://www.terabox.com/main?category=all** under
`TeraboxSync / <your folder name>` (the *Open* button on the Terabox row jumps
straight to it).

## Settings

### Sync behavior

| Setting | Default | Meaning |
| --- | --- | --- |
| Terabox destination | `/TeraboxSync` | Base folder on Terabox. The mirror lives at `<destination>/<folder name>`. Changing it uploads the folder to the new place from scratch; the old copy is left untouched. |
| Mirror deletions | On | Delete the Terabox item when you delete it locally (recoverable from Terabox's recycle bin). When off, local deletions leave the Terabox copy alone. |
| Minimize to system tray | On | Closing the window hides it to the tray and syncing continues. Turn off if you prefer Close to quit. |
| Start with Windows | Off | Launches quietly in the tray when you sign in to Windows (per-user `HKCU\...\Run` entry). |
| Show the browser window | Off | Compatibility mode: keeps the Chrome window visible while syncing, in case Terabox ever blocks hidden uploads. |

### Human-like pace

Uploads always run **one file at a time**. The pace controls add natural,
randomized pauses so the traffic looks like a person using the web app rather
than a bot. Slower is fine — every file still arrives the same way. Pick a
preset (it fills the numbers below, which you can still fine-tune; editing any
number switches the preset to *Custom*):

| Preset | Pause between files | Pause before each action | Batch size | Breather after a batch | Wait after launch |
| --- | --- | --- | --- | --- | --- |
| **Gentle** | 6–15 s | 1.5–4 s | 5 files | 90–240 s | 45 s |
| **Balanced** (default) | 2–6 s | 0.6–1.8 s | 8 files | 45–120 s | 20 s |
| **Brisk** | 0.3–1.2 s | 0.15–0.5 s | 20 files | 15–40 s | 5 s |

| Setting | Meaning |
| --- | --- |
| Pause between files | Random wait before each upload starts. |
| Pause before each action | Short random wait before creating a folder, deleting, or replacing a file. |
| Take a breather after | Number of uploads per batch; a longer rest follows each full batch. `0` turns batch breaks off. |
| Length of the breather | Random length of that longer rest. |
| Wait after launch | Delay before the first automatic sync after the app starts, so the PC can settle. **Sync Now** skips this wait. |
| Pace summary | A plain-English line at the bottom of the pace card describing the current numbers. |

Pausing or quitting interrupts any wait immediately, and the remaining work
continues on resume.

### Watching, retries & sign-in

| Setting | Default | Meaning |
| --- | --- | --- |
| Detect changes after | 1.6 s | How long a file must stay unchanged before the watcher uploads it. |
| Retry after an error | 20 s | First wait before retrying a failed pass/upload; doubles on each further failure. |
| Longest retry wait | 300 s | Upper limit for that back-off. |
| Chrome sign-in wait | 30 min | How long the normal Chrome sign-in window waits for you before giving up. |

All of these are stored in `%LOCALAPPDATA%\TeraboxSync\config.json`; numbers are
clamped to sensible bounds and a maximum is never saved below its minimum.

## Good to know

- **Local → remote only.** Files added or changed directly on terabox.com are
  not downloaded back to your PC. Remote deletions/edits of already-synced files
  are repaired on the next verified pass (*Sync Now* or app start).
- **Replacing a file** means: remove the old Terabox copy, then upload the new
  one. If an upload is interrupted, the file stays on your PC and is retried
  automatically.
- **Ignored items:** `Thumbs.db`, `desktop.ini`, `.DS_Store`, Office lock files
  (`~$…`), `$RECYCLE.BIN`, `System Volume Information`, symlinks and junctions.
  Files still being written are picked up a moment later.
- **Empty files and large files** are handled by Terabox's own web uploader.
- **Requirements:** Windows 10/11 with the Microsoft Edge WebView2 Runtime
  (pre-installed on current Windows) and Google Chrome or Microsoft Edge.
- **Where things are stored:** `%LOCALAPPDATA%\TeraboxSync\`
  - `config.json` – your settings
  - `state.db` – sync bookkeeping (SQLite)
  - `browser_profile\` – the dedicated Chrome profile that holds the Terabox
    session (created by the app; your normal Chrome profile is never touched)
  - `logs\app.log` – diagnostic log (the *Open logs* link in the footer)
  - Set `TERABOX_SYNC_DATA` to use a different data folder.

## Run from source

```powershell
# Python 3.10+ on Windows
pip install -r requirements.txt
python run.py            # or pythonw run.pyw to run without a console
```

`run.py` accepts `--minimized` (start hidden in the tray when a folder is
already configured) and `--debug` (verbose logging + webview debug output).

## Build the executable

```powershell
pip install pyinstaller
pyinstaller --noconfirm --clean TeraboxSync.spec
# → dist\TeraboxSync.exe  (single windowed executable; ~60–90 MB)
```

The bundled Playwright driver is included so the app drives your installed
Chrome/Edge; no browser is bundled. `assets/app.ico` (generated with
`python tools/make_icon.py`) is embedded as the exe icon.

## Development

```
terabox_sync/
  app.py          Desktop shell: pywebview window, JS bridge API, tray, single-instance, autostart, logging
  backend.py      Adapter that exposes TeraboxClient through the engine's RemoteBackend interface
  config.py       Persisted settings (config.json)
  engine.py       Sync engine: folder watcher, reconcile planner, deletes/folders/uploads, retries, events
  paths.py        App-data / resource paths
  state.py        SQLite sync bookkeeping
  terabox.py      Terabox client: persistent Chrome profile, login, list/mkdir/delete APIs, real-web-uploader uploads
  tray.py         System tray icon + menu (pystray)
  web/            Dashboard UI (index.html, style.css, app.js, fonts.css – vanilla HTML/CSS/JS, fonts embedded for file:// previews)
tests/
  mock_sync_test.py   Engine tests against an in-memory fake Terabox (17 scenarios, incl. pace presets/bounds, pacing gaps/breaks/pause, login wait, session-key sign-in, offline retention and redaction)
  filemanager_test.py Request-shape tests for Terabox copy/move/rename API calls
  session_test.py     Session backup, restore and offline key-import retention tests
  ui_bridge_test.py   Real UI driven against a mocked pywebview bridge (headless Chrome)
  screenshot_ui.py    Renders UI states in demo mode to inspect/ui_<mode>.png
  app_smoke_test.py   Starts the real desktop window, checks the rendered UI, close-to-tray and clean quit
```

Tests:

```powershell
python tests/mock_sync_test.py
python tests/filemanager_test.py
python tests/session_test.py
python tests/ui_bridge_test.py
python tests/app_smoke_test.py
python tests/screenshot_ui.py          # optional: UI lock-screen previews (?demo=...)
```

The UI files can be previewed in any browser with `index.html?demo=insync`
(other modes: `onboarding`, `connect`, `login`, `paused`, `syncing`,
`attention`, `settings`, `reconnect`).

### How it works

- **Session:** a dedicated persistent Chrome profile (owned by the app) keeps
  the Terabox login between runs. Interactive sign-in launches the installed
  Chrome (or Edge) directly — a plain browser window with a local DevTools port,
  no Playwright automation switches — and attaches over CDP only to notice when
  the Terabox session goes live. Afterwards the same profile is driven headless
  by Playwright. Session checks distinguish a genuine auth expiry from a
  network failure, so offline periods keep the cookies intact and retry
  automatically; a local-only `session_key.json` backup can restore the `ndus`
  cookie if the profile is ever cleared. The manual session key path writes the
  pasted cookies into that same profile and verifies them through the same page
  bootstrap token check, restoring the previous cookies if verification fails
  for a network reason.
- **Pacing:** every remote action passes through an interruptible pacer: a
  random gap before each upload, a short gap before folder creation, deletes and
  replacements, and a longer random break after each batch. Waits are sliced
  into ~0.1 s steps so Pause / Quit react at once.
- **Metadata:** folder listing, folder creation and deletion use Terabox's own
  authenticated web API calls through Playwright's request context (sharing
  the browser cookies); delete tasks are polled until Terabox confirms them.
- **Uploads:** files are handed to Terabox's real web uploader — the page is
  opened in the destination folder and the file is fed to its upload input, so
  Terabox itself handles pre-create, chunking and commit. Completion is
  confirmed by polling the folder listing for name + size.
- **Sync pass:** scan local folder → compare with SQLite state and (when
  verifying) the remote listing → delete removed items → create folders →
  replace changed files and upload new ones → save state. A pass that changes
  nothing only reads the local folder.
- **Watcher:** `watchdog` notices local changes; a pass starts after ~1.6 s of
  quiet (or after ~25 s of continuous activity).

### Notes on Terabox's web interface

The Terabox API endpoints used here were derived from the current web frontend
and are exercised through the real signed-in page rather than a third-party
service. If Terabox changes its endpoints or upload control, error details
appear in the Activity list and in `logs\app.log`. *Show the browser window* in
Settings is the first thing to try if uploads are blocked in hidden mode.
