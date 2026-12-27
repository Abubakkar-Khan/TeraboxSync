"""Render the UI in demo mode with headless Chrome and save screenshots.

Run:  python tests/screenshot_ui.py [mode ...]
Output: inspect/ui_<mode>.png
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright  # noqa: E402

INDEX = (ROOT / "terabox_sync" / "web" / "index.html").as_uri()
OUT = ROOT / "inspect"
OUT.mkdir(exist_ok=True)


def main(modes: list[str]) -> int:
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        for mode in modes:
            page = browser.new_page(viewport={"width": 1140, "height": 780}, device_scale_factor=1)
            msgs: list[str] = []
            page.on("console", lambda m: msgs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
            page.on("pageerror", lambda e: msgs.append(f"pageerror: {e}"))
            page.goto(f"{INDEX}?demo={mode}", wait_until="load")
            page.wait_for_timeout(700)
            page.screenshot(path=str(OUT / f"ui_{mode}.png"))
            if msgs:
                errors.append(f"[{mode}] " + " | ".join(msgs))
            page.close()
        browser.close()
    for e in errors:
        print(e)
    return 1 if errors else 0


if __name__ == "__main__":
    modes = sys.argv[1:] or ["insync", "syncing", "onboarding", "settings", "login", "attention", "connect", "paused"]
    sys.exit(main(modes))
