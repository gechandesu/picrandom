"""Application settings persisted as JSON (pure Python, no GTK)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from picrandom.storage import load_json, save_json

MIN_SLIDE_SECONDS = 0.05
MAX_SLIDE_SECONDS = 3600.0

# Action name -> accelerator string in Gtk format.
DEFAULT_HOTKEYS: dict[str, str] = {
    "next": "Right",
    "prev": "Left",
    "shuffle": "<Control>e",
    "fullscreen": "f",
    "media_fill_window": "c",
    "play_pause": "space",
    "video_toggle": "p",
}

COLOR_SCHEMES = ("default", "light", "dark")


def default_config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config"
    )
    return Path(base) / "picrandom" / "settings.json"


def _clamp_seconds(value: float) -> float:
    return max(MIN_SLIDE_SECONDS, min(MAX_SLIDE_SECONDS, value))


@dataclass
class Settings:
    slide_seconds: float = 5.0
    loop_slideshow: bool = True
    skip_videos_in_slideshow: bool = False
    skip_animated_in_slideshow: bool = False
    autoplay_videos: bool = True
    exclude_patterns: list[str] = field(default_factory=list)
    loop_video: bool = False
    video_sound: bool = False
    video_sound_in_slideshow: bool = False
    mpris_enabled: bool = False
    scroll_navigation: bool = False
    remember_last_location: bool = True
    persist_queue: bool = False
    color_scheme: str = "default"
    hotkeys: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_HOTKEYS))

    @classmethod
    def from_dict(cls, data: object) -> "Settings":
        s = cls()
        if not isinstance(data, dict):
            return s
        secs = data.get("slide_seconds")
        if isinstance(secs, (int, float)) and not isinstance(secs, bool):
            s.slide_seconds = _clamp_seconds(float(secs))
        loop = data.get("loop_slideshow")
        if isinstance(loop, bool):
            s.loop_slideshow = loop
        for name in (
            "skip_videos_in_slideshow",
            "skip_animated_in_slideshow",
            "autoplay_videos",
            "loop_video",
            "video_sound",
            "video_sound_in_slideshow",
            "mpris_enabled",
            "scroll_navigation",
            "remember_last_location",
            "persist_queue",
        ):
            flag = data.get(name)
            if isinstance(flag, bool):
                setattr(s, name, flag)
        patterns = data.get("exclude_patterns")
        if isinstance(patterns, list):
            cleaned = [p.strip() for p in patterns if isinstance(p, str) and p.strip()]
            s.exclude_patterns = list(dict.fromkeys(cleaned))  # without duplicates
        scheme = data.get("color_scheme")
        if scheme in COLOR_SCHEMES:
            s.color_scheme = scheme
        hotkeys = data.get("hotkeys")
        if isinstance(hotkeys, dict):
            for action in DEFAULT_HOTKEYS:
                value = hotkeys.get(action)
                if isinstance(value, str) and value:
                    s.hotkeys[action] = value
            # A factory binding owns its key, so an older binding of another
            # action to the same accelerator is reset. "Play / pause" took
            # over Space from the previous slideshow keys; "Shuffle queue"
            # owns Ctrl+E the same way.
            for owner in ("play_pause", "shuffle"):
                owned = DEFAULT_HOTKEYS[owner]
                if s.hotkeys[owner] == owned:
                    for action, accel in s.hotkeys.items():
                        if action != owner and accel == owned:
                            s.hotkeys[action] = DEFAULT_HOTKEYS[action]
        return s

    def to_dict(self) -> dict:
        return {
            "slide_seconds": self.slide_seconds,
            "loop_slideshow": self.loop_slideshow,
            "skip_videos_in_slideshow": self.skip_videos_in_slideshow,
            "skip_animated_in_slideshow": self.skip_animated_in_slideshow,
            "autoplay_videos": self.autoplay_videos,
            "exclude_patterns": list(self.exclude_patterns),
            "loop_video": self.loop_video,
            "video_sound": self.video_sound,
            "video_sound_in_slideshow": self.video_sound_in_slideshow,
            "mpris_enabled": self.mpris_enabled,
            "scroll_navigation": self.scroll_navigation,
            "remember_last_location": self.remember_last_location,
            "persist_queue": self.persist_queue,
            "color_scheme": self.color_scheme,
            "hotkeys": dict(self.hotkeys),
        }

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or default_config_path()
        return cls.from_dict(load_json(path))

    def save(self, path: Path | None = None) -> None:
        path = path or default_config_path()
        save_json(path, self.to_dict(), tmp_prefix=".settings-")
