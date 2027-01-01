"""Terabox client: drives the user's signed-in Terabox web session.

Design
------
* A dedicated, persistent Chrome profile (owned by the app) keeps the Terabox
  login between runs.  The user signs in once in a normal Chrome window.
* Metadata operations (list / mkdir / delete) use Terabox's own authenticated
  web API through Playwright's request context (shares the browser cookies).
* File uploads are performed by Terabox's *real* uploader on the web page:
  we open the destination folder URL and feed the file to the page's upload
  input.  Terabox then handles precreate / signing / chunking / commit itself,
  which is the most reliable and future-proof path.
"""

from __future__ import annotations

import html
import json
import os
import re
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional

from .paths import session_backup_path

BASE_URL = "https://www.terabox.com"
MAIN_URL = BASE_URL + "/main?category=all"

TOKEN_JS = """() => {
  try {
    const s = window.__INITIAL_STATE__ || {};
    const t = window.templateData || {};
    return s.bdstoken || t.bdstoken || "";
  } catch (e) { return ""; }
}"""

FILE_INPUT_SELECTORS = [
    'input[name="html5uploader"]:not([webkitdirectory])',
    '.upload-wrapper input[type="file"]:not([webkitdirectory])',
    'input[type="file"]:not([webkitdirectory])',
]

ERRNO_TEXT = {
    -6: "Your Terabox session has expired. Please reconnect your account.",
    -7: "Access denied, or the folder name is not valid.",
    -8: "A file or folder with that name already exists on Terabox.",
    -9: "The item no longer exists on Terabox.",
    -10: "Your Terabox storage is full.",
    -11: "The parent folder does not exist on Terabox.",
    -12: "That action is not allowed right now. Please try again.",
}


class TeraboxError(Exception):
    def __init__(self, message: str, code: Optional[int] = None):
        clean = redact_sensitive(message)
        super().__init__(clean)
        self.message = clean
        self.code = code


class AuthExpired(TeraboxError):
    """The stored Terabox session is missing or has expired."""


class TeraboxNetworkError(TeraboxError):
    """Terabox could not be reached (offline, DNS, timeout, dropped connection).

    Unlike :class:`AuthExpired`, this never means the saved session is gone.
    """


class SessionKeyError(TeraboxError):
    """A pasted Terabox session key was malformed or rejected by Terabox."""


class RemoteNotFound(TeraboxError):
    """A remote folder could not be listed (usually because it does not exist yet)."""


class TeraboxApiError(TeraboxError):
    pass


@dataclass
class RemoteEntry:
    name: str
    path: str
    is_dir: bool
    size: int = 0
    mtime: int = 0
    fs_id: int = 0


_COOKIE_ANY_RE = re.compile(r"(?i)\bcookie[ \t]*:[ \t]*[^\r\n\"']{1,4000}")
_SECRET_PAIR_RE = re.compile(
    r"(?i)\b(ndus|bdusstoken|bdstoken|csrftoken|stoken|ptoken|bduss|jstoken|ndut_fmt|afuserid)="
    r"[^\s;,'\"\)]+"
)


def redact_sensitive(text: str) -> str:
    """Strip session cookies/tokens from error text before logging or copying it."""
    out = _COOKIE_ANY_RE.sub("cookie: <redacted>", str(text or ""))
    return _SECRET_PAIR_RE.sub(r"\1=<redacted>", out)


def _errno(data: dict) -> int:
    raw = data.get("errno", data.get("code", -1))
    try:
        return int(raw)
    except (TypeError, ValueError):
        return -1


def _to_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _message(data: dict, fallback: str = "") -> str:
    for key in ("show_msg", "errmsg", "msg", "error"):
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return fallback


def _raise_for_errno(data: dict, default: str) -> None:
    code = _errno(data)
    if code == 0:
        return
    if code == -6:
        raise AuthExpired(ERRNO_TEXT.get(-6, "Terabox session expired."), code)
    msg = _message(data) or ERRNO_TEXT.get(code) or f"{default} (Terabox error {code})"
    raise TeraboxApiError(msg, code)


def normalize_remote_path(path: str) -> str:
    """Normalize a Terabox absolute path; raise ValueError for unsafe paths."""
    raw = str(path or "").strip().replace("\\", "/")
    parts = [p for p in raw.split("/") if p and p != "."]
    if any(p == ".." for p in parts):
        raise ValueError("Folder paths cannot contain '..'.")
    return "/" + "/".join(parts)


def _chunks(items: list, size: int) -> Iterable[list]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def _chrome_major_version() -> str:
    try:
        import winreg

        candidates = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Google\Chrome\BLBeacon"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Google\Chrome\BLBeacon"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Google\Chrome\BLBeacon"),
        ]
        for hive, key in candidates:
            try:
                with winreg.OpenKey(hive, key) as handle:
                    version, _ = winreg.QueryValueEx(handle, "version")
                    major = str(version).split(".")[0]
                    if major.isdigit():
                        return major
            except OSError:
                continue
    except Exception:
        pass
    return "134"


def _chrome_install_paths() -> list[str]:
    pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    lad = os.environ.get("LOCALAPPDATA", "")
    return [
        os.path.join(pf, r"Google\Chrome\Application\chrome.exe"),
        os.path.join(pf86, r"Google\Chrome\Application\chrome.exe"),
        os.path.join(lad, r"Google\Chrome\Application\chrome.exe"),
    ]


