"""Application runtime state persisted as JSON (pure Python, no GTK)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from picrandom.storage import load_json, save_json

DEFAULT_WINDOW_SIZE = (960, 640)
MIN_WINDOW_SIDE = 200
MAX_WINDOW_SIDE = 16384


def default_state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(
        os.path.expanduser("~"), ".local", "state"
    )
    return Path(base) / "picrandom"


def default_state_path() -> Path:
    return default_state_dir() / "state.json"


@dataclass
class State:
    # Files and directories opened last; they are opened again at startup.
    last_opened: list[str] = field(default_factory=list)
    media_fill_window: bool = False
    volume: float = 1.0
    # Size of the normal (not maximized, not fullscreen) window.
    window_width: int = DEFAULT_WINDOW_SIZE[0]
    window_height: int = DEFAULT_WINDOW_SIZE[1]
    window_maximized: bool = False

    @classmethod
    def from_dict(cls, data: object) -> "State":
        s = cls()
        if not isinstance(data, dict):
            return s
        last_opened = data.get("last_opened")
        if isinstance(last_opened, list):
            s.last_opened = [p for p in last_opened if isinstance(p, str) and p]
        for name in ("media_fill_window", "window_maximized"):
            flag = data.get(name)
            if isinstance(flag, bool):
                setattr(s, name, flag)
        for name in ("window_width", "window_height"):
            side = data.get(name)
            if isinstance(side, int) and not isinstance(side, bool):
                setattr(s, name, max(MIN_WINDOW_SIDE, min(MAX_WINDOW_SIDE, side)))
        volume = data.get("volume")
        if isinstance(volume, (int, float)) and not isinstance(volume, bool):
            s.volume = max(0.0, min(1.0, float(volume)))
        return s

    def to_dict(self) -> dict:
        return {
            "last_opened": list(self.last_opened),
            "media_fill_window": self.media_fill_window,
            "volume": self.volume,
            "window_width": self.window_width,
            "window_height": self.window_height,
            "window_maximized": self.window_maximized,
        }

    @classmethod
    def load(cls, path: Path | None = None) -> "State":
        path = path or default_state_path()
        return cls.from_dict(load_json(path))

    def save(self, path: Path | None = None) -> None:
        path = path or default_state_path()
        save_json(path, self.to_dict(), tmp_prefix=".state-")
