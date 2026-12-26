"""Main application window."""

from __future__ import annotations

import os
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from picrandom.i18n import _  # noqa: E402
from picrandom.media_view import MediaView, is_touch  # noqa: E402
from picrandom.preferences import PreferencesDialog  # noqa: E402
from picrandom.queue import MediaQueue, QueueSnapshot  # noqa: E402
from picrandom.scanner import (  # noqa: E402
    GIF_EXTENSIONS,
    IMAGE_EXTENSIONS,
    VIDEO_EXTENSIONS,
    MediaKind,
    classify,
    collect_media,
    is_animated,
)
from picrandom.session import Session  # noqa: E402
from picrandom.settings import DEFAULT_HOTKEYS, Settings  # noqa: E402
from picrandom.shortcuts import build_shortcuts_dialog  # noqa: E402
from picrandom.slideshow import Slideshow  # noqa: E402
from picrandom.state import State  # noqa: E402

FULLSCREEN_REVEAL_ZONE = 6
FULLSCREEN_HIDE_ZONE = 80
CURSOR_HIDE_DELAY_MS = 2000
STATE_SAVE_DELAY_MS = 500
QUEUE_SAVE_DELAY_MS = 500

CSS = b"""
.picrandom-view { background-color: black; }
.picrandom-view button.osd { background-color: rgba(70, 70, 70, 0.85); color: white; }
.picrandom-view button.osd:hover { background-color: rgba(110, 110, 110, 0.9); }
.picrandom-view button.osd.flat { background: none; }
.picrandom-view button.osd.flat:hover { background-color: rgba(255, 255, 255, 0.15); }
.picrandom-view button.picrandom-active { color: @accent_color; }
.picrandom-controls { padding: 6px 12px; border-radius: 14px; background-color: rgba(30, 30, 30, 0.85); }
.picrandom-error { color: white; padding: 24px; }
headerbar.picrandom-fullscreen-header {
    background: linear-gradient(to bottom, rgba(0, 0, 0, 0.6), rgba(0, 0, 0, 0));
    box-shadow: none;
}
headerbar.picrandom-fullscreen-header windowtitle,
headerbar.picrandom-fullscreen-header button,
headerbar.picrandom-fullscreen-header menubutton > button {
    color: white;
}
headerbar.picrandom-fullscreen-header button:hover,
headerbar.picrandom-fullscreen-header menubutton > button:hover {
    background-color: rgba(255, 255, 255, 0.15);
}
headerbar.picrandom-fullscreen-header button:active,
headerbar.picrandom-fullscreen-header button:checked,
headerbar.picrandom-fullscreen-header menubutton > button:active,
headerbar.picrandom-fullscreen-header menubutton > button:checked {
    background-color: rgba(255, 255, 255, 0.25);
}
"""

# Hotkey action name -> window action it triggers.
HOTKEY_ACTIONS = {
    "next": "win.next",
    "prev": "win.prev",
    "shuffle": "win.randomize",
    "fullscreen": "win.fullscreen",
    "media_fill_window": "win.fill-window",
    "play_pause": "win.play",
    "video_toggle": "win.video-toggle",
}


# Accelerators that are not configurable.
FIXED_ACCELS = {
    "app.new-window": ["<Control>n"],
    "win.open": ["<Control>o"],
    "win.open-files": ["<Control><Shift>o"],
    "win.rescan": ["<Control>r"],
    "win.preferences": ["<Control>comma"],
    "win.shortcuts": ["<Control>F1"],
    "win.leave-fullscreen": ["Escape"],
    # "equal" is the unshifted plus key on many layouts.
    "win.zoom-in": ["<Control>plus", "<Control>equal", "<Control>KP_Add"],
    "win.zoom-out": ["<Control>minus", "<Control>KP_Subtract"],
    "win.zoom-reset": ["<Control>0", "<Control>KP_0"],
}

_css_installed = False