def _edge_install_paths() -> list[str]:
    pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    return [
        os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe"),
    ]


def find_browser_exe() -> Optional[str]:
    """Path of the installed Google Chrome (preferred) or Microsoft Edge executable."""
    for path in _chrome_install_paths() + _edge_install_paths():
        if os.path.exists(path):
            return path
    return None


def _free_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


SESSION_COOKIE_DOMAIN = ".terabox.com"


def parse_session_key(text: str) -> list[dict]:
    """Turn whatever the user pasted into Terabox cookies.

    Accepts the bare ``ndus`` cookie value, a single ``ndus=...`` pair, a full
    ``Cookie`` header (``a=b; c=d``), one cookie per line, a ``Cookie:`` prefix,
    or a JSON cookie list/object exported by a browser extension.
    """
    raw = str(text or "").strip()
    if not raw:
        raise SessionKeyError("Paste your Terabox session key first.")
    if len(raw) > 20000:
        raise SessionKeyError("That text is too long to be a session key.")
    if raw[:1] in ('"', "'") and raw[-1:] == raw[:1] and len(raw) > 2:
        raw = raw[1:-1].strip()
    if raw.lower().startswith("cookie:"):
        raw = raw[7:].strip()

    pairs: list[tuple[str, str]] = []
    if raw[:1] in "[{":
        try:
            data = json.loads(raw)
        except Exception:
            data = None
        if isinstance(data, dict):
            if isinstance(data.get("cookies"), list):
                data = data["cookies"]
            elif "name" in data and "value" in data:
                data = [data]
            else:
                data = [{"name": k, "value": v} for k, v in data.items() if isinstance(v, (str, int, float))]
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and item.get("name") and item.get("value") not in (None, ""):
                    pairs.append((str(item["name"]).strip(), str(item["value"]).strip()))

    if not pairs:
        chunks: list[str] = []
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            if line.lower().startswith("cookie:"):
                line = line[7:].strip()
            chunks.extend(part.strip() for part in line.split(";"))
        for chunk in chunks:
            if "=" not in chunk:
                continue
            name, value = chunk.split("=", 1)
            name = name.strip()
            value = value.strip().strip('"')
            if name and value and name.lower() not in ("cookie", "set-cookie"):
                pairs.append((name, value))

    if not pairs:
        # Most people copy just the cookie value. Treat a single token as ndus.
        token = raw.replace("\r", "").replace("\n", "").strip()
        if token and " " not in token and "=" not in token and len(token) >= 8:
            pairs = [("ndus", token)]

    ordered: dict[str, str] = {}
    for name, value in pairs:
        if name and value:
            ordered[name] = value  # keep the last occurrence of a repeated cookie
    if not ordered:
        raise SessionKeyError(
            "That doesn't look like a Terabox session key. Copy the value of the `ndus` cookie, "
            "or the whole Cookie header, from a browser where you are signed in to terabox.com."
        )
    if not any(name.lower() == "ndus" for name in ordered):
        raise SessionKeyError(
            "That key is missing the Terabox `ndus` cookie. Copy the value of `ndus` (or the whole "
            "Cookie header) from terabox.com while you are signed in."
        )
    return [
        {
            "name": name,
            "value": value,
            "domain": SESSION_COOKIE_DOMAIN,
            "path": "/",
            "secure": True,
            "httpOnly": name in ("ndus", "BDUSS", "STOKEN", "PTOKEN"),
        }
        for name, value in ordered.items()
    ]


