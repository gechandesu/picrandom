"""Preferences dialog: slideshow options and hotkey remapping."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GObject, Gtk  # noqa: E402

from picrandom.i18n import N_, _  # noqa: E402
from picrandom.settings import (  # noqa: E402
    DEFAULT_HOTKEYS,
    MAX_SLIDE_SECONDS,
    MIN_SLIDE_SECONDS,
)

if TYPE_CHECKING:
    from picrandom.window import PicRandomWindow

# Untranslated titles (marked for extraction); translate with `_()` on use.
HOTKEY_TITLES = {
    "next": N_("Next file"),
    "prev": N_("Previous file"),
    "shuffle": N_("Shuffle queue"),
    "fullscreen": N_("Fullscreen"),
    "media_fill_window": N_("Fill window"),
    "play_pause": N_("Play / pause slideshow"),
    "video_toggle": N_("Play / pause video"),
}

COLOR_SCHEME_TITLES = {
    "default": N_("Default"),
    "light": N_("Light"),
    "dark": N_("Dark"),
}

_MODIFIER_KEYVALS = {
    Gdk.KEY_Shift_L, Gdk.KEY_Shift_R, Gdk.KEY_Control_L, Gdk.KEY_Control_R,
    Gdk.KEY_Alt_L, Gdk.KEY_Alt_R, Gdk.KEY_Meta_L, Gdk.KEY_Meta_R,
    Gdk.KEY_Super_L, Gdk.KEY_Super_R, Gdk.KEY_ISO_Level3_Shift,
    Gdk.KEY_Caps_Lock, Gdk.KEY_Num_Lock,
}


class PreferencesDialog(Adw.PreferencesDialog):
    def __init__(self, window: "PicRandomWindow") -> None:
        super().__init__()
        self._window = window
        self._settings = window.settings
        self._capturing: str | None = None
        self._capture_controller: Gtk.EventControllerKey | None = None
        self._hotkey_widgets: dict[str, tuple[Gtk.ShortcutLabel, Gtk.Button]] = {}

        self.set_title(_("Preferences"))
        page = Adw.PreferencesPage()
        self.add(page)

        # Appearance group: one row with a dropdown of colour schemes.
        appearance_group = Adw.PreferencesGroup(title=_("Appearance"))
        page.add(appearance_group)
        schemes = list(COLOR_SCHEME_TITLES)
        self._scheme_row = Adw.ComboRow(
            title=_("Color scheme"),
            model=Gtk.StringList.new([_(COLOR_SCHEME_TITLES[s]) for s in schemes]),
            selected=schemes.index(self._settings.color_scheme),
        )
        self._scheme_row.connect("notify::selected", self._on_scheme_changed)
        appearance_group.add(self._scheme_row)

        # Files group: an entry for a new pattern, then one row per pattern.
        self._files_group = Adw.PreferencesGroup(
            title=_("Exclude patterns"),
            description=_(
                "Files and folders to leave out, for example: *.gif, cache/, "
                "trips/**/*.png, ~/Pictures/private"
            ),
        )
        page.add(self._files_group)
        self._pattern_entry = Adw.EntryRow(title=_("Add pattern"), show_apply_button=True)
        self._pattern_entry.connect("apply", self._on_pattern_added)
        self._files_group.add(self._pattern_entry)
        for pattern in self._settings.exclude_patterns:
            self._add_pattern_row(pattern)

        # Navigation group.
        navigation_group = Adw.PreferencesGroup(title=_("Navigation"))
        page.add(navigation_group)
        self._scroll_row = Adw.SwitchRow(
            title=_("Switch files with the mouse wheel"),
            subtitle=_("If disabled, the mouse wheel zooms the current file"),
            active=self._settings.scroll_navigation,
        )
        self._scroll_row.connect("notify::active", self._on_scroll_nav_changed)
        navigation_group.add(self._scroll_row)

        self._remember_location_row = Adw.SwitchRow(
            title=_("Remember last opened location"),
            subtitle=_("Open the last used files or folder on launch"),
            active=self._settings.remember_last_location,
        )
        self._remember_location_row.connect("notify::active", self._on_remember_location_changed)
        navigation_group.add(self._remember_location_row)

        self._persist_queue_row = Adw.SwitchRow(
            title=_("Persist queue"),
            subtitle=_("Remember the queue order and position between launches"),
            active=self._settings.persist_queue,
        )
        self._persist_queue_row.connect("notify::active", self._on_persist_queue_changed)
        navigation_group.add(self._persist_queue_row)

        # Slideshow group.
        group = Adw.PreferencesGroup(title=_("Slideshow"))
        page.add(group)

        adjustment = Gtk.Adjustment(
            value=self._settings.slide_seconds,
            lower=MIN_SLIDE_SECONDS,
            upper=MAX_SLIDE_SECONDS,
            step_increment=0.1,
            page_increment=1.0,
        )
        self._seconds_row = Adw.SpinRow(
            title=_("Slide duration, s"),
            subtitle=_("Fractions of a second are allowed: 0.5 = 500 ms"),
            adjustment=adjustment,
            digits=2,
        )
        self._seconds_row.connect("notify::value", self._on_seconds_changed)
        group.add(self._seconds_row)

        self._loop_row = Adw.SwitchRow(
            title=_("Loop slideshow"),
            subtitle=_("If disabled, the slideshow stops at the end of the queue"),
            active=self._settings.loop_slideshow,
        )
        self._loop_row.connect("notify::active", self._on_loop_changed)
        group.add(self._loop_row)

        self._skip_row = Adw.SwitchRow(
            title=_("Skip videos in slideshow"),
            subtitle=_("Only images and GIFs are shown during the slideshow"),
            active=self._settings.skip_videos_in_slideshow,
        )
        self._skip_row.connect("notify::active", self._on_skip_changed)
        group.add(self._skip_row)

        self._skip_animated_row = Adw.SwitchRow(
            title=_("Skip animated images in slideshow"),
            subtitle=_("GIFs with a single frame are still shown"),
            active=self._settings.skip_animated_in_slideshow,
        )
        self._skip_animated_row.connect("notify::active", self._on_skip_animated_changed)
        group.add(self._skip_animated_row)

        # Video group.
        video_group = Adw.PreferencesGroup(title=_("Video"))
        page.add(video_group)

        self._autoplay_row = Adw.SwitchRow(
            title=_("Autoplay videos"),
            subtitle=_("Videos always play during the slideshow"),
            active=self._settings.autoplay_videos,
        )
        self._autoplay_row.connect("notify::active", self._on_autoplay_changed)
        video_group.add(self._autoplay_row)

        self._loop_video_row = Adw.SwitchRow(
            title=_("Loop video"),
            subtitle=_("Videos play once during the slideshow"),
            active=self._settings.loop_video,
        )
        self._loop_video_row.connect("notify::active", self._on_loop_video_changed)
        video_group.add(self._loop_video_row)

        self._sound_row = Adw.SwitchRow(
            title=_("Play videos with sound"),
            subtitle=_("Unmuting a video in the player lasts until the app is closed"),
            active=self._settings.video_sound,
        )
        self._sound_row.connect("notify::active", self._on_sound_changed)
        video_group.add(self._sound_row)

        self._slideshow_sound_row = Adw.SwitchRow(
            title=_("Play videos with sound during slideshow"),
            active=self._settings.video_sound_in_slideshow,
        )
        self._slideshow_sound_row.connect("notify::active", self._on_slideshow_sound_changed)
        video_group.add(self._slideshow_sound_row)
        # Videos are never played in a slideshow that skips them.
        self._skip_row.bind_property(
            "active",
            self._slideshow_sound_row,
            "sensitive",
            GObject.BindingFlags.INVERT_BOOLEAN | GObject.BindingFlags.SYNC_CREATE,
        )

        # Desktop integration group.
        desktop_group = Adw.PreferencesGroup(title=_("Desktop integration"))
        page.add(desktop_group)

        self._mpris_row = Adw.SwitchRow(
            title=_("Media Controls (MPRIS)"),
            subtitle=_("Play/pause starts and stops the slideshow; previous/next switch files"),
            active=self._settings.mpris_enabled,
        )
        self._mpris_row.connect("notify::active", self._on_mpris_changed)
        desktop_group.add(self._mpris_row)

        # Hotkeys group.
        keys_group = Adw.PreferencesGroup(
            title=_("Keyboard shortcuts"),
            description=_("Click “Change”, then press the new key. Esc cancels."),
        )
        reset = Gtk.Button(label=_("Reset"))
        reset.add_css_class("flat")
        reset.set_valign(Gtk.Align.CENTER)
        reset.connect("clicked", self._on_reset_hotkeys)
        keys_group.set_header_suffix(reset)
        page.add(keys_group)

        for action, title in HOTKEY_TITLES.items():
            row = Adw.ActionRow(title=_(title))
            label = Gtk.ShortcutLabel(accelerator=self._settings.hotkeys[action])
            label.set_valign(Gtk.Align.CENTER)
            button = Gtk.Button(label=_("Change"))
            button.set_valign(Gtk.Align.CENTER)
            button.connect("clicked", self._on_change_clicked, action)
            row.add_suffix(label)
            row.add_suffix(button)
            keys_group.add(row)
            self._hotkey_widgets[action] = (label, button)

        self.connect("closed", lambda _d: self._stop_capture())

    # -- slideshow options --------------------------------------------------

    def _save(self, sound_changed: bool = False) -> None:
        self._settings.save()
        self._window.settings_changed(sound_changed=sound_changed)

    def _on_scheme_changed(self, row: Adw.ComboRow, _pspec) -> None:
        schemes = list(COLOR_SCHEME_TITLES)
        index = row.get_selected()
        if index >= len(schemes):
            return
        scheme = schemes[index]
        if scheme == self._settings.color_scheme:
            return
        self._settings.color_scheme = scheme
        self._save()

    def _on_scroll_nav_changed(self, row: Adw.SwitchRow, _pspec) -> None:
        self._settings.scroll_navigation = row.get_active()
        self._save()

    def _on_remember_location_changed(self, row: Adw.SwitchRow, _pspec) -> None:
        self._settings.remember_last_location = row.get_active()
        self._save()
        self._window.session.settings_changed()

    def _on_persist_queue_changed(self, row: Adw.SwitchRow, _pspec) -> None:
        self._settings.persist_queue = row.get_active()
        self._save()
        self._window.session.settings_changed()

    def _on_skip_changed(self, row: Adw.SwitchRow, _pspec) -> None:
        self._settings.skip_videos_in_slideshow = row.get_active()
        self._save()

    def _on_skip_animated_changed(self, row: Adw.SwitchRow, _pspec) -> None:
        self._settings.skip_animated_in_slideshow = row.get_active()
        self._save()

    def _on_autoplay_changed(self, row: Adw.SwitchRow, _pspec) -> None:
        self._settings.autoplay_videos = row.get_active()
        self._save()

    def _add_pattern_row(self, pattern: str) -> None:
        row = Adw.ActionRow(use_markup=False, title=pattern)
        button = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text=_("Remove"))
        button.add_css_class("flat")
        button.set_valign(Gtk.Align.CENTER)
        button.connect("clicked", self._on_pattern_removed, row, pattern)
        row.add_suffix(button)
        self._files_group.add(row)

    def _on_pattern_added(self, entry: Adw.EntryRow) -> None:
        pattern = entry.get_text().strip()
        entry.set_text("")
        if not pattern or pattern in self._settings.exclude_patterns:
            return
        self._settings.exclude_patterns.append(pattern)
        self._add_pattern_row(pattern)
        self._save()

    def _on_pattern_removed(self, _button, row: Adw.ActionRow, pattern: str) -> None:
        self._settings.exclude_patterns.remove(pattern)
        self._files_group.remove(row)
        self._save()

    def _on_mpris_changed(self, row: Adw.SwitchRow, _pspec) -> None:
        self._settings.mpris_enabled = row.get_active()
        self._save()

    def _on_loop_video_changed(self, row: Adw.SwitchRow, _pspec) -> None:
        self._settings.loop_video = row.get_active()
        self._save()

    def _on_sound_changed(self, row: Adw.SwitchRow, _pspec) -> None:
        self._settings.video_sound = row.get_active()
        self._save(sound_changed=True)

    def _on_slideshow_sound_changed(self, row: Adw.SwitchRow, _pspec) -> None:
        self._settings.video_sound_in_slideshow = row.get_active()
        self._save(sound_changed=True)

    def _on_seconds_changed(self, row: Adw.SpinRow, _pspec) -> None:
        self._settings.slide_seconds = round(row.get_value(), 3)
        self._save()

    def _on_loop_changed(self, row: Adw.SwitchRow, _pspec) -> None:
        self._settings.loop_slideshow = row.get_active()
        self._save()

    # -- hotkeys ------------------------------------------------------------

    def _set_hotkey(self, action: str, accel: str) -> None:
        self._settings.hotkeys[action] = accel
        self._hotkey_widgets[action][0].set_accelerator(accel)

    def _on_reset_hotkeys(self, _button) -> None:
        self._stop_capture()
        for action, accel in DEFAULT_HOTKEYS.items():
            self._set_hotkey(action, accel)
        self._save()

    def _on_change_clicked(self, _button, action: str) -> None:
        if self._capturing == action:
            self._stop_capture()
            return
        self._stop_capture()
        self._capturing = action
        self._hotkey_widgets[action][1].set_label(_("Press a key…"))
        controller = Gtk.EventControllerKey()
        controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        controller.connect("key-pressed", self._on_capture_key)
        self.add_controller(controller)
        self._capture_controller = controller

    def _stop_capture(self) -> None:
        if self._capture_controller is not None:
            self.remove_controller(self._capture_controller)
            self._capture_controller = None
        if self._capturing is not None:
            self._hotkey_widgets[self._capturing][1].set_label(_("Change"))
            self._capturing = None

    def _on_capture_key(self, _controller, keyval: int, _keycode: int, state: Gdk.ModifierType) -> bool:
        if keyval in _MODIFIER_KEYVALS:
            return True
        action = self._capturing
        if action is None:
            return False
        if keyval == Gdk.KEY_Escape and not (state & Gtk.accelerator_get_default_mod_mask()):
            self._stop_capture()
            return True
        mods = state & Gtk.accelerator_get_default_mod_mask()
        accel = Gtk.accelerator_name(keyval, mods)
        for other, current in self._settings.hotkeys.items():
            if other != action and current == accel:
                self.add_toast(
                    Adw.Toast(
                        title=_("Key is already assigned to: {action}").format(
                            action=_(HOTKEY_TITLES[other])
                        )
                    )
                )
                return True
        self._stop_capture()
        self._set_hotkey(action, accel)
        self._save()
        return True
