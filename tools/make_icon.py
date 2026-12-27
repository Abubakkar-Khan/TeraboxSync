"""Regenerate assets/app.ico and assets/app.png from the drawn app icon."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from terabox_sync.tray import make_icon_image  # noqa: E402


def main() -> None:
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    img = make_icon_image(256)
    img.save(assets / "app.ico", format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    img.save(assets / "app.png")
    print("wrote", assets / "app.ico")


if __name__ == "__main__":
    main()
