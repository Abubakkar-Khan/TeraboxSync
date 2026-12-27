"""System tray icon (pystray + Pillow, drawn programmatically)."""

from __future__ import annotations

from typing import Callable, Optional

ICON_SIZE = 64


def make_icon_image(size: int = ICON_SIZE):
    """Draw the PHI-style app mark: warm-paper tile, ink cloud with upload arrow, one red signal dot."""
    from PIL import Image, ImageDraw

    # Warm-paper PHI tokens, matching the in-app brand mark and primary buttons.
    bg = (252, 251, 249, 255)      # --phi-paper tile
    ink = (23, 23, 23, 255)        # --phi-ink cloud
    red = (229, 57, 53, 255)       # --phi-red signal LED
    edge = (207, 205, 198, 255)    # --phi-edge hairline
    cell = (233, 231, 225, 255)    # --phi-cell inner hairline

    # Draw large, then downsample once so small tray sizes stay crisp.
    W = 512
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Warm-paper tile with a hairline edge and an inset second rule (reads on dark and light taskbars).
    d.rounded_rectangle((10, 10, W - 11, W - 11), radius=int(W * 0.225), fill=bg, outline=edge, width=7)
    d.rounded_rectangle((int(W * 0.055), int(W * 0.055), W - int(W * 0.055) - 1, W - int(W * 0.055) - 1),
                        radius=int(W * 0.175), outline=cell, width=3)

    # Ink cloud: three lobes on a flat base.
    cloud = Image.new("L", (W, W), 0)
    cd = ImageDraw.Draw(cloud)
    cd.ellipse((int(W * 0.17), int(W * 0.44), int(W * 0.55), int(W * 0.80)), fill=255)
    cd.ellipse((int(W * 0.30), int(W * 0.30), int(W * 0.72), int(W * 0.72)), fill=255)
    cd.ellipse((int(W * 0.50), int(W * 0.42), int(W * 0.83), int(W * 0.76)), fill=255)
    cd.rounded_rectangle((int(W * 0.27), int(W * 0.56), int(W * 0.78), int(W * 0.80)), radius=int(W * 0.10), fill=255)
    img.paste(Image.new("RGBA", (W, W), ink), (0, 0), cloud)

    # Upload arrow knocked out of the cloud in the tile colour.
    arrow = Image.new("L", (W, W), 0)
    ad = ImageDraw.Draw(arrow)
    cx = int(W * 0.49)
    ad.polygon(
        [(cx, int(W * 0.385)), (int(W * 0.615), int(W * 0.555)), (int(W * 0.535), int(W * 0.555)),
         (int(W * 0.535), int(W * 0.715)), (int(W * 0.445), int(W * 0.715)), (int(W * 0.445), int(W * 0.555)),
         (int(W * 0.365), int(W * 0.555))],
        fill=255,
    )
    img.paste(Image.new("RGBA", (W, W), bg), (0, 0), arrow)

    # Single red signal LED, ringed in the tile colour so it sits clear of the cloud.
    dot_cx, dot_cy = int(W * 0.815), int(W * 0.205)
    r_ring = int(W * 0.135)
    r_dot = int(W * 0.082)
    d.ellipse((dot_cx - r_ring, dot_cy - r_ring, dot_cx + r_ring, dot_cy + r_ring), fill=bg)
    d.ellipse((dot_cx - r_dot, dot_cy - r_dot, dot_cx + r_dot, dot_cy + r_dot), fill=red)

    return img.resize((size, size), Image.LANCZOS)


class TrayController:
    def __init__(
        self,
        on_show: Callable[[], None],
        on_sync_now: Callable[[], None],
        on_toggle_pause: Callable[[], None],
        on_quit: Callable[[], None],
        is_paused: Callable[[], bool],
    ):
        self._on_show = on_show
        self._on_sync_now = on_sync_now
        self._on_toggle_pause = on_toggle_pause
        self._on_quit = on_quit
        self._is_paused = is_paused
        self._icon = None
        self.available = False

    def start(self) -> bool:
        try:
            import pystray

            menu = pystray.Menu(
                pystray.MenuItem("Open Terabox Sync", lambda icon, item: self._safe(self._on_show), default=True),
                pystray.MenuItem(
                    lambda item: "Resume sync" if self._is_paused() else "Pause sync",
                    lambda icon, item: self._safe(self._on_toggle_pause),
                ),
                pystray.MenuItem("Sync now", lambda icon, item: self._safe(self._on_sync_now)),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit Terabox Sync", lambda icon, item: self._safe(self._on_quit)),
            )
            self._icon = pystray.Icon("TeraboxSync", make_icon_image(ICON_SIZE), "Terabox Sync", menu)
            self._icon.run_detached()
            self.available = True
            return True
        except Exception:
            self._icon = None
            self.available = False
            return False

    @staticmethod
    def _safe(fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception:
            pass

    def refresh(self) -> None:
        icon = self._icon
        if icon is None:
            return
        try:
            icon.update_menu()
        except Exception:
            pass

    def notify(self, title: str, message: str) -> None:
        icon = self._icon
        if icon is None:
            return
        try:
            icon.notify(message, title)
        except Exception:
            pass

    def stop(self) -> None:
        icon = self._icon
        self._icon = None
        if icon is not None:
            try:
                icon.visible = False
            except Exception:
                pass
            try:
                icon.stop()
            except Exception:
                pass