class TeraboxClient:
    def __init__(self, profile_dir: Path | str, visible_browser: bool = False):
        self.profile_dir = Path(profile_dir)
        self.visible_browser = bool(visible_browser)
        self._pw = None
        self._ctx = None
        self._page = None
        self._headless: Optional[bool] = None
        self._bdstoken = ""
        self._closed_manually = False
        self._abort = threading.Event()
        self._login_proc: Optional[subprocess.Popen] = None

    def abort(self) -> None:
        """Ask an in-flight upload to stop as soon as possible (used when quitting)."""
        self._abort.set()

    # ------------------------------------------------------------------ setup
    def _ensure_pw(self):
        if self._pw is None:
            from playwright.sync_api import sync_playwright

            self._pw = sync_playwright().start()
        return self._pw

    @staticmethod
    def _channel_candidates() -> list[Optional[str]]:
        out: list[Optional[str]] = []
        if any(os.path.exists(p) for p in _chrome_install_paths()):
            out.append("chrome")
        if any(os.path.exists(p) for p in _edge_install_paths()):
            out.append("msedge")
        out.append(None)  # Playwright's bundled Chromium, if installed
        return out

    def _route_handler(self, route):
        try:
            if route.request.resource_type in ("image", "media", "font"):
                route.abort()
            else:
                route.continue_()
        except Exception:
            try:
                route.continue_()
            except Exception:
                pass

    def _launch(self, headless: bool, block_assets: bool = True) -> None:
        self.close()
        pw = self._ensure_pw()
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        args = [
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-blink-features=AutomationControlled",
            "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
            # ChromeRootStoreUsed off avoids ERR_CERT_VERIFIER_CHANGED on fresh
            # profiles (CDN scripts otherwise fail to load and the page hangs).
            "--disable-features=ChromeRootStoreUsed,Translate,MediaRouter,OptimizationHints,CalculateNativeWinOcclusion",
            "--disable-popup-blocking",
        ]
        if headless:
            args.append("--window-size=1366,900")
        kwargs = dict(
            user_data_dir=str(self.profile_dir),
            headless=headless,
            args=args,
            viewport={"width": 1366, "height": 860},
            locale="en-US",
            accept_downloads=False,
            ignore_default_args=["--enable-automation"],
            # Bound each browser attempt so a stalled launch falls through to the
            # next installed browser instead of hanging for minutes.
            timeout=45000,
        )
        if headless:
            major = _chrome_major_version()
            kwargs["user_agent"] = (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                f"(KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"
            )
        last_error: Optional[Exception] = None
        for channel in self._channel_candidates():
            try:
                kw = dict(kwargs)
                if channel:
                    kw["channel"] = channel
                ctx = pw.chromium.launch_persistent_context(**kw)
                self._ctx = ctx
                self._headless = headless
                self._bdstoken = ""
                if block_assets:
                    ctx.route("**/*", self._route_handler)
                self._page = ctx.pages[0] if ctx.pages else ctx.new_page()
                self._save_session_backup()
                return
            except Exception as exc:  # try next browser
                last_error = exc
                self._ctx = None
                self._page = None
                continue
        raise TeraboxError(
            "Could not start Google Chrome for Terabox Sync. Make sure Google Chrome or Microsoft Edge is installed. "
            f"Details: {last_error}"
        )

    def close(self) -> None:
        ctx = self._ctx
        self._ctx = None
        self._page = None
        self._bdstoken = ""
        self._headless = None
        if ctx is not None:
            try:
                ctx.close()
            except Exception:
                pass

    def shutdown(self) -> None:
        proc = self._login_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        self.close()
        pw = self._pw
        self._pw = None
        if pw is not None:
            try:
                pw.stop()
            except Exception:
                pass

    # ------------------------------------------------------------------ pages
    def _want_headless(self) -> bool:
        return not self.visible_browser

    def _context_alive(self) -> bool:
        if self._ctx is None:
            return False
        try:
            _ = self._ctx.pages
            return True
        except Exception:
            return False

    def _ensure_ready(self) -> None:
        want = self._want_headless()
        if not self._context_alive() or self._headless != want:
            if self._ctx is not None and self._headless != want:
                self.close()
            elif self._ctx is not None and not self._context_alive():
                self._ctx = None
                self._page = None
            if self._ctx is None:
                self._launch(want)
        if self._page is None or self._page.is_closed():
            pages = []
            try:
                pages = [p for p in self._ctx.pages if not p.is_closed()]
            except Exception:
                pass
            self._page = pages[0] if pages else self._ctx.new_page()

    def _save_session_backup(self) -> None:
        """Keep a local-only copy of the Terabox auth cookies for error recovery."""
        ctx = self._ctx
        if ctx is None:
            return
        try:
            cookies = [
                {k: c[k] for k in ("name", "value", "domain", "path", "secure", "httpOnly", "sameSite", "expires") if k in c}
                for c in ctx.cookies()
                if "terabox.com" in str(c.get("domain") or "").lower()
            ]
            if not any(str(c.get("name", "")).lower() == "ndus" for c in cookies):
                return
            path = session_backup_path()
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(cookies, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
        except Exception:
            pass

    def _session_backup_cookies(self) -> list[dict]:
        try:
            path = session_backup_path()
            if not path.exists():
                return []
            data = json.loads(path.read_text(encoding="utf-8"))
            return [c for c in data if isinstance(c, dict) and c.get("name") and c.get("value") is not None]
        except Exception:
            return []

    def _restore_session_backup(self) -> bool:
        """Re-apply the saved cookies if the browser profile lost them (never on a simple outage)."""
        cookies = self._session_backup_cookies()
        if not cookies:
            return False
        try:
            self.close()
            self._launch(headless=self._want_headless(), block_assets=False)
            self._ctx.clear_cookies()
            self._ctx.add_cookies(cookies)
            self._ensure_main()
            return True
        except AuthExpired:
            return False
        # TeraboxNetworkError propagates: being offline is not a lost session.

    @staticmethod
    def _is_network_exc(exc: Exception) -> bool:
        text = str(exc or "").lower()
        hints = (
            "enotfound", "getaddrinfo", "err_name_not_resolved", "err_internet_disconnected",
            "err_connection_", "err_tunnel_", "err_proxy_", "err_address_unreachable",
            "err_empty_response", "timeout", "timed out", "net::", "econnreset", "econnrefused",
            "connection closed", "socket hang up", "dns",
        )
        return any(h in text for h in hints)

    def _wait_for_app(self, page, timeout_ms: int = 20000) -> str:
        deadline = time.time() + timeout_ms / 1000.0
        last_url = ""
        while time.time() < deadline:
            try:
                if page.is_closed():
                    raise TeraboxNetworkError("The Terabox browser closed unexpectedly. It will reopen automatically.")
            except TeraboxNetworkError:
                raise
            except Exception:
                raise TeraboxNetworkError("The Terabox browser closed unexpectedly. It will reopen automatically.")
            try:
                last_url = page.url
            except Exception:
                last_url = ""
            if "/login" in last_url or "/passport" in last_url:
                raise AuthExpired("You are not signed in to Terabox.")
            token = ""
            try:
                token = page.evaluate(TOKEN_JS) or ""
            except Exception:
                token = ""
            if token and "/main" in last_url:
                self._bdstoken = token
                return token
            try:
                page.wait_for_timeout(350)
            except Exception:
                time.sleep(0.35)
        if "/login" in last_url or "/passport" in last_url:
            raise AuthExpired("You are not signed in to Terabox.")
        # A page-load timeout (DNS failure, no internet, slow CDN) is NOT a lost session.
        raise TeraboxNetworkError("Terabox did not finish loading. Check your internet connection — your sign-in is still saved.")

    def _ensure_main(self):
        self._ensure_ready()
        page = self._page
        url = ""
        try:
            url = page.url
        except Exception:
            pass
        if "/main" in url and "/login" not in url:
            token = ""
            try:
                token = page.evaluate(TOKEN_JS) or ""
            except Exception:
                token = ""
            if token:
                self._bdstoken = token
                return page
        try:
            page.goto(MAIN_URL, wait_until="domcontentloaded", timeout=20000)
        except Exception as exc:
            if self._is_network_exc(exc):
                raise TeraboxNetworkError(
                    "Terabox could not be reached. Check your internet connection — your sign-in is still saved."
                ) from exc
            try:
                if page.is_closed():
                    raise TeraboxNetworkError("The Terabox browser closed unexpectedly. It will reopen automatically.") from exc
            except TeraboxNetworkError:
                raise
            except Exception:
                pass
            # A slow page can still finish booting; _wait_for_app will decide.
        self._wait_for_app(page)
        return page

    def check_session(self) -> Optional[bool]:
        """Return True=signed in, False=definitely logged out, None=Terabox unreachable."""
        try:
            self._ensure_main()
            self._save_session_backup()
            return True
        except TeraboxNetworkError:
            return None
        except AuthExpired:
            # Profile cookies can be cleared by a crash or a failed sign-in attempt;
            # restore the local backup once before declaring the session expired.
            try:
                if self._restore_session_backup():
                    self._save_session_backup()
                    return True
            except TeraboxNetworkError:
                return None
            except Exception:
                pass
            return False

    def import_session(self, text: str) -> bool:
        """Adopt a Terabox session pasted by the user (the ``ndus`` cookie or Cookie header).

        This is the last-resort sign-in for when the sign-in window cannot be
        completed. The cookies are written into the app's private browser
        profile and then verified against Terabox before success is reported.
        If the key is rejected or Terabox is unreachable, the previous saved
        session is restored untouched.
        """
        cookies = parse_session_key(text)
        try:
            self._ensure_ready()
        except Exception as exc:
            raise SessionKeyError(f"Could not start Chrome to check the session key: {exc}") from exc
        ctx = self._ctx
        page = self._page
        if ctx is None or page is None:
            raise SessionKeyError("Chrome could not open a tab to check the session key.")
        previous: list[dict] = []
        try:
            previous = list(ctx.cookies())
        except Exception:
            pass
        if not previous:
            previous = self._session_backup_cookies()

        def restore_previous() -> None:
            try:
                ctx.clear_cookies()
                if previous:
                    ctx.add_cookies(previous)
            except Exception:
                pass

        try:
            ctx.clear_cookies()
            ctx.add_cookies(cookies)
        except Exception as exc:
            restore_previous()
            raise SessionKeyError(f"Chrome could not store that session key: {exc}") from exc
        self._bdstoken = ""
        try:
            try:
                page.goto(MAIN_URL, wait_until="domcontentloaded", timeout=20000)
            except Exception as exc:
                if self._is_network_exc(exc):
                    raise TeraboxNetworkError(
                        "Terabox could not be reached, so the key could not be checked. "
                        "Check your internet connection — your existing sign-in is still saved."
                    ) from exc
            self._wait_for_app(page)
        except TeraboxNetworkError:
            restore_previous()
            raise
        except AuthExpired as exc:
            restore_previous()
            raise SessionKeyError(
                "Terabox did not accept that session key. It may have expired or been copied "
                "incompletely. Sign in at terabox.com in your normal browser, copy a fresh "
                "`ndus` cookie, and try again."
            ) from exc
        except Exception:
            restore_previous()
            raise
        self._save_session_backup()
        return True

    def login_interactive(self, cancel_event, timeout_s: Optional[int] = None) -> bool:
        """Open a real, visible Chrome window so the user can sign in at their own pace.

        The window is ordinary Chrome started directly by the app (not launched by
        Playwright).  That matters for sign-in: Google rejects "this browser or app
        may not be secure" when Chrome carries automation switches, while a normal
        Chrome window signs in with Google, email or phone without trouble.  The app
        only attaches over the local DevTools port to watch the page and closes the
        window gracefully once the Terabox session is live, so cookies are flushed
        and the session is reused headlessly afterwards.

        Runs in the caller's (engine) thread.  Returns True on success.
        """
        timeout_s = int(timeout_s or 30 * 60)
        self.close()
        exe = find_browser_exe()
        if exe:
            result = self._login_with_normal_chrome(exe, cancel_event, timeout_s)
            if result is not None:
                return result
        return self._login_with_playwright(cancel_event, timeout_s)

    def _login_with_normal_chrome(self, exe: str, cancel_event, timeout_s: int) -> Optional[bool]:
        """Sign-in in a plain Chrome window, observed over CDP.

        Returns True/False, or None when the normal window could not be driven
        (the caller then falls back to the Playwright-launched window).
        """
        pw = self._ensure_pw()
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        port = _free_local_port()
        args = [
            exe,
            f"--user-data-dir={self.profile_dir}",
            f"--remote-debugging-port={port}",
            "--remote-debugging-address=127.0.0.1",
            "--no-first-run",
            "--no-default-browser-check",
            # Google sign-in opens accounts.google.com in a popup; without this
            # Chrome can block it and leave a blank window on the Google button.
            "--disable-popup-blocking",
            # A brand-new Chrome profile otherwise fails the Windows certificate
            # check for Terabox's CDN scripts (ERR_CERT_VERIFIER_CHANGED), which
            # leaves the login page half-loaded and Google sign-in stuck.
            "--disable-features=ChromeRootStoreUsed,Translate,MediaRouter,OptimizationHints,CalculateNativeWinOcclusion",
            # Some Windows GPUs leave the Google OAuth popup painted blank.
            "--disable-gpu",
            "--window-size=1280,880",
            MAIN_URL,
        ]
        try:
            proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            return None
        self._login_proc = proc
        browser = None
        try:
            endpoint = None
            deadline = time.time() + 30.0
            while time.time() < deadline:
                if cancel_event.is_set():
                    return False
                if proc.poll() is not None:
                    return None  # Chrome exited right away — let the fallback handle it.
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1.0) as resp:
                        info = json.loads(resp.read().decode("utf-8", "replace"))
                    if info.get("webSocketDebuggerUrl"):
                        endpoint = f"http://127.0.0.1:{port}"
                        break
                except Exception:
                    pass
                time.sleep(0.25)
            if endpoint is None:
                return None
            try:
                browser = pw.chromium.connect_over_cdp(endpoint)
            except Exception:
                return None
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            deadline = time.time() + timeout_s
            while time.time() < deadline:
                if cancel_event.is_set():
                    return False
                if proc.poll() is not None:
                    return False  # the user closed the sign-in window
                try:
                    pages = [p for p in ctx.pages if not p.is_closed()]
                except Exception:
                    return False
                for p in pages:
                    try:
                        url = p.url
                        if "terabox.com" not in url:
                            continue
                        if "/login" in url or "/passport" in url:
                            continue
                        if "/main" not in url and "/disk" not in url and "/all" not in url:
                            continue
                        token = p.evaluate(TOKEN_JS) or ""
                        if token:
                            self._bdstoken = token
                            # Let the page finish writing cookies / local storage.
                            try:
                                p.wait_for_timeout(2500)
                            except Exception:
                                time.sleep(2.5)
                            return True
                    except Exception:
                        continue
                time.sleep(0.9)
            return False
        finally:
            try:
                if browser is not None:
                    cdp = None
                    try:
                        for ctx_ in browser.contexts:
                            pages_ = [p for p in ctx_.pages if not p.is_closed()]
                            if pages_:
                                cdp = ctx_.new_cdp_session(pages_[0])
                                break
                    except Exception:
                        cdp = None
                    if cdp is not None:
                        try:
                            cdp.send("Browser.close")  # graceful: Chrome flushes cookies to disk
                        except Exception:
                            pass
                    try:
                        browser.close()
                    except Exception:
                        pass
            finally:
                self._wait_proc_exit(proc)
                self._login_proc = None
                self._bdstoken = ""
                # Give Chrome a moment to release the profile lock before the next launch.
                time.sleep(0.4)

    @staticmethod
    def _wait_proc_exit(proc: subprocess.Popen, timeout: float = 12.0) -> None:
        try:
            proc.wait(timeout=timeout)
            return
        except Exception:
            pass
        try:
            proc.terminate()
        except Exception:
            pass
        try:
            proc.wait(timeout=4.0)
            return
        except Exception:
            pass
        try:
            proc.kill()
            proc.wait(timeout=3.0)
        except Exception:
            pass

    def _login_with_playwright(self, cancel_event, timeout_s: int) -> bool:
        """Fallback sign-in window launched by Playwright (used when no Chrome/Edge was found)."""
        self.close()
        self._launch(headless=False, block_assets=False)
        page = self._page
        try:
            try:
                page.goto(MAIN_URL, wait_until="domcontentloaded", timeout=60000)
            except Exception:
                pass
            deadline = time.time() + timeout_s
            while time.time() < deadline:
                if cancel_event.is_set():
                    return False
                try:
                    pages = [p for p in self._ctx.pages if not p.is_closed()]
                except Exception:
                    return False
                if not pages:
                    return False
                for p in pages:
                    try:
                        url = p.url
                        if "/login" in url or "/passport" in url or "terabox.com" not in url:
                            continue
                        if "/main" not in url and "/disk" not in url and "/all" not in url:
                            continue
                        token = p.evaluate(TOKEN_JS) or ""
                        if token:
                            self._bdstoken = token
                            # Let cookies / storage flush before closing the browser.
                            try:
                                p.wait_for_timeout(2500)
                            except Exception:
                                time.sleep(2.5)
                            return True
                    except Exception:
                        continue
                time.sleep(0.8)
            return False
        finally:
            try:
                self.close()
            except Exception:
                pass

    def sign_out(self) -> None:
        """Close the browser and forget the stored Terabox login."""
        self.close()
        profile = self.profile_dir
        if profile.exists():
            import shutil

            for attempt in range(5):
                try:
                    shutil.rmtree(profile)
                    break
                except Exception:
                    time.sleep(0.5)
        profile.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ API
    def _api(self, endpoint: str, method: str = "GET", params: Optional[dict] = None, form: Optional[dict] = None, timeout: int = 45000) -> dict:
        page = self._ensure_main()
        token = self._bdstoken
        if not token:
            try:
                token = page.evaluate(TOKEN_JS) or ""
            except Exception:
                token = ""
        if not token:
            raise AuthExpired("You are not signed in to Terabox.")
        self._bdstoken = token
        query = {k: str(v) for k, v in (params or {}).items()}
        query.setdefault("bdstoken", token)
        query.setdefault("app_id", "250528")
        query.setdefault("channel", "dubox")
        query.setdefault("clienttype", "0")
        query.setdefault("web", "1")
        url = BASE_URL + endpoint
        try:
            referer = page.url
        except Exception:
            referer = MAIN_URL
        headers = {
            "X-Requested-With": "XMLHttpRequest",
            "Referer": referer if referer.startswith("http") else MAIN_URL,
            "Accept": "application/json, text/plain, */*",
        }
        try:
            if method.upper() == "GET":
                resp = self._ctx.request.get(url, params=query, headers=headers, timeout=timeout)
            else:
                resp = self._ctx.request.post(url, params=query, form={k: str(v) for k, v in (form or {}).items()}, headers=headers, timeout=timeout)
            status = resp.status
            text = resp.text()
        except Exception as exc:
            # Keep the browser context and its cookies intact; the engine will retry
            # automatically once connectivity returns. Never log raw cookie headers.
            raise TeraboxNetworkError(
                "Network error while talking to Terabox. Check your internet connection — "
                f"your sign-in is still saved. ({redact_sensitive(exc)})"
            ) from exc
        if status in (401, 403):
            raise AuthExpired("Your Terabox session has expired. Please reconnect your account.")
        try:
            data = json.loads(text)
        except Exception:
            lower = text[:4000].lower()
            if "/login" in lower or "<html" in lower:
                raise AuthExpired("Your Terabox session has expired. Please reconnect your account.")
            raise TeraboxError(f"Unexpected response from Terabox (HTTP {status}).")
        if not isinstance(data, dict):
            raise TeraboxError("Unexpected response from Terabox.")
        return data

    # ------------------------------------------------------------------ operations
    def list_dir(self, remote_path: str, page_limit: int = 100) -> list[RemoteEntry]:
        entries: list[RemoteEntry] = []
        page_no = 1
        while page_no <= 500:
            data = self._api(
                "/api/list",
                params={
                    "order": "time",
                    "desc": "1",
                    "dir": remote_path,
                    "num": str(page_limit),
                    "page": str(page_no),
                    "showempty": "0",
                },
            )
            code = _errno(data)
            if code == -6:
                raise AuthExpired(ERRNO_TEXT[-6], code)
            if code != 0:
                msg = _message(data) or f"Folder not found ({remote_path})"
                raise RemoteNotFound(msg, code)
            batch = data.get("list")
            if not isinstance(batch, list):
                batch = []
            for item in batch:
                if not isinstance(item, dict):
                    continue
                name = item.get("server_filename") or item.get("filename") or ""
                if not name:
                    continue
                is_dir = bool(item.get("isdir")) or _to_int(item.get("isdir")) == 1
                path = item.get("path") or (remote_path.rstrip("/") + "/" + name)
                entries.append(
                    RemoteEntry(
                        name=str(name),
                        path=str(path),
                        is_dir=is_dir,
                        size=_to_int(item.get("size")),
                        mtime=_to_int(item.get("server_mtime")),
                        fs_id=_to_int(item.get("fs_id")),
                    )
                )
            if len(batch) < page_limit:
                break
            page_no += 1
        return entries

    def mkdir(self, remote_path: str) -> None:
        data = self._api(
            "/api/create",
            method="POST",
            params={"a": "commit"},
            form={"path": remote_path, "isdir": "1", "block_list": "[]"},
        )
        code = _errno(data)
        if code == 0:
            return
        if code == -6:
            raise AuthExpired(ERRNO_TEXT[-6], code)
        msg = _message(data) or ERRNO_TEXT.get(code) or f"Could not create folder {remote_path}"
        if code == -8 or "exist" in msg.lower():
            return
        raise TeraboxApiError(msg, code)

    def _wait_task(self, taskid: str, filelist: list[str], timeout_s: float = 180.0) -> None:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            data = self._api(
                "/share/taskquery",
                method="POST",
                params={"taskid": taskid},
                form={"fileList": json.dumps(filelist, ensure_ascii=False)},
            )
            code = _errno(data)
            if code == 0:
                status = str(data.get("status") or "success").lower()
                if status == "success":
                    return
                if status in ("pending", "running", ""):
                    time.sleep(1.0)
                    continue
                raise TeraboxApiError(_message(data) or f"Terabox could not finish the task ({status}).")
            raise TeraboxApiError(_message(data) or f"Terabox task failed (error {code}).", code)
        raise TeraboxError("Timed out waiting for Terabox to finish the task.")

    def get_download_url(self, remote_path: str) -> str:
        """Return a direct download URL for a remote file (best-effort)."""
        remote_path = normalize_remote_path(remote_path)
        if remote_path == "/":
            raise TeraboxApiError("Choose a file to download.")
        parent, name = remote_path.rsplit("/", 1)
        entries = self.list_dir(parent or "/", page_limit=100)
        hit = None
        for e in entries:
            if e.name == name:
                hit = e
                break
        if hit is None or hit.is_dir:
            raise RemoteNotFound(f"File not found on Terabox: {remote_path}")
        fid = hit.fs_id or 0

        candidates: list[tuple[str, dict[str, str]]] = []
        target = json.dumps([remote_path], ensure_ascii=False)
        candidates.append(("/api/filemetas", {"dlink": "1", "target": target}))
        if fid:
            candidates.extend([
                ("/api/download", {"type": "dlink", "fidlist": f"[{fid}]", "path": remote_path}),
                ("/api/filemetas", {"dlink": "1", "target": target, "fsids": f"[{fid}]"}),
            ])
        last_msg = "Terabox did not return a download link."
        for endpoint, params in candidates:
            try:
                data = self._api(endpoint, params=params)
            except (AuthExpired, TeraboxNetworkError):
                raise
            except Exception as exc:
                last_msg = redact_sensitive(str(exc))
                continue
            code = _errno(data)
            if code == -6:
                raise AuthExpired(ERRNO_TEXT[-6], code)
            if code not in (0, None):
                last_msg = _message(data) or ERRNO_TEXT.get(code) or last_msg
                continue
            # Collect possible response shapes.
            pools: list[Any] = []
            for key in ("dlink", "download", "link", "list", "info"):
                val = data.get(key)
                if val is not None:
                    pools.append(val)
            for pool in pools:
                items = pool if isinstance(pool, list) else [pool]
                for item in items:
                    if isinstance(item, str) and item.startswith("http"):
                        return html.unescape(item)
                    if isinstance(item, dict):
                        for key in ("dlink", "download", "link", "url"):
                            val = item.get(key)
                            if isinstance(val, str) and val.startswith("http"):
                                return html.unescape(val)
        raise TeraboxApiError(last_msg)

    def download_file(self, remote_path: str, dest_dir: Path | str) -> dict:
        """Download a remote file into dest_dir; returns {path, size}."""
        url = self.get_download_url(remote_path)
        bad = '<>:"/\\|?*'
        name = "".join(("_" if c in bad or ord(c) < 32 else c) for c in remote_path.rsplit("/", 1)[-1]).strip(" .") or "download"
        out_dir = Path(dest_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir / name
        # Avoid overwriting an existing download.
        stem, suffix = target.stem, target.suffix
        n = 2
        while target.exists():
            target = out_dir / f"{stem} ({n}){suffix}"
            n += 1
        headers = {"Referer": BASE_URL + "/", "User-Agent": "Mozilla/5.0"}
        try:
            resp = self._ctx.request.get(url, headers=headers, timeout=180000)
            if resp.status in (401, 403):
                raise AuthExpired("Your Terabox session has expired. Please reconnect your account.")
            if resp.status >= 400:
                raise TeraboxError(f"Terabox download failed (HTTP {resp.status}).")
            body = resp.body()
        except (AuthExpired, TeraboxError):
            raise
        except Exception as exc:
            raise TeraboxNetworkError(
                "Network error while downloading from Terabox. Check your internet connection. "
                f"({redact_sensitive(exc)})"
            ) from exc
        target.write_bytes(body)
        return {"path": str(target), "size": len(body)}

    def delete_paths(self, remote_paths: list[str]) -> None:
        """Delete remote files/folders (Terabox moves them to its recycle bin)."""
        paths = [p for p in remote_paths if p]
        if not paths:
            return
        for batch in _chunks(paths, 50):
            data = self._api(
                "/api/filemanager",
                method="POST",
                params={"opera": "delete", "async": "2", "onnest": "fail"},
                form={"filelist": json.dumps(batch, ensure_ascii=False)},
            )
            code = _errno(data)
            if code == 0:
                taskid = data.get("taskid")
                if taskid:
                    self._wait_task(str(taskid), batch)
                continue
            if code == -9:
                continue
            _raise_for_errno(data, "Could not delete from Terabox")

    def _filemanager_batch(self, opera: str, remote_paths: list[str], dest: str) -> None:
        """Copy or move remote items into ``dest`` through Terabox's file manager."""
        paths = [normalize_remote_path(p) for p in remote_paths if p]
        dest = normalize_remote_path(dest)
        if not paths:
            return
        for src in paths:
            if src == dest or dest.startswith(src + "/"):
                raise TeraboxError(f"Cannot {opera} a folder into itself or one of its subfolders.")
        for batch in _chunks(paths, 30):
            data = self._api(
                "/api/filemanager",
                method="POST",
                params={"opera": opera, "async": "2", "onnest": "fail"},
                form={"filelist": json.dumps(batch, ensure_ascii=False), "dest": dest},
            )
            code = _errno(data)
            if code == 0:
                taskid = data.get("taskid")
                if taskid:
                    self._wait_task(str(taskid), batch)
                continue
            if code == -9:
                continue
            _raise_for_errno(data, f"Could not {opera} on Terabox")

    def copy_paths(self, remote_paths: list[str], dest: str) -> None:
        """Copy remote files/folders into ``dest``."""
        self._filemanager_batch("copy", remote_paths, dest)

    def move_paths(self, remote_paths: list[str], dest: str) -> None:
        """Move remote files/folders into ``dest``."""
        self._filemanager_batch("move", remote_paths, dest)

    def rename_path(self, remote_path: str, new_name: str) -> None:
        """Rename a single remote file or folder in place."""
        path = normalize_remote_path(remote_path)
        name = str(new_name or "").strip()
        if not name or name in (".", "..") or "/" in name or "\\" in name:
            raise TeraboxError("Enter a valid name without slashes.")
        data = self._api(
            "/api/filemanager",
            method="POST",
            params={"opera": "rename", "async": "2", "onnest": "fail"},
            form={"filelist": json.dumps([{"path": path, "newname": name}], ensure_ascii=False)},
        )
        code = _errno(data)
        if code == 0:
            taskid = data.get("taskid")
            if taskid:
                self._wait_task(str(taskid), [path])
            return
        _raise_for_errno(data, "Could not rename on Terabox")

    # ------------------------------------------------------------------ upload
    def open_remote_dir(self, remote_dir: str):
        self._ensure_ready()
        page = self._page
        encoded = urllib.parse.quote(remote_dir if remote_dir.startswith("/") else "/" + remote_dir, safe="/")
        url = f"{BASE_URL}/main?category=all&path={encoded}"
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
        except Exception as exc:
            if page.is_closed():
                raise TeraboxError("The Terabox browser window was closed.") from exc
        self._wait_for_app(page)
        for selector in ('input[name="html5uploader"]:not([webkitdirectory])', 'input[name="html5uploader"]'):
            try:
                page.wait_for_selector(selector, state="attached", timeout=20000)
                break
            except Exception:
                continue
        try:
            page.wait_for_timeout(600)
        except Exception:
            pass
        return page

    def _find_upload_input(self, page):
        for selector in FILE_INPUT_SELECTORS:
            try:
                loc = page.locator(selector)
                if loc.count() > 0:
                    return loc.first
            except Exception:
                continue
        return None

    def upload_file(
        self,
        local_path: Path | str,
        remote_dir: str,
        progress_cb: Optional[Callable[[float], None]] = None,
    ) -> RemoteEntry:
        """Upload one file into ``remote_dir`` using Terabox's own web uploader."""
        local_path = Path(local_path)
        name = local_path.name
        size = local_path.stat().st_size
        self._abort.clear()
        page = self.open_remote_dir(remote_dir)
        errors: list[tuple[float, int, str]] = []

        def on_response(resp):
            try:
                if resp.request.method != "POST":
                    return
                url = resp.url
                is_create = "/api/create" in url and "isdir=1" not in url
                is_pre = "/api/precreate" in url
                if not (is_create or is_pre):
                    return
                if resp.status != 200:
                    return
                try:
                    body = resp.json()
                except Exception:
                    return
                if not isinstance(body, dict):
                    return
                code = _errno(body)
                if code != 0:
                    errors.append((time.time(), code, _message(body, "Terabox rejected the upload.")))
            except Exception:
                pass

        page.on("response", on_response)
        try:
            upload_input = self._find_upload_input(page)
            if upload_input is None:
                raise TeraboxError("Could not find the Terabox upload control. Please update the app or try again.")
            upload_input.set_input_files(str(local_path), timeout=30000)

            started = time.time()
            timeout_s = min(max(150.0, 90.0 + size / (40 * 1024)), 6 * 3600.0)
            deadline = started + timeout_s
            last_list = 0.0
            while time.time() < deadline:
                if self._abort.is_set():
                    raise TeraboxError("Sync was interrupted.")
                try:
                    page.wait_for_timeout(1000)
                except Exception:
                    time.sleep(1.0)
                if self._abort.is_set():
                    raise TeraboxError("Sync was interrupted.")
                if page.is_closed():
                    raise TeraboxError("The Terabox browser page was closed during the upload.")
                now = time.time()
                if progress_cb:
                    elapsed = now - started
                    # Soft, asymptotic progress while the browser uploads; final jump on confirmation.
                    frac = min(0.95, 1.0 - 2.5 ** (-elapsed / max(20.0, min(600.0, 20.0 + size / (2 * 1024 * 1024)))))
                    try:
                        progress_cb(frac)
                    except Exception:
                        pass
                if errors and now - errors[0][0] > 4.0:
                    _, code, msg = errors[-1]
                    if code == -6:
                        raise AuthExpired(ERRNO_TEXT[-6], code)
                    raise TeraboxApiError(msg, code)
                if now - last_list >= 1.2:
                    last_list = now
                    try:
                        entries = self.list_dir(remote_dir)
                    except RemoteNotFound:
                        entries = []
                    for entry in entries:
                        if entry.is_dir or entry.name != name:
                            continue
                        if size == 0 or entry.size == size:
                            if progress_cb:
                                try:
                                    progress_cb(1.0)
                                except Exception:
                                    pass
                            return entry
            if errors:
                _, code, msg = errors[-1]
                if code == -6:
                    raise AuthExpired(ERRNO_TEXT[-6], code)
                raise TeraboxApiError(msg, code)
            raise TeraboxError(f"Timed out waiting for '{name}' to finish uploading.")
        finally:
            try:
                page.remove_listener("response", on_response)
            except Exception:
                pass
