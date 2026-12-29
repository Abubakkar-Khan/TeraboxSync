"""Unit tests for Terabox session preservation across outages and failed key imports.

Run:  python tests/session_test.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import terabox_sync.terabox as tb  # noqa: E402
from terabox_sync.terabox import (  # noqa: E402
    AuthExpired,
    TeraboxClient,
    TeraboxNetworkError,
    redact_sensitive,
)


class FakeCookieJar:
    def __init__(self, cookies=None):
        self.cookies_list = list(cookies or [])
        self.clears = 0

    def cookies(self):
        return list(self.cookies_list)

    def clear_cookies(self):
        self.clears += 1
        self.cookies_list = []

    def add_cookies(self, cookies):
        for c in cookies:
            self.cookies_list = [x for x in self.cookies_list if x.get("name") != c.get("name")]
            self.cookies_list.append(dict(c))


class FakePage:
    def __init__(self, goto_error=None):
        self.goto_error = goto_error

    def goto(self, url, **kwargs):
        if self.goto_error:
            raise self.goto_error


def client_with(tmp: Path, jar: FakeCookieJar, page: FakePage | None = None) -> TeraboxClient:
    tmp.mkdir(parents=True, exist_ok=True)
    backup = tmp / "session_key.json"
    tb.session_backup_path = lambda: backup
    c = TeraboxClient(tmp / "profile", visible_browser=False)
    c._ctx = jar
    c._page = page or FakePage()
    return c


def test_network_error_is_not_session_expiry(tmp: Path):
    jar = FakeCookieJar([{"name": "ndus", "value": "KEEP_ME", "domain": ".terabox.com", "path": "/"}])
    c = client_with(tmp, jar)

    def offline_ensure_main():
        c._save_session_backup()  # _launch normally does this
        raise TeraboxNetworkError("getaddrinfo ENOTFOUND www.terabox.com; cookie: ndus=SECRET_COOKIE")

    c._ensure_main = offline_ensure_main
    assert c.check_session() is None, "unreachable Terabox must not be reported as logged out"
    assert (tmp / "session_key.json").exists(), "existing ndus cookie was backed up locally"
    backup = (tmp / "session_key.json").read_text(encoding="utf-8")
    assert "KEEP_ME" in backup
    assert "SECRET_COOKIE" not in backup


def test_auth_expiry_restores_local_backup(tmp: Path):
    jar = FakeCookieJar([{"name": "ndus", "value": "KEEP_ME", "domain": ".terabox.com", "path": "/"}])
    c = client_with(tmp, jar)
    c._save_session_backup()
    assert json.loads((tmp / "session_key.json").read_text(encoding="utf-8"))[0]["value"] == "KEEP_ME"

    # Simulate the browser profile losing its cookies.
    jar.clear_cookies()
    fake = FakeCookieJar()
    c._launch = lambda headless=False, block_assets=True: setattr(c, "_ctx", fake)
    calls = {"ensure": 0}

    def flaky_ensure_main():
        calls["ensure"] += 1
        if calls["ensure"] == 1:
            raise AuthExpired("You are not signed in to Terabox.")
        return c._page

    c._ensure_main = flaky_ensure_main
    assert c.check_session() is True, "backup cookies restore the saved session"
    assert any(x.get("value") == "KEEP_ME" for x in fake.cookies()), "restored cookies contain ndus"


def test_failed_key_import_keeps_previous_session(tmp: Path):
    previous = [{"name": "ndus", "value": "OLD_GOOD_NDUS", "domain": ".terabox.com", "path": "/"}]
    jar = FakeCookieJar(previous)
    page = FakePage(TeraboxNetworkError("Net::ERR_INTERNET_DISCONNECTED"))
    c = client_with(tmp, jar, page)
    c._ensure_ready = lambda: None
    c._launch = lambda headless=False, block_assets=True: None

    try:
        c.import_session("ndus=BAD_NEW_KEY")
    except TeraboxNetworkError:
        pass
    else:
        raise AssertionError("offline key check must surface a network error, not a rejected key")

    assert any(x.get("value") == "OLD_GOOD_NDUS" for x in jar.cookies()), "previous valid ndus survives offline import"
    assert not any(x.get("value") == "BAD_NEW_KEY" for x in jar.cookies()), "unverified key does not replace saved session"


def test_redaction_covers_cookie_lines_and_tokens():
    raw = "Error: - 'cookie: ndus=ABC123; csrftoken=XYZ789'\nndus=DEF456"
    clean = redact_sensitive(raw)
    assert "ABC123" not in clean and "XYZ789" not in clean and "DEF456" not in clean
    assert "cookie: <redacted>" in clean and "ndus=<redacted>" in clean


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        test_network_error_is_not_session_expiry(p / "net")
        test_auth_expiry_restores_local_backup(p / "auth")
        test_failed_key_import_keeps_previous_session(p / "import")
    test_redaction_covers_cookie_lines_and_tokens()
    print("PASS  session_test (4/4)")
