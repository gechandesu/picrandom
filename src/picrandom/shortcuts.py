"""Keyboard shortcuts help dialog."""

from __future__ import annotations

import gi

gi.require_version("Adw", "1")
from gi.repository import Adw  # noqa: E402

from picrandom.i18n import N_, _  # noqa: E402
from picrandom.preferences import HOTKEY_TITLES  # noqa: E402
from picrandom.settings import DEFAULT_HOTKEYS, Settings  # noqa: E402

# Shortcuts that cannot be remapped: (untranslated title, accelerator).
FIXED_SHORTCUTS = {
    N_("New window"): "<Control>n",
    N_("Open directory"): "<Control>o",
    N_("Open files"): "<Control><Shift>o",
    N_("Rescan files"): "<Control>r",
    N_("Leave fullscreen"): "Escape",
    N_("Preferences"): "<Control>comma",
    N_("Keyboard shortcuts"): "<Control>F1",
    N_("Quit"): "<Control>q",
}

ZOOM_SHORTCUTS = {
    N_("Zoom in"): "<Control>plus",
    N_("Zoom out"): "<Control>minus",
    N_("Reset zoom"): "<Control>0",
}

# Untranslated section title -> configurable hotkey names shown in it.
_CONFIGURABLE_SECTIONS = {
    N_("Navigation"): ("prev", "next", "shuffle"),
    N_("Slideshow"): ("play_pause",),
    N_("Video"): ("video_toggle",),
}


def _item(title: str, accelerator: str) -> Adw.ShortcutsItem:
    return Adw.ShortcutsItem.new(title, accelerator)


def build_shortcuts_dialog(settings: Settings) -> Adw.ShortcutsDialog:
    """Describe all active shortcuts, using the user's current key bindings."""
    dialog = Adw.ShortcutsDialog()

    for section_title, names in _CONFIGURABLE_SECTIONS.items():
        section = Adw.ShortcutsSection.new(_(section_title))
        for name in names:
            accel = settings.hotkeys.get(name) or DEFAULT_HOTKEYS[name]
            section.add(_item(_(HOTKEY_TITLES[name]), accel))
        dialog.add(section)

    zoom_section = Adw.ShortcutsSection.new(_("Zoom"))
    for title, accel in ZOOM_SHORTCUTS.items():
        zoom_section.add(_item(_(title), accel))
    dialog.add(zoom_section)

    window_section = Adw.ShortcutsSection.new(_("Window"))
    for name in ("fullscreen", "media_fill_window"):
        accel = settings.hotkeys.get(name) or DEFAULT_HOTKEYS[name]
        window_section.add(_item(_(HOTKEY_TITLES[name]), accel))
    for title, accel in FIXED_SHORTCUTS.items():
        window_section.add(_item(_(title), accel))
    dialog.add(window_section)
    return dialog