def _setup_display_resources() -> None:
    """Install CSS and the bundled icon search path once per process."""
    global _css_installed
    if _css_installed:
        return
    display = Gdk.Display.get_default()
    if display is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_display(
        display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
    _css_installed = True


class PicRandomWindow(Adw.ApplicationWindow):
    def __init__(
        self,
        app: Adw.Application,
        settings: Settings,
        state: State,
        session: Session,
        sources: list[str] | None = None,
    ) -> None:
        super().__init__(application=app, title="PicRandom")
        _setup_display_resources()
        self.settings = settings
        self.state = state
        self.session = session
        self.queue = MediaQueue()
        self._scan_token = 0
        self._scan_excludes: list[str] = []  # patterns used by the latest scan
        # Files and directories the queue is built from (absolute paths).
        self._sources: list[str] = []
        self._loading = False
        self._hotkeys_enabled = True
        self._prefs_open = False
        self._shortcuts_open = False
        self._video_paused_by_menu = False
        # Mute state chosen by the user during this session (None: follow settings).
        self._session_muted: bool | None = None
        self._cursor_source = 0
        self._last_pointer: tuple[float, float] | None = None
        self._save_source = 0
        self._queue_save_source = 0
        self._file_actions: list[Gio.SimpleAction] = []
        # State of this window outside fullscreen, restored when leaving it.
        self._normal_size = (state.window_width, state.window_height)
        self._normal_maximized = state.window_maximized
        self.set_default_size(*self._normal_size)
        if self._normal_maximized:
            self.maximize()

        self.slideshow = Slideshow(self._advance, self._on_slideshow_running)
        self.slideshow.interval_seconds = settings.slide_seconds

        self._build_actions()
        self._build_ui()
        self.apply_hotkeys()
        self.connect("close-request", self._on_close_request)
        self.connect("notify::fullscreened", self._on_fullscreened)
        # GTK keeps the default size in sync with the size of a normal window.
        for prop in ("default-width", "default-height", "maximized"):
            self.connect(f"notify::{prop}", self._on_window_state_changed)

        # Paths given on the command line replace the remembered ones.
        if sources:
            self.open_sources(sources)
        else:
            remembered = state.last_opened if settings.remember_last_location else []
            self.open_sources(remembered, restore=True)

    # -- construction -------------------------------------------------------

    def _build_actions(self) -> None:
        def add(name: str, callback) -> Gio.SimpleAction:
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p: callback())
            self.add_action(action)
            return action

        add("open", self.choose_directory)
        add("open-files", self.choose_files)
        add("randomize", self.randomize)
        add("play", self.toggle_slideshow)
        self._rescan_action = add("rescan", self.rescan)
        self._flush_action = add("flush-queue", self.flush_queue)
        self._set_sources([])
        add("video-toggle", self.toggle_video)
        add("next", self.go_next)
        add("prev", self.go_prev)
        add("fullscreen", self.toggle_fullscreen)
        add("leave-fullscreen", self.leave_fullscreen)
        add("fill-window", self.toggle_fill_window)
        # The media view is created after the actions.
        add("zoom-in", lambda: self.media_view.zoom_in())
        add("zoom-out", lambda: self.media_view.zoom_out())
        add("zoom-reset", lambda: self.media_view.zoom_reset())
        add("preferences", self.show_preferences)
        add("shortcuts", self.show_shortcuts)
        # Context menu actions for the current file.
        self._file_actions = [
            add("open-with", self.open_with),
            add("open-location", self.open_location),
            add("copy-path", self.copy_path),
        ]
        self._update_file_actions()

    def _build_ui(self) -> None:
        self.toolbar_view = Adw.ToolbarView()
        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_child(self.toolbar_view)
        self.set_content(self.toast_overlay)

        self.header = header = Adw.HeaderBar()
        self.window_title = Adw.WindowTitle(title="PicRandom", subtitle="")
        header.set_title_widget(self.window_title)

        open_button = Gtk.Button(icon_name="document-open-symbolic")
        open_button.set_action_name("win.open")
        open_button.set_tooltip_text(_("Open directory"))
        header.pack_start(open_button)

        random_button = Gtk.Button(icon_name="media-playlist-shuffle-symbolic")
        random_button.set_action_name("win.randomize")
        random_button.set_tooltip_text(_("Shuffle queue"))
        header.pack_start(random_button)

        self.play_button = Gtk.Button(icon_name="media-playback-start-symbolic")
        self.play_button.set_action_name("win.play")
        self.play_button.set_tooltip_text(_("Start slideshow"))
        header.pack_start(self.play_button)

        menu = Gio.Menu()
        window_section = Gio.Menu()
        window_section.append(_("New Window"), "app.new-window")
        menu.append_section(None, window_section)
        files_section = Gio.Menu()
        files_section.append(_("Open directory…"), "win.open")
        files_section.append(_("Open files…"), "win.open-files")
        files_section.append(_("Rescan files"), "win.rescan")
        menu.append_section(None, files_section)
        queue_section = Gio.Menu()
        queue_section.append(_("Flush queue"), "win.flush-queue")
        menu.append_section(None, queue_section)
        app_section = Gio.Menu()
        app_section.append(_("Preferences"), "win.preferences")
        app_section.append(_("Keyboard Shortcuts"), "win.shortcuts")
        app_section.append(_("About PicRandom"), "app.about")
        menu.append_section(None, app_section)
        self.menu_button = menu_button = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu)
        menu_button.set_primary(True)
        menu_button.set_tooltip_text(_("Main menu"))
        header.pack_end(menu_button)

        self.fullscreen_button = Gtk.Button(icon_name="view-fullscreen-symbolic")
        self.fullscreen_button.set_action_name("win.fullscreen")
        self.fullscreen_button.set_tooltip_text(_("Fullscreen"))
        header.pack_end(self.fullscreen_button)

        self.fill_button = Gtk.ToggleButton(icon_name="dashed-square-symbolic")
        self.fill_button.set_tooltip_text(_("Fill window"))
        self.fill_button.connect("toggled", self._on_fill_button_toggled)
        header.pack_end(self.fill_button)

        self.toolbar_view.add_top_bar(header)

        self.empty_page = Adw.StatusPage(
            icon_name="folder-pictures-symbolic",
            title=_("Choose a directory"),
            description=_("Open a folder with images, GIFs and videos"),
        )
        open_cta = Gtk.Button(label=_("Open directory"))
        open_cta.add_css_class("suggested-action")
        open_cta.add_css_class("pill")
        open_cta.set_halign(Gtk.Align.CENTER)
        open_cta.set_action_name("win.open")
        self.empty_page.set_child(open_cta)

        self.media_view = MediaView()
        self.media_view.connect("video-finished", lambda _v: self.slideshow.item_finished())
        self.media_view.connect("loop-changed", self._on_user_loop)
        self.media_view.connect("muted-changed", self._on_user_muted)
        self.media_view.connect("volume-changed", self._on_user_volume)
        self.media_view.connect("context-menu-visible", self._on_context_menu_visible)
        self.media_view.connect("scroll-step", self._on_scroll_step)
        self.media_view.connect("swiped", self._on_swiped)
        self.media_view.connect("touch-controls", self._on_touch_controls)
        self._apply_view_settings()

        self.stack = Gtk.Stack()
        self.stack.add_named(self.empty_page, "empty")
        self.stack.add_named(self.media_view, "media")
        self.toolbar_view.set_content(self.stack)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_toolbar_motion)
        self.toolbar_view.add_controller(motion)

        # Zooming out past the window size lasts while the key is held. The
        # release is not delivered if the window loses the focus meanwhile.
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-released", lambda *_: self.media_view.zoom_released())
        self.add_controller(keys)
        self.connect("notify::is-active", lambda *_: self.media_view.zoom_released())

    # -- hotkeys ------------------------------------------------------------

    def apply_hotkeys(self) -> None:
        """Install accelerators from settings (or remove them when disabled)."""
        app = self.get_application()
        if app is None:
            return
        # The accelerators are application-wide: they stay off while any window
        # shows a modal dialog.
        enabled = self._hotkeys_enabled and all(
            w.hotkeys_enabled for w in app.windows() if w is not self
        )
        for key, action in HOTKEY_ACTIONS.items():
            if enabled:
                accel = self.settings.hotkeys.get(key) or DEFAULT_HOTKEYS[key]
                app.set_accels_for_action(action, [accel])
            else:
                app.set_accels_for_action(action, [])
        for action, accels in FIXED_ACCELS.items():
            app.set_accels_for_action(action, accels if enabled else [])

    @property
    def hotkeys_enabled(self) -> bool:
        return self._hotkeys_enabled

    def set_hotkeys_enabled(self, enabled: bool) -> None:
        self._hotkeys_enabled = enabled
        self.apply_hotkeys()

    # -- loading ------------------------------------------------------------

    def _initial_dialog_folder(self) -> str | None:
        """Folder of what is open in this window or, failing that, was open last."""
        for path in [*self._sources, *self.state.last_opened]:
            folder = path if os.path.isdir(path) else os.path.dirname(path)
            if os.path.isdir(folder):
                return folder
        return None

    def choose_directory(self) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title(_("Open directory"))
        folder = self._initial_dialog_folder()
        if folder:
            dialog.set_initial_folder(Gio.File.new_for_path(folder))

        def done(dlg, result):
            try:
                folder = dlg.select_folder_finish(result)
            except GLib.Error:
                return  # dismissed
            path = folder.get_path()
            if path:
                self.open_sources([path])

        dialog.select_folder(self, None, done)

    def choose_files(self) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title(_("Open files"))
        folder = self._initial_dialog_folder()
        if folder:
            dialog.set_initial_folder(Gio.File.new_for_path(folder))
        media_filter = Gtk.FileFilter()
        media_filter.set_name(_("Images, GIFs and videos"))
        for ext in sorted(IMAGE_EXTENSIONS | GIF_EXTENSIONS | VIDEO_EXTENSIONS):
            media_filter.add_suffix(ext.removeprefix("."))
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(media_filter)
        dialog.set_filters(filters)
        dialog.set_default_filter(media_filter)

        def done(dlg, result):
            try:
                files = dlg.open_multiple_finish(result)
            except GLib.Error:
                return  # dismissed
            paths = [path for file in files if (path := file.get_path())]
            if paths:
                self.open_sources(paths)

        dialog.open_multiple(self, None, done)

    def _set_sources(self, sources: list[str]) -> None:
        self._sources = sources
        self._rescan_action.set_enabled(bool(sources))
        self._flush_action.set_enabled(bool(sources))

    def _reset_media(self) -> None:
        """Stop everything and empty the queue; a scan in progress is dropped."""
        self._cancel_queue_save()
        self._scan_token += 1
        self._loading = False
        self.slideshow.stop()
        self.media_view.clear()
        self.queue.set_items([])
        self._set_sources([])

    def open_sources(self, sources: list[str], restore: bool = False) -> None:
        """Replace the queue with media from the given files and directories.

        They become the session that is saved for the next launch. With
        `restore` they come from the saved session itself, which then stays
        with the window that owns it, if there is one.
        """
        sources = list(dict.fromkeys(os.path.abspath(path) for path in sources))
        owner = self.session.owner
        if owner is not None:
            owner.save_queue_state()  # its delayed save may be pending
        self._reset_media()
        if not any(os.path.exists(path) for path in sources):
            self.session.release(self)
            self._show_nothing_open()
            return
        if owner is None or not restore:
            self.session.opened(self, sources)
        self._set_sources(sources)
        self._loading = True
        token = self._scan_token
        self._show_empty(
            _("Scanning…"),
            GLib.filename_display_name(sources[0])
            if len(sources) == 1
            else _("Reading the selected files and folders"),
        )
        excludes = self._scan_excludes = list(self.settings.exclude_patterns)

        def worker() -> None:
            files = collect_media(sources, exclude_patterns=excludes)
            GLib.idle_add(self._on_scanned, token, files)

        threading.Thread(target=worker, daemon=True).start()

    def _fill_queue(self, files: list[str]) -> None:
        """Show `files` in the saved order if there is one, otherwise shuffled."""
        saved = self.session.saved_queue(self._sources)
        if saved is not None:
            self.queue.restore(saved.items, saved.index)
            self.queue.refresh(files)
        else:
            self.queue.set_items(files)

    def _on_scanned(self, token: int, files: list[str]) -> bool:
        if token != self._scan_token:
            return GLib.SOURCE_REMOVE
        self._loading = False
        self._fill_queue(files)
        if not files:
            self._show_no_media()
        else:
            self.show_current()
        self._rescan_if_excludes_changed()  # they may have changed during the scan
        return GLib.SOURCE_REMOVE

    def _rescan_if_excludes_changed(self) -> None:
        if self.settings.exclude_patterns != self._scan_excludes:
            self.rescan()

    def rescan(self) -> None:
        """Re-read the current sources: drop vanished files, add new ones."""
        sources = self._sources
        if self._loading or not any(os.path.exists(path) for path in sources):
            return
        self._scan_token += 1
        token = self._scan_token
        excludes = self._scan_excludes = list(self.settings.exclude_patterns)

        def worker() -> None:
            files = collect_media(sources, exclude_patterns=excludes)
            GLib.idle_add(self._on_rescanned, token, files)

        threading.Thread(target=worker, daemon=True).start()

    def _on_rescanned(self, token: int, files: list[str]) -> bool:
        if token != self._scan_token:
            return GLib.SOURCE_REMOVE
        if len(self.queue) == 0:
            # The files may be back after their disk was mounted again.
            self._fill_queue(files)
            changed = True
        else:
            changed = self.queue.refresh(files)
        if len(self.queue) == 0:
            self.slideshow.stop()
            self.media_view.clear()
            self._show_no_media()
        elif changed or self.stack.get_visible_child_name() != "media":
            self.show_current()
        else:
            # The current file stays on screen; only the counter may change.
            self.media_view.set_nav_allowed(len(self.queue) > 1)
            self._update_subtitle()
            self._notify_mpris()
        self._schedule_queue_save()
        self.toast(_("Media queue refreshed"))
        return GLib.SOURCE_REMOVE

    def flush_queue(self) -> None:
        """Empty the window and forget the saved session (see `Session.flush`)."""
        self._reset_media()
        self.session.flush(self)
        self._show_nothing_open()
        self.toast(_("Queue flushed"))

    def _show_nothing_open(self) -> None:
        self._show_empty(
            _("Choose a directory"), _("Open a folder with images, GIFs and videos")
        )

    def _show_no_media(self) -> None:
        if len(self._sources) == 1 and os.path.isdir(self._sources[0]):
            message = _("No images or videos found in {directory}").format(
                directory=GLib.filename_display_name(self._sources[0])
            )
        else:
            message = _("No images or videos found in the selected files and folders")
        self._show_empty(_("No media files"), message)

    def _show_empty(self, title: str, description: str) -> None:
        self.empty_page.set_title(title)
        self.empty_page.set_description(GLib.markup_escape_text(description))
        self.stack.set_visible_child_name("empty")
        self.window_title.set_subtitle("")
        self._update_file_actions()
        self._notify_mpris()

    def _update_subtitle(self) -> None:
        name = GLib.filename_display_name(os.path.basename(self.queue.current))
        self.window_title.set_subtitle(f"{name} — {self.queue.index + 1} / {len(self.queue)}")

    def current_media_path(self) -> str | None:
        """Path of the file being shown, or None if no media is shown."""
        if self.stack.get_visible_child_name() != "media":
            return None
        return self.queue.current

    def _notify_mpris(self) -> None:
        """Tell the MPRIS service that this window's state changed."""
        app = self.get_application()
        if app is not None:
            app.mpris_refresh(self)

    def _update_file_actions(self) -> None:
        enabled = self.queue.current is not None and (
            not hasattr(self, "stack") or self.stack.get_visible_child_name() == "media"
        )
        for action in self._file_actions:
            action.set_enabled(enabled)

    # -- showing media ------------------------------------------------------

    def show_current(self) -> None:
        path = self.queue.current
        if path is None:
            return
        self.stack.set_visible_child_name("media")
        self._update_file_actions()
        self.media_view.set_nav_allowed(len(self.queue) > 1)
        self._apply_audio()
        self.media_view.show_media(path)
        if self.slideshow.running and self.media_view.is_video and not self.media_view.video_playing:
            self.media_view.set_video_playing(True)
        self.slideshow.arm(timed=not self.media_view.waits_for_end)
        self._update_subtitle()
        self._notify_mpris()
        self._schedule_queue_save()

    def go_next(self) -> None:
        if self.queue.next() is not None:
            self.show_current()

    def go_prev(self) -> None:
        if self.queue.prev() is not None:
            self.show_current()

    def _on_scroll_step(self, _view, step: int) -> None:
        if not self.settings.scroll_navigation:
            return
        if step > 0:
            self.go_next()
        else:
            self.go_prev()

    def _on_swiped(self, _view, direction: int) -> None:
        if direction > 0:
            self.go_next()
        else:
            self.go_prev()

    def randomize(self) -> None:
        if len(self.queue) == 0:
            return
        self.queue.randomize()
        self.show_current()

    # -- slideshow ----------------------------------------------------------

    def _in_slideshow(self, path: str) -> bool:
        """False for files that the settings exclude from the slideshow."""
        if self.settings.skip_videos_in_slideshow and classify(path) is MediaKind.VIDEO:
            return False
        return not (self.settings.skip_animated_in_slideshow and is_animated(path))

    def _advance(self) -> bool:
        """Called by the slideshow when the next item should be shown."""
        if len(self.queue) == 0:
            return False
        if self.queue.next_matching(self._in_slideshow, wrap=self.settings.loop_slideshow) is None:
            return False
        self.show_current()
        return True

    def _on_slideshow_running(self, running: bool) -> None:
        if running:
            self.play_button.set_icon_name("media-playback-pause-symbolic")
            self.play_button.set_tooltip_text(_("Stop slideshow"))
        else:
            self.play_button.set_icon_name("media-playback-start-symbolic")
            self.play_button.set_tooltip_text(_("Start slideshow"))
        # The sound policy differs between slideshow and manual viewing.
        self._apply_audio()
        self._notify_mpris()

    def start_slideshow(self) -> None:
        if not self.slideshow.running:
            self.toggle_slideshow()

    def toggle_slideshow(self) -> None:
        if self.slideshow.running:
            self.pause()
            return
        if len(self.queue) == 0:
            return
        current = self.queue.current
        if current is not None and not self._in_slideshow(current):
            # Start from the next suitable item instead of the current one.
            if self.queue.next_matching(self._in_slideshow, wrap=True) is None:
                self.toast(_("The slideshow settings skip every file in the queue"))
                return
            self.show_current()
        if self.media_view.is_video:
            # Pause before starting the slideshow so a video that ends in the
            # same moment does not advance the slideshow on its own.
            self.media_view.set_video_playing(False)
        self.slideshow.start()
        if self.media_view.is_video:
            self.media_view.set_video_playing(True)
        self.slideshow.arm(timed=not self.media_view.waits_for_end)

    def pause(self) -> None:
        """Stop the slideshow on the current item (a playing video is paused)."""
        if self.slideshow.running:
            self.slideshow.stop()
            if self.media_view.is_video:
                self.media_view.set_video_playing(False)

    # -- video and sound ----------------------------------------------------

    def toggle_video(self) -> None:
        self.media_view.toggle_video()

    def _effective_muted(self) -> bool:
        if self._session_muted is not None:
            return self._session_muted
        if self.slideshow.running:
            return not self.settings.video_sound_in_slideshow
        return not self.settings.video_sound

    def _apply_audio(self) -> None:
        if not hasattr(self, "media_view"):
            return
        self.media_view.set_audio_state(self._effective_muted(), self.state.volume)
        # Looping is a manual-playback preference: never during a slideshow.
        self.media_view.set_loop_state(self.settings.loop_video, allowed=not self.slideshow.running)

    def _on_user_loop(self, _view, loop: bool) -> None:
        self.settings.loop_video = loop
        self.settings.save()

    def _on_user_muted(self, _view, muted: bool) -> None:
        # Only valid for this session; the setting itself is not touched.
        self._session_muted = muted

    def _on_user_volume(self, _view, volume: float) -> None:
        self.state.volume = volume
        if self._save_source:
            GLib.source_remove(self._save_source)
        self._save_source = GLib.timeout_add(STATE_SAVE_DELAY_MS, self._flush_state)

    def _flush_state(self) -> bool:
        """Timer callback (the source is removed on return)."""
        self._save_source = 0
        self.state.save()
        return GLib.SOURCE_REMOVE

    def _cancel_queue_save(self) -> None:
        if self._queue_save_source:
            GLib.source_remove(self._queue_save_source)
            self._queue_save_source = 0

    def _schedule_queue_save(self) -> None:
        if self.session.owner is not self:
            return
        self._cancel_queue_save()
        self._queue_save_source = GLib.timeout_add(QUEUE_SAVE_DELAY_MS, self._flush_queue)

    def _flush_queue(self) -> bool:
        self._queue_save_source = 0
        self.save_queue_state()
        return GLib.SOURCE_REMOVE

    def save_queue_state(self) -> None:
        """Pass the queue order and position to the session, which may save them."""
        self._cancel_queue_save()
        self.session.save_queue(
            self,
            QueueSnapshot(
                sources=self._sources,
                items=self.queue.items,
                index=self.queue.index,
            ),
        )

    # -- context menu actions -----------------------------------------------

    def _on_context_menu_visible(self, _view, visible: bool) -> None:
        """Hold the slideshow (and a playing video) while the menu is open."""
        if visible:
            self.slideshow.suspend()
            if self.slideshow.running and self.media_view.video_playing:
                self._video_paused_by_menu = True
                self.media_view.set_video_playing(False)
        else:
            if self._video_paused_by_menu:
                self._video_paused_by_menu = False
                if self.slideshow.running and not self.media_view.video_ended():
                    self.media_view.set_video_playing(True)
            self.slideshow.resume()

    def toast(self, message: str) -> None:
        self.toast_overlay.add_toast(Adw.Toast(title=message))

    def _current_file(self) -> Gio.File | None:
        path = self.queue.current
        return Gio.File.new_for_path(path) if path else None

    def _launcher_done(self, launcher: Gtk.FileLauncher, result, finish, error_message: str) -> None:
        try:
            finish(launcher, result)
        except GLib.Error as exc:
            if not exc.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                self.toast(f"{error_message}: {exc.message}")

    def open_with(self) -> None:
        file = self._current_file()
        if file is None:
            return
        launcher = Gtk.FileLauncher.new(file)
        launcher.set_always_ask(True)
        launcher.launch(
            self,
            None,
            lambda l, r: self._launcher_done(
                l, r, Gtk.FileLauncher.launch_finish, _("Could not open the file")
            ),
        )

    def open_location(self) -> None:
        file = self._current_file()
        if file is None:
            return
        launcher = Gtk.FileLauncher.new(file)
        launcher.open_containing_folder(
            self,
            None,
            lambda l, r: self._launcher_done(
                l, r, Gtk.FileLauncher.open_containing_folder_finish, _("Could not open the location")
            ),
        )

    def copy_path(self) -> None:
        path = self.queue.current
        if path is None:
            return
        self.get_clipboard().set_content(
            Gdk.ContentProvider.new_for_value(GLib.filename_display_name(path))
        )
        self.toast(_("Path copied to clipboard"))

    # -- window size --------------------------------------------------------

    def _on_window_state_changed(self, *_args) -> None:
        """Remember the size and maximized state, except while fullscreen."""
        if not self.get_mapped() or self.is_fullscreen():
            return
        self._normal_maximized = self.is_maximized()
        if not self._normal_maximized:
            width, height = self.get_default_size()
            if width > 0 and height > 0:
                self._normal_size = (width, height)

    def _restore_window_state(self) -> None:
        """Return to the size the window had before it became fullscreen."""
        self.set_default_size(*self._normal_size)
        if self._normal_maximized:
            self.maximize()

    def save_window_state(self) -> None:
        """Store the window size in the state file if it changed."""
        s = self.state
        state = (*self._normal_size, self._normal_maximized)
        if state == (s.window_width, s.window_height, s.window_maximized):
            return
        s.window_width, s.window_height, s.window_maximized = state
        s.save()

    # -- fullscreen ---------------------------------------------------------

    def toggle_fullscreen(self) -> None:
        if self.is_fullscreen():
            self.unfullscreen()
        else:
            self.fullscreen()

    def leave_fullscreen(self) -> None:
        if self.is_fullscreen():
            self.unfullscreen()

    def _on_fullscreened(self, *_args) -> None:
        full = self.is_fullscreen()
        self.toolbar_view.set_extend_content_to_top_edge(full)
        self.toolbar_view.set_reveal_top_bars(not full)
        self.fullscreen_button.set_icon_name(
            "view-restore-symbolic" if full else "view-fullscreen-symbolic"
        )
        self.fullscreen_button.set_tooltip_text(
            _("Leave fullscreen") if full else _("Fullscreen")
        )
        if full:
            self.header.add_css_class("picrandom-fullscreen-header")
            self._wake_cursor()
        else:
            self.header.remove_css_class("picrandom-fullscreen-header")
            self._cancel_cursor_timer()
            self.set_cursor(None)
            self._restore_window_state()

    def _on_touch_controls(self, _view, visible: bool) -> None:
        """In fullscreen the top bar follows the buttons shown by a tap."""
        if self.is_fullscreen() and (visible or not self.menu_button.get_active()):
            self.toolbar_view.set_reveal_top_bars(visible)

    def _on_toolbar_motion(self, controller, x: float, y: float) -> None:
        if is_touch(controller):
            return  # see _on_touch_controls
        if not self.is_fullscreen():
            self._last_pointer = None
            return
        # Ignore "motion" caused only by layout changes under a still pointer.
        if (x, y) == self._last_pointer:
            return
        self._last_pointer = (x, y)
        self._wake_cursor()
        if y <= FULLSCREEN_REVEAL_ZONE:
            self.toolbar_view.set_reveal_top_bars(True)
        elif y > FULLSCREEN_HIDE_ZONE:
            self.toolbar_view.set_reveal_top_bars(False)

    # -- cursor hiding (fullscreen) -----------------------------------------

    def _cancel_cursor_timer(self) -> None:
        if self._cursor_source:
            GLib.source_remove(self._cursor_source)
            self._cursor_source = 0

    def _show_cursor(self) -> None:
        """Make the cursor visible again and stop the hide timer."""
        self._cancel_cursor_timer()
        self.set_cursor(None)

    def _wake_cursor(self) -> None:
        """Show the cursor and hide it again once the pointer stays still."""
        self._show_cursor()
        self._cursor_source = GLib.timeout_add(CURSOR_HIDE_DELAY_MS, self._hide_cursor)

    def _dialog_open(self) -> bool:
        return self._prefs_open or self._shortcuts_open

    def _hide_cursor(self) -> bool:
        if not self.is_fullscreen():
            self._cursor_source = 0
            return GLib.SOURCE_REMOVE
        # Keep the cursor while the user interacts with the top bar, the video
        # panel or a dialog. Pointer motion over a dialog does not reach the
        # toolbar's motion controller, so the timer must not hide it there.
        if (
            self.toolbar_view.get_reveal_top_bars()
            or self.media_view.controls_hovered()
            or self._dialog_open()
        ):
            return GLib.SOURCE_CONTINUE
        self._cursor_source = 0
        self.set_cursor_from_name("none")
        return GLib.SOURCE_REMOVE

    # -- preferences --------------------------------------------------------

    def show_preferences(self) -> None:
        if self._prefs_open:
            return
        self._prefs_open = True
        self.set_hotkeys_enabled(False)
        self._show_cursor()
        dialog = PreferencesDialog(self)
        dialog.connect("closed", self._on_preferences_closed)
        dialog.present(self)

    def _on_preferences_closed(self, _dialog) -> None:
        self._prefs_open = False
        self.set_hotkeys_enabled(True)
        self._resume_fullscreen_cursor()

    def _resume_fullscreen_cursor(self) -> None:
        """Start the auto-hide timer again after a dialog closes."""
        if self.is_fullscreen() and not self._dialog_open():
            self._wake_cursor()

    def show_shortcuts(self) -> None:
        if self._prefs_open or self._shortcuts_open:
            return
        self._shortcuts_open = True
        # Suspend the accelerators so keys do not act on the media behind the dialog.
        self.set_hotkeys_enabled(False)
        self._show_cursor()
        dialog = build_shortcuts_dialog(self.settings)
        dialog.connect("closed", self._on_shortcuts_closed)
        dialog.present(self)

    def _on_shortcuts_closed(self, _dialog) -> None:
        self._shortcuts_open = False
        self.set_hotkeys_enabled(True)
        self._resume_fullscreen_cursor()

    def settings_changed(self, sound_changed: bool = False) -> None:
        """Called by the preferences dialog after a change was saved."""
        app = self.get_application()
        if app is not None:
            app.settings_changed(sound_changed)  # applies to every window
        else:
            self.apply_settings(sound_changed)

    def apply_settings(self, sound_changed: bool = False) -> None:
        """Apply the (shared) settings to this window."""
        self.slideshow.interval_seconds = self.settings.slide_seconds
        self.apply_hotkeys()
        self._apply_view_settings()
        self._apply_audio()
        if sound_changed:
            # An explicit change of the sound settings overrides the session choice.
            self._session_muted = None
            self._apply_audio()
        self._rescan_if_excludes_changed()

    def _on_fill_button_toggled(self, button: Gtk.ToggleButton) -> None:
        if button.get_active() != self.state.media_fill_window:
            self.toggle_fill_window()

    def toggle_fill_window(self) -> None:
        self.state.media_fill_window = not self.state.media_fill_window
        self.state.save()
        self.settings_changed()

    def _apply_view_settings(self) -> None:
        fill = self.state.media_fill_window
        if self.fill_button.get_active() != fill:
            self.fill_button.set_active(fill)
        self.media_view.set_fill_window(fill)
        self.media_view.set_autoplay(self.settings.autoplay_videos)
        self.media_view.set_wheel_zoom(not self.settings.scroll_navigation)

    # -- lifecycle ----------------------------------------------------------

    def _on_close_request(self, _window) -> bool:
        self._scan_token += 1  # drop the result of a scan in progress
        self.slideshow.stop()
        self.save_window_state()
        self.save_queue_state()
        self.session.release(self)
        app = self.get_application()
        if app is not None:
            app.window_closed(self)
        self._cancel_cursor_timer()
        if self._save_source:
            GLib.source_remove(self._save_source)
            self._save_source = 0
            self.state.save()
        self.media_view.clear()
        return False
