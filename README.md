# Terabox Sync

Terabox Sync is a small Windows app. It keeps one folder on your PC mirrored to
your [Terabox](https://www.terabox.com/main?category=all) account. It copies the
same files and the same folder tree. It runs quietly in the system tray, uses
your own signed-in Chrome session, and uploads one file at a time at a calm,
human-like pace.

![Terabox Sync dashboard](docs/screenshot.png)

## Contents

- [What it does](#what-it-does)
- [System overview](#system-overview)
- [How the parts fit together (class diagram)](#how-the-parts-fit-together-class-diagram)
- [How it checks and syncs](#how-it-checks-and-syncs)
  - [How it checks your session](#how-it-checks-your-session)
  - [How a sync pass works](#how-a-sync-pass-works)
  - [How it checks that an upload finished](#how-it-checks-that-an-upload-finished)
  - [How downloads work](#how-downloads-work)
  - [How sign-in works](#how-sign-in-works)
  - [Sign-in flow (sequence diagram)](#sign-in-flow-sequence-diagram)
  - [Sync flow (sequence diagram)](#sync-flow-sequence-diagram)
- [App states (state diagram)](#app-states-state-diagram)
- [Quick start](#quick-start)
- [If sign-in gets stuck](#if-sign-in-gets-stuck)
- [The three pages in the app](#the-three-pages-in-the-app)
- [Settings](#settings)
- [Good to know](#good-to-know)
- [Where things are stored](#where-things-are-stored)
- [Build and run from source](#build-and-run-from-source)
- [Code map](#code-map)
- [Tests](#tests)
- [Notes on Terabox's web interface](#notes-on-teraboxs-web-interface)

## What it does

- **One-way mirror, PC to Terabox.** Your folder appears at
  `/TeraboxSync/<folder name>` on Terabox.
- **Same folder tree.** Nested folders are created, including empty folders.
- **New files go up on their own.** Usually within a few seconds of saving a file.
- **Edited files replace the old copy.** A file that was only *touched* (same
  bytes, new time) is not uploaded again.
- **Moves are understood.** Move or rename a file on your PC and the app moves
  the matching file on Terabox instead of uploading it all over again. It matches
  the file by size and a content fingerprint (SHA-256), and only moves when there
  is one clear match.
- **Deleted files can be mirrored too.** When *Mirror deletions* is on, deleting
  a file on your PC removes it on Terabox (it goes to the Terabox recycle bin).
  Turn it **off** in Settings if you want local deletions to leave your Terabox
  copy untouched, so you can download it later from the **Terabox Files** tab.
- **Skip files you don't want.** Add patterns such as `*.tmp`, `node_modules`, or
  `logs/` in Settings, or put them in a `.teraboxignore` file in your sync folder.
- **Download anything back.** Select a file in the **Terabox Files** tab and click
  **Download** to save it to your Downloads folder.
- **It only deletes what it uploaded.** Files you put in the same Terabox folder
  yourself are left alone.
- **It heals drift.** On start and on *Sync Now*, it compares your PC, its own
  bookkeeping, and Terabox. Missing or changed files are fixed.
- **It remembers where it stopped.** Bookkeeping lives in SQLite. A crash,
  failed upload, or restart picks up where it left off. Failed items retry with
  a growing wait.
- **It keeps your login safe.** A private Chrome profile holds your session. No
  password is stored. A temporary network outage does *not* sign you out.
- **It signs in like a normal browser.** *Connect Terabox* opens ordinary Chrome
  (or Edge), so Google, email, or phone sign-in works as usual. Popup blocking
  and the Windows certificate quirk that caused a blank Google sign-in window
  are turned off in that window.
- **It has a last-resort session key option.** If browser sign-in is blocked,
  paste your `ndus` cookie in **Use a session key** or in **Settings**. The app
  checks the key with Terabox before accepting it.
- **It moves at a human pace.** One upload at a time, small random gaps, a
  short pause before actions, and a longer break after each batch. Three presets
  (Gentle, Balanced, Brisk) or your own numbers are in Settings.
- **It has a real Terabox Files page.** Browse, open folders, go Back/Forward/Up,
  select many items, Copy/Cut/Paste, Rename, Delete, filter, and make folders.
  Folder listings are cached briefly so going back and forth feels instant.
- **It has an in-app Logs page.** Read activity in a table and click **Export
  CSV** to save a redacted copy to Downloads. No more opening a log file from
  the bottom of the page.
- **It hides secrets.** Cookies, `ndus` values, and tokens are removed from
  copied errors, copied activity, CSV exports, and the diagnostic log.

## System overview

This is the system view: the Windows app, the local data it owns, and the
Terabox web service it talks to.

```mermaid
flowchart LR
  subgraph PC["Your Windows PC"]
    UI["Dashboard UI<br/>HTML CSS JS in WebView2"]
    API["Python JS bridge<br/>app.py"]
    ENG["Sync engine<br/>engine.py + watchdog"]
    STATE["Bookkeeping<br/>SQLite state.db"]
    CFG["Settings<br/>config.json"]
    TB["Terabox client<br/>terabox.py + Playwright"]
    PROF["Private Chrome profile<br/>and session_key.json"]
    TRAY["System tray<br/>tray.py"]
    UI <-->|"state events and API calls"| API
    API <--> ENG
    API <--> TRAY
    ENG <--> STATE
    ENG <--> CFG
    ENG <--> TB
    TB <--> PROF
  end
  subgraph WEB["Internet"]
    GOOGLE["Google or Terabox login"]
    TERABOX["terabox.com<br/>web API and uploader"]
  end
  PROF <-->|"sign in once"| GOOGLE
  TB <-->|"list create copy move delete upload download"| TERABOX
```

The flow in plain words:

1. You pick a local folder and sign in once.
2. A file watcher notices changes on your PC.
3. The sync engine compares your PC with its SQLite bookkeeping and with
   Terabox.
4. The Terabox client drives a private Chrome browser to list folders, create
   folders, copy, move, rename, and delete items, hand files to Terabox's own
   upload page, and fetch download links when you ask for a file.
5. The dashboard gets state updates and shows the live progress, the file
   browser, and the activity log.

## How the parts fit together (class diagram)

```mermaid
classDiagram
  class App {
    +config: Config
    +state: SyncState
    +engine: SyncEngine
    +window: WebView
    +tray: TrayController
    +show_window()
    +quit()
  }
  class Api {
    +ui_ready() dict
    +get_state() dict
    +choose_folder() dict
    +connect_terabox() dict
    +import_session(text) dict
    +sync_now() dict
    +pause_sync() dict
    +resume_sync() dict
    +save_settings(values) dict
    +export_logs_csv(rows) dict
    +fm_list(path) dict
    +fm_copy(paths, dest) dict
    +fm_move(paths, dest) dict
    +fm_rename(path, name) dict
    +fm_delete(paths) dict
    +fm_download(path) dict
    +copy_text(text) dict
  }
  class SyncEngine {
    +start()
    +request_sync_now()
    +request_pause()
    +request_resume()
    +request_connect()
    +request_import_session(text)
    +fm_download(path) dict
    +snapshot() dict
    -run_pass()
    -handle_fm_command()
    -throttled_emit()
  }
  class TeraboxBackend {
    +list_dir(path)
    +mkdir(path)
    +delete(paths)
    +copy_paths(paths, dest)
    +move_paths(paths, dest)
    +rename_path(path, name)
    +upload(local, remote)
    +download_file(path, dest_dir)
    +check_session()
  }
  class TeraboxClient {
    +profile_dir: Path
    +login_interactive(cancel, timeout)
    +import_session_key(text)
    +check_session()
    +list_dir(path)
    +filemanager(op, paths)
    +upload_file(local, remote)
    +get_download_url(path)
    +download_file(path, dest_dir)
    +_save_session_backup()
    +_restore_session_backup()
  }
  class SyncState {
    +upsert_file(path, meta)
    +remove_file(path)
    +pending()
    +folder_map()
  }
  class Config {
    +load()
    +update(values)
    +normalize_remote_base()
  }
  class TrayController {
    +start()
    +refresh()
    +stop()
  }
  class Dashboard {
    +renderHero()
    +renderFolder()
    +renderAccount()
    +renderLogsPage()
    +FileManager.load(path)
  }

  App *-- Api
  App *-- TrayController
  App --> SyncEngine
  App --> Config
  App --> SyncState
  SyncEngine --> TeraboxBackend
  SyncEngine --> SyncState
  SyncEngine --> Config
  TeraboxBackend --> TeraboxClient
  Dashboard <..> Api : "pywebview bridge"
```

## How it checks and syncs

### How it checks your session

The app keeps its sign-in in a private Chrome profile. It checks that sign-in
in three steps, so a bad internet connection is never mistaken for being logged
out:

1. **Quick page check.** It opens the Terabox main page in the private profile
   and checks for the page's `bdstoken` and the `ndus` cookie. If both are
   there, the session is good.
2. **API check.** It calls a small Terabox API endpoint with that token.
   - A valid answer means the session works.
   - An auth error (Terabox code `-6` or a redirect to login) means the login
     really expired. Syncing pauses and asks you to reconnect.
   - A DNS, timeout, or network error is marked as **offline**. The browser
     profile is *not* closed and cookies are *not* cleared. Sync retries on its
     own when the connection returns.
3. **Backup restore.** On each browser launch, cookies with `ndus` are copied
   to `%LOCALAPPDATA%\TeraboxSync\session_key.json` (local only). If the profile
   ever loses its cookies but the backup still has them, the app restores the
   backup and checks again. Network errors never trigger a restore.

If you paste a session key manually, the app writes those cookies into the
profile, runs the same check, and puts the old cookies back if the check fails
for a network reason.

### How a sync pass works

A pass runs on one worker thread so it cannot collide with itself. File-manager
actions (copy, move, rename, delete) use the same worker and pause the pass at
safe points.

1. **Scan.** Walk your chosen folder. Skip system junk such as `Thumbs.db`,
   `desktop.ini`, `.DS_Store`, `~$…` lock files, `$RECYCLE.BIN`, symlinks,
   junctions, and anything matching your ignore patterns or `.teraboxignore`.
2. **Compare.** Use the SQLite bookkeeping to see what was uploaded before.
   On a verify pass (*Sync Now* or app start), also read the Terabox folder
   listing. Compare file size and modification time so a touch-only change is
   ignored.
3. **Detect moves, then delete removed items.** If one file disappeared locally
   and exactly one new file has the same size and SHA-256 content hash, the app
   moves the Terabox file and updates SQLite — no re-upload, no delete. Other
   missing items are deleted only if *Mirror deletions* is on, and only items
   the app uploaded itself.
4. **Create folders** that do not exist yet on Terabox, top-down.
5. **Upload** new and changed files, one at a time, through the pacer.
6. **Save bookkeeping** after each success. Emit UI state updates in a throttled
   way so the dashboard stays smooth.

The file watcher starts a pass after the local folder has been quiet for about
1.6 seconds (or after about 25 seconds of non-stop changes).

### How it checks that an upload finished

Terabox's own web upload page does the real upload (pre-create, chunks, and
commit). After the page reports success, the app polls the destination folder
listing for the file name and size. Only when both match does it mark the file
as synced in SQLite. If the check fails, the file stays pending and is retried.

### How downloads work

Downloads are on demand from the **Terabox Files** tab — the app never pulls
random Terabox files down to your PC on its own.

1. Select one file and click **Download**. Folders cannot be downloaded as a
   whole from this button.
2. The engine looks up the file in its Terabox folder to get its `fs_id`.
3. It asks Terabox for a temporary download link (`/api/filemetas` or
   `/api/download`) using the signed-in session.
4. It fetches the file with that same session and saves it to your **Downloads**
   folder. If a file with the same name is already there, it adds `(2)`, `(3)`,
   and so on instead of overwriting it.
5. Cookies and tokens are never written into the saved file or the log.

This is also how you get back a local file you deleted after turning
**Mirror deletions** off: the Terabox copy stays there until you download it.

### How sign-in works

*Connect Terabox* starts the installed Chrome or Edge as a normal visible
browser window with a local DevTools port. No Playwright automation flags are
added, because Google rejects some automated browsers. The app watches the
pages over that local port. Once a Terabox main page has a `bdstoken`, the app
waits a moment for cookies to flush, closes that sign-in window, and reuses the
same profile headlessly for syncing.

The sign-in window starts Chrome with popup blocking off and with the Windows
certificate-store quirk disabled. This fixes the blank window that could appear
when clicking *Login with Google*. `--disable-gpu` also avoids blank OAuth
popups on some Windows graphics drivers.

### Sign-in flow (sequence diagram)

```mermaid
sequenceDiagram
  actor You
  participant UI as Dashboard
  participant ENG as Sync engine
  participant TB as Terabox client
  participant CH as Chrome sign-in window
  participant GOOG as Google / Terabox login

  You->>UI: Click Connect Terabox
  UI->>ENG: connect_terabox()
  ENG->>TB: login_interactive()
  TB->>CH: Start plain Chrome with local DevTools port
  CH->>GOOG: Open terabox.com
  You->>GOOG: Choose Login with Google and sign in
  GOOG-->>CH: Redirect back to Terabox main page
  loop Every 0.9 s until signed in or cancelled
    TB->>CH: Read open pages over CDP
  end
  TB->>TB: Confirm bdstoken and ndus cookie
  TB->>TB: Save local session backup
  TB-->>ENG: Login OK
  ENG-->>UI: State: Connected
```

### Sync flow (sequence diagram)

```mermaid
sequenceDiagram
  participant W as File watcher
  participant ENG as Sync engine
  participant DB as SQLite state
  participant TB as Terabox client
  participant WEB as terabox.com
  participant UI as Dashboard

  W->>ENG: Folder quiet for 1.6 s
  ENG->>ENG: Scan local folder, apply ignore rules, and plan work
  ENG->>DB: Read last known files
  ENG->>TB: List remote mirror folder
  TB->>WEB: /api/list
  WEB-->>TB: Remote entries
  ENG->>ENG: Match local moves by size and SHA-256
  ENG->>DB: Save plan and emit state
  loop Each remote move, delete, and folder
    ENG->>TB: Wait pacer gap then move, delete, or mkdir
    TB->>WEB: /api/filemanager or /api/create
  end
  loop Each changed or new file
    ENG->>TB: Wait random human gap
    TB->>WEB: Upload through Terabox web uploader
    TB->>WEB: Poll /api/list for name and size
    WEB-->>TB: File confirmed
    TB-->>ENG: Success
    ENG->>DB: Upsert file record
    ENG-->>UI: State event with progress and log entry
  end
  ENG-->>UI: State: Everything is in sync
```

## App states (state diagram)

These are the main states the dashboard can show. The live transfer animation
runs while syncing, with a slower rhythm during human-paced breaks.

```mermaid
stateDiagram-v2
  [*] --> Onboarding: No folder chosen
  Onboarding --> NeedsConnect: Folder chosen
  Onboarding --> FolderMissing: Folder disappears
  FolderMissing --> NeedsConnect: Folder fixed
  NeedsConnect --> SigningIn: Click Connect Terabox
  SigningIn --> NeedsConnect: Cancel or timeout
  SigningIn --> Ready: Session confirmed
  Ready --> Syncing: Watcher or Sync Now
  Syncing --> Pausing: Click Pause
  Syncing --> Ready: Pass complete
  Syncing --> Offline: Network error
  Offline --> Syncing: Connection returns
  Pausing --> Paused: Current step ends
  Paused --> Syncing: Click Resume or Sync Now
  Ready --> Attention: Failed items or auth expired
  Attention --> NeedsConnect: Login expired
  Attention --> Syncing: Retry or reconnect
  Ready --> InSync: Last pass clean
  InSync --> Syncing: Local file changes
```

## Quick start

1. Start **Terabox Sync** from the Desktop or Start Menu shortcut (or
   `%LOCALAPPDATA%\Programs\TeraboxSync\TeraboxSync.exe`).
2. Click **Choose folder** and pick the folder to mirror.
3. Click **Connect Terabox**. A normal Chrome window opens on terabox.com.
   Sign in there with Google, email, or phone. Complete any captcha if asked.
   The window waits up to 30 minutes by default. The app spots your sign-in,
   closes that window, and reuses the session.
4. You are done. The first sync starts after a short settling delay (20 seconds
   by default; click **Sync Now** to skip it). After that, changes upload as
   they happen, one at a time. The sync browser runs hidden in the background.

### If sign-in gets stuck

If the Chrome window still will not complete sign-in, use the manual fallback:

1. Open **terabox.com** in your everyday browser and sign in.
2. Press **F12** → **Application** → **Cookies** → `https://www.terabox.com`
   (Chrome), or **Storage** → **Cookies** (Edge/Firefox).
3. Copy the value of the cookie named **`ndus`**.
4. In Terabox Sync, click **Use a session key** on the account card, or open
   **Settings → Manual session key**. Paste the value (or the whole `Cookie`
   header / a JSON cookie export) and click **Connect with key**. The app
   checks it with Terabox before accepting it and shows a live status line.

Treat `ndus` like a password. Anyone who has it can open your Terabox account.
To revoke it, sign out of Terabox in that browser or click **Sign out** in the
app.

Your mirror is at **https://www.terabox.com/main?category=all** under
`TeraboxSync / <folder name>`. The **Open** button on the Terabox row jumps
there.

## The three pages in the app

| Tab | What you can do |
| --- | --- |
| **Sync** | See status, live transfer animation, progress, five counters, folder paths, account connection, recent activity, and Pause / Sync Now. |
| **Terabox Files** | Browse your Terabox drive. Double-click or Enter opens folders; Back/Forward/Up move through history; Ctrl/Shift/Ctrl+A select; Ctrl+C, Ctrl+X, Ctrl+V copy, cut, and paste; F2 renames; Del deletes. Select a file and click **Download** to save it to Downloads. Filter by name, make folders, and refresh. Listings are cached for 30 seconds and refreshed after changes so navigation is fast. |
| **Logs** | Read the full activity log in a table with Time, Level, and Message. **Export CSV** saves a redacted CSV to your Downloads folder. **Copy** puts redacted text on the clipboard. **Clear** hides old entries from the view. |

The **Copy errors** button appears in the Sync page when there are problems.
Error toasts also have a **Copy** button. All copied text has cookies, `ndus`
values, and tokens removed first.

## Settings

### Sync behavior

| Setting | Default | Meaning |
| --- | --- | --- |
| Terabox destination | `/TeraboxSync` | Base folder on Terabox. The mirror is `<destination>/<folder name>`. Changing it uploads to the new place from scratch; the old copy stays where it is. |
| Skip these files and folders | Empty | One pattern per line or comma-separated (`*.tmp`, `node_modules`, `logs/`, `.git`). Also reads `.teraboxignore` or `.terabox-sync-ignore` in your sync folder. |
| Mirror deletions | On | Delete the Terabox item when you delete it locally (recoverable from the Terabox recycle bin). Off means local deletions leave Terabox alone, so you can download those files later. |
| Minimize to system tray | On | Closing the window hides it to the tray and syncing keeps going. Off means Close quits. |
| Start with Windows | Off | Starts quietly in the tray at Windows sign-in (per-user `HKCU\...\Run` key). |
| Show the browser window | Off | Compatibility mode: keeps Chrome visible while syncing, in case Terabox ever blocks hidden uploads. |

### Human-like pace

Uploads always run **one file at a time**. Random waits make the traffic look
like a person using the web app. Pick a preset (it fills the number fields;
editing any number switches to *Custom*):

| Preset | Gap between files | Gap before an action | Batch size | Break after a batch | Wait after launch |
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
| Wait after launch | Delay before the first automatic sync after app start, so the PC can settle. **Sync Now** skips it. |
| Pace summary | A plain-English line describing the current numbers. |

Pausing or quitting stops any wait right away; the remaining work continues on
resume.

### Watching, retries, and sign-in

| Setting | Default | Meaning |
| --- | --- | --- |
| Detect changes after | 1.6 s | How long a file must stay unchanged before a pass starts. |
| Retry after an error | 20 s | First wait before retrying; doubles on each further failure. |
| Longest retry wait | 300 s | Upper limit for that back-off. |
| Chrome sign-in wait | 30 min | How long the sign-in window waits before giving up. |

Settings live in `%LOCALAPPDATA%\TeraboxSync\config.json`. Numbers are clamped
to safe bounds, and a maximum is never saved below its minimum.

## Good to know

- **Local to remote only.** Files added directly on terabox.com are not
  downloaded to your PC. Remote changes to files the app manages are repaired
  on the next verified pass (*Sync Now* or app start).
- **Replacing a file** means removing the old Terabox copy, then uploading the
  new one. If an upload stops halfway, the file stays on your PC and retries.
- **Ignored items:** `Thumbs.db`, `desktop.ini`, `.DS_Store`, Office lock files
  (`~$…`), `$RECYCLE.BIN`, `System Volume Information`, symlinks, junctions,
  and anything you add to **Skip these files and folders** or to a
  `.teraboxignore` / `.terabox-sync-ignore` file in your sync folder.
  Files still being written are picked up a moment later.
- **Empty and large files** are handled by Terabox's own web uploader.
- **Low PC impact:** the watcher and engine sleep when there is no work; the
  browser runs only when needed; UI updates are throttled.
- **Requirements:** Windows 10/11, the Microsoft Edge WebView2 Runtime
  (pre-installed on current Windows), and Google Chrome or Microsoft Edge.
- **Privacy:** cloud traffic goes only between your PC and your own Terabox
  account. Session keys and cookies stay on your PC and are never uploaded to
  any third-party service or committed to source control.

## Where things are stored

Everything lives under `%LOCALAPPDATA%\TeraboxSync\` (set
`TERABOX_SYNC_DATA` to use a different folder):

| File / folder | What it holds |
| --- | --- |
| `config.json` | Your settings. |
| `state.db` | SQLite sync bookkeeping (what was uploaded, and when). |
| `browser_profile\` | Private Chrome profile that holds the Terabox session. Your normal Chrome profile is never touched. |
| `session_key.json` | Local-only backup of the `ndus` cookie for profile recovery. Never committed. |
| `app-window.ico` | The warm-paper window/taskbar icon (regenerated on launch, so Windows never shows an old cached blue icon). |
| `logs\app.log` | Redacted diagnostic log. View it in the app's **Logs** tab and export as CSV. |

## Build and run from source

```powershell
# Python 3.10+ on Windows
pip install -r requirements.txt
python run.py            # or pythonw run.pyw to run without a console
```

`run.py` accepts `--minimized` (start hidden in the tray when a folder is
already set) and `--debug` (verbose logging + webview debug output).

### Build the executable

```powershell
$env:TMP = 'D:\TeraboxSyncTmp'; $env:TEMP = 'D:\TeraboxSyncTmp'
pyinstaller --noconfirm --clean TeraboxSync.spec
# -> dist\TeraboxSync.exe   (single windowed executable)
```

The Playwright *driver* is bundled so the app can drive your installed
Chrome/Edge; no browser is bundled. `assets/app.ico` (generated with
`python tools/make_icon.py`) is embedded as the exe icon and matches the tray
and window icon: warm paper, ink cloud, one signal-red dot. Use
`powershell -NoProfile -ExecutionPolicy Bypass -File tools\install.ps1` to
install or update the app in `%LOCALAPPDATA%\Programs\TeraboxSync`.

## Code map

```text
terabox_sync/
  app.py          Desktop shell: pywebview window, JS bridge API, CSV export, tray, autostart, logging
  backend.py      Adapter that exposes TeraboxClient through the engine's RemoteBackend interface
  config.py       Persisted settings (config.json)
  engine.py       Sync engine: file watcher, ignore rules, move detection, reconcile planner, uploads, deletes, downloads, retries, events
  paths.py        App-data and resource paths
  state.py        SQLite sync bookkeeping
  terabox.py      Terabox client: Chrome profile, login, session check, web APIs, uploads, downloads
  tray.py         System tray icon and menu
  web/            Dashboard (index.html, style.css, app.js, fonts.css - plain HTML/CSS/JS)
tests/
  mock_sync_test.py   19 engine scenarios against an in-memory fake Terabox
  filemanager_test.py Request-shape tests for Terabox copy/move/rename/delete
  session_test.py     Session backup, restore, and offline key-import tests
  ui_bridge_test.py   Real UI driven against a mocked pywebview bridge in Chrome
  app_smoke_test.py   Starts the real desktop window and checks UI, tray, and quit
  screenshot_ui.py    Renders demo-mode UI previews
tools/
  make_icon.py        Regenerates assets/app.ico and assets/app.png
  install.ps1         Installs or updates the built app
```

## Tests

```powershell
python tests/mock_sync_test.py
python tests/filemanager_test.py
python tests/session_test.py
python tests/ui_bridge_test.py
$env:TMP = 'D:\TeraboxSyncTmp'; $env:TEMP = 'D:\TeraboxSyncTmp'
python tests/app_smoke_test.py --exe dist\TeraboxSync.exe
python tests/screenshot_ui.py          # optional: UI previews (?demo=...)
python inspect/check_files.py          # optional: Files-tab layout check
```

The UI files can be previewed in any browser with `index.html?demo=insync`
(other modes: `onboarding`, `connect`, `login`, `paused`, `syncing`,
`attention`, `settings`, `reconnect`).

## Notes on Terabox's web interface

The Terabox endpoints used here come from Terabox's own web frontend and are
called through the real signed-in page; no third-party service is involved. If
Terabox changes an endpoint or upload control, redacted error details show up
in the Activity list and in `logs\app.log`. If uploads are ever blocked in
hidden mode, turn on **Show the browser window** in Settings as the first thing
to try.
