"""Persistent app configuration."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from .paths import config_path

# Human-pace presets.  "custom" keeps whatever numbers the user has typed.
PACE_PRESETS: dict[str, dict[str, float | int]] = {
    "gentle": {
        "upload_gap_min": 6.0,
        "upload_gap_max": 15.0,
        "op_delay_min": 1.5,
        "op_delay_max": 4.0,
        "batch_size": 5,
        "batch_break_min": 90.0,
        "batch_break_max": 240.0,
        "startup_delay": 45.0,
    },
    "balanced": {
        "upload_gap_min": 2.0,
        "upload_gap_max": 6.0,
        "op_delay_min": 0.6,
        "op_delay_max": 1.8,
        "batch_size": 8,
        "batch_break_min": 45.0,
        "batch_break_max": 120.0,
        "startup_delay": 20.0,
    },
    "brisk": {
        "upload_gap_min": 0.3,
        "upload_gap_max": 1.2,
        "op_delay_min": 0.15,
        "op_delay_max": 0.5,
        "batch_size": 20,
        "batch_break_min": 15.0,
        "batch_break_max": 40.0,
        "startup_delay": 5.0,
    },
}
PACE_PRESET_NAMES = ("gentle", "balanced", "brisk", "custom")
PACE_KEYS = (
    "upload_gap_min", "upload_gap_max",
    "op_delay_min", "op_delay_max",
    "batch_size", "batch_break_min", "batch_break_max",
    "startup_delay",
)

DEFAULTS: dict[str, Any] = {
    "local_root": "",
    "remote_base": "/TeraboxSync",
    "mirror_deletes": True,
    "ignore_patterns": "",  # newline/comma-separated globs, matched against name or relative path
    "minimize_to_tray": True,
    "start_with_windows": False,
    "visible_browser": False,
    "auto_sync": True,
    # --- human-like pacing (see PACE_PRESETS)
    "pace_preset": "balanced",
    "upload_gap_min": 2.0,
    "upload_gap_max": 6.0,
    "op_delay_min": 0.6,
    "op_delay_max": 1.8,
    "batch_size": 8,
    "batch_break_min": 45.0,
    "batch_break_max": 120.0,
    "startup_delay": 20.0,
    # --- watcher / retries / sign-in
    "watch_debounce_seconds": 1.6,
    "retry_base_seconds": 20.0,
    "retry_max_seconds": 300.0,
    "login_wait_minutes": 30,
}

# Keys the Settings dialog may change.
EDITABLE_KEYS = (
    "remote_base",
    "mirror_deletes",
    "ignore_patterns",
    "minimize_to_tray",
    "start_with_windows",
    "visible_browser",
    "auto_sync",
    "pace_preset",
    *PACE_KEYS,
    "watch_debounce_seconds",
    "retry_base_seconds",
    "retry_max_seconds",
    "login_wait_minutes",
)

BOOL_KEYS = ("mirror_deletes", "minimize_to_tray", "start_with_windows", "visible_browser", "auto_sync")

FLOAT_BOUNDS: dict[str, tuple[float, float]] = {
    "upload_gap_min": (0.0, 600.0),
    "upload_gap_max": (0.0, 600.0),
    "op_delay_min": (0.0, 120.0),
    "op_delay_max": (0.0, 120.0),
    "batch_break_min": (0.0, 3600.0),
    "batch_break_max": (0.0, 3600.0),
    "startup_delay": (0.0, 3600.0),
    "watch_debounce_seconds": (0.5, 120.0),
    "retry_base_seconds": (1.0, 600.0),
    "retry_max_seconds": (1.0, 7200.0),
}
INT_BOUNDS: dict[str, tuple[int, int]] = {
    "batch_size": (0, 500),
    "login_wait_minutes": (3, 240),
}
# min/max pairs: the maximum is never allowed to be lower than the minimum.
PAIR_KEYS = (
    ("upload_gap_min", "upload_gap_max"),
    ("op_delay_min", "op_delay_max"),
    ("batch_break_min", "batch_break_max"),
    ("retry_base_seconds", "retry_max_seconds"),
)


def normalize_remote_base(value: str) -> str:
    """Normalise a Terabox folder path: leading slash, no trailing slash."""
    raw = (value or "").strip().replace("\\", "/")
    parts = [p.strip() for p in raw.split("/") if p.strip() and p.strip() != "."]
    cleaned = []
    for part in parts:
        if part == "..":
            continue
        cleaned.append(part)
    if not cleaned:
        return "/TeraboxSync"
    return "/" + "/".join(cleaned)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class Config:
    def __init__(self, path: Path | None = None):
        self._path = path or config_path()
        self._lock = threading.RLock()
        self._data: dict[str, Any] = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                with self._lock:
                    for key in DEFAULTS:
                        if key in raw:
                            self._data[key] = raw[key]
        except FileNotFoundError:
            pass
        except Exception:
            # Corrupt config: keep defaults but do not crash the app.
            pass
        self._sanitize()

    def _sanitize(self) -> None:
        with self._lock:
            root = self._data.get("local_root") or ""
            self._data["local_root"] = str(root) if isinstance(root, (str, Path)) else ""
            self._data["remote_base"] = normalize_remote_base(str(self._data.get("remote_base") or ""))
            for key in BOOL_KEYS:
                self._data[key] = bool(self._data.get(key))
            preset = str(self._data.get("pace_preset") or "").strip().lower()
            self._data["pace_preset"] = preset if preset in PACE_PRESET_NAMES else "balanced"
            for key, (low, high) in FLOAT_BOUNDS.items():
                try:
                    num = float(self._data.get(key))
                except (TypeError, ValueError):
                    num = float(DEFAULTS[key])
                if num != num:  # NaN
                    num = float(DEFAULTS[key])
                self._data[key] = round(_clamp(num, low, high), 2)
            for key, (low, high) in INT_BOUNDS.items():
                try:
                    num_i = int(float(self._data.get(key)))
                except (TypeError, ValueError):
                    num_i = int(DEFAULTS[key])
                self._data[key] = int(_clamp(num_i, low, high))
            for low_key, high_key in PAIR_KEYS:
                if self._data[high_key] < self._data[low_key]:
                    self._data[high_key] = self._data[low_key]

    def save(self) -> None:
        with self._lock:
            payload = json.dumps(self._data, indent=2, ensure_ascii=False)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(self._path)

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(key, default)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._data)

    def update(self, values: dict[str, Any]) -> dict[str, Any]:
        """Update known keys, sanitise, persist, and return the new snapshot.

        Selecting a named pace preset fills every pace number from that preset;
        any pace numbers passed in the same call are applied afterwards, so the
        UI can send either a whole form or just ``{"pace_preset": "gentle"}``.
        """
        with self._lock:
            incoming = dict(values or {})
            preset = incoming.get("pace_preset")
            if isinstance(preset, str):
                preset = preset.strip().lower()
                if preset in PACE_PRESETS and preset != "custom":
                    for key, num in PACE_PRESETS[preset].items():
                        self._data[key] = num
                    # Preset numbers go in first; explicit values in `incoming` win below.
            for key, value in incoming.items():
                if key not in DEFAULTS:
                    continue
                if key == "remote_base":
                    value = normalize_remote_base(str(value))
                elif key in BOOL_KEYS:
                    value = bool(value)
                elif key == "pace_preset":
                    text = str(value or "").strip().lower()
                    value = text if text in PACE_PRESET_NAMES else "balanced"
                elif key in INT_BOUNDS:
                    try:
                        value = int(float(value))
                    except (TypeError, ValueError):
                        value = int(DEFAULTS[key])
                elif key in FLOAT_BOUNDS:
                    try:
                        value = float(value)
                    except (TypeError, ValueError):
                        value = float(DEFAULTS[key])
                else:
                    value = str(value) if value is not None else ""
                self._data[key] = value
            self._sanitize()
            self.save()
            return dict(self._data)
