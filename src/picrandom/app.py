"""Application entry point."""

from __future__ import annotations

import os
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib  # noqa: E402

from picrandom import APP_ID, __version__  # noqa: E402
from picrandom.i18n import _, setup as setup_i18n  # noqa: E402
from picrandom.mpris import MprisService  # noqa: E402
from picrandom.resources import setup as setup_resources  # noqa: E402
from picrandom.scanner import classify  # noqa: E402
from picrandom.session import Session  # noqa: E402
from picrandom.settings import Settings  # noqa: E402
from picrandom.state import State  # noqa: E402
from picrandom.window import PicRandomWindow  # noqa: E402


def classify_path_args(
    entries: list[tuple[str, str | None]],
) -> tuple[list[str], list[str]]:
    """Split CLI arguments into paths to open and arguments to reject.

    `entries` is `(argument as typed, resolved local path or None)`.
    Directories and supported media files come back as absolute paths, once
    each, in the given order.
    """
    paths: list[str] = []
    rejected: list[str] = []
    for arg, path in entries:
        if path and (
            os.path.isdir(path) or (os.path.isfile(path) and classify(path) is not None)
        ):
            absolute = os.path.abspath(path)
            if absolute not in paths:
                paths.append(absolute)
        else:
            rejected.append(arg)
    return paths, rejected


def plan_windows(
    paths: list[str], new_window: bool, per_path: bool
) -> tuple[list[list[str]], bool]:
    """Distribute `paths` among windows according to the CLI options.

    Returns the playlists, one per window, and whether the (only) playlist
    replaces the one in an existing window. `per_path` wins over `new_window`.
    """
    if per_path:
        return [[path] for path in paths], False
    return [paths], not new_window


class PicRandomApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE
        )
        self.set_option_context_parameter_string(_("[PATH…]"))
        self.set_option_context_summary(
            _(
                "Open media files and directories as one playlist. It replaces the "
                "playlist of the current window unless a new window is requested."
            )
        )
        self.settings = Settings.load()
        self.state = State.load()
        self.session = Session(self.settings, self.state)
        # Windows in the order they were opened (the last one is the MPRIS target).
        self._windows: list[PicRandomWindow] = []
        self.mpris = MprisService(self)

        self.add_main_option(
            "new-window",
            0,
            GLib.OptionFlags.NONE,
            GLib.OptionArg.NONE,
            _("Open a new window"),
            None,
        )
        self.add_main_option(
            "new-window-per-path",
            0,
            GLib.OptionFlags.NONE,
            GLib.OptionArg.NONE,
            _("Open each path in its own new window"),
            None,
        )

        about = Gio.SimpleAction.new("about", None)
        about.connect("activate", self._on_about)
        self.add_action(about)

        new_window = Gio.SimpleAction.new("new-window", None)
        new_window.connect("activate", lambda *_: self.new_window())
        self.add_action(new_window)

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit())
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Control>q"])

    # -- windows ------------------------------------------------------------

    def new_window(self, sources: list[str] | None = None) -> PicRandomWindow:
        """Open an additional window with its own queue and slideshow.

        With `sources`, those files and directories are opened instead of the
        remembered ones.
        """
        window = PicRandomWindow(self, self.settings, self.state, self.session, sources)
        self._windows.append(window)
        window.present()
        self.apply_mpris()
        self.mpris.refresh()
        return window

    def _current_window(self) -> PicRandomWindow | None:
        """The window used last, or None if there are no windows."""
        window = self.props.active_window
        if isinstance(window, PicRandomWindow):
            return window
        return self._windows[-1] if self._windows else None

    def window_closed(self, window: PicRandomWindow) -> None:
        if window in self._windows:
            self._windows.remove(window)
        # MPRIS follows the most recent window that is still open.
        self.mpris.refresh()

    def windows(self) -> list[PicRandomWindow]:
        return list(self._windows)

    # -- MPRIS --------------------------------------------------------------

    def mpris_target(self) -> PicRandomWindow | None:
        """The window controlled through MPRIS: the last one opened."""
        return self._windows[-1] if self._windows else None

    def mpris_refresh(self, window: PicRandomWindow) -> None:
        """Called by a window when its media or slideshow state changed."""
        if window is self.mpris_target():
            self.mpris.refresh()

    def apply_theme(self) -> None:
        """Apply the colour scheme chosen in the preferences."""
        schemes = {
            "default": Adw.ColorScheme.DEFAULT,
            "light": Adw.ColorScheme.FORCE_LIGHT,
            "dark": Adw.ColorScheme.FORCE_DARK,
        }
        scheme = schemes.get(self.settings.color_scheme, Adw.ColorScheme.DEFAULT)
        Adw.StyleManager.get_default().set_color_scheme(scheme)

    def apply_mpris(self) -> None:
        """Start or stop the MPRIS service according to the settings."""
        if self.settings.mpris_enabled:
            self.mpris.start()
        else:
            self.mpris.stop()

    def settings_changed(self, sound_changed: bool = False) -> None:
        """Apply settings that were changed in any window to all windows."""
        self.apply_mpris()
        self.apply_theme()
        for window in self.windows():
            window.apply_settings(sound_changed)

    # -- Gio.Application ----------------------------------------------------

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        entries = [
            (arg, command_line.create_file_for_arg(arg).get_path())
            for arg in command_line.get_arguments()[1:]
        ]
        paths, rejected = classify_path_args(entries)
        for arg in rejected:
            command_line.printerr_literal(
                _("picrandom: not a directory or supported media file: {path}").format(
                    path=GLib.filename_display_name(arg)
                )
                + "\n"
            )

        options = command_line.get_options_dict()
        new_window = options.contains("new-window")
        per_path = options.contains("new-window-per-path")
        if paths:
            playlists, replace = plan_windows(paths, new_window, per_path)
            window = self._current_window() if replace else None
            if window is not None:
                window.open_sources(playlists[0])
                window.present()
            else:
                for playlist in playlists:
                    self.new_window(playlist)
        elif not rejected:
            if new_window or per_path or not self._windows:
                self.new_window()
            else:
                # Already running with no arguments: bring the current window up.
                self.activate()
        return 1 if rejected else 0

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        self.apply_theme()

    def do_activate(self) -> None:
        window = self.props.active_window
        if window is None:
            window = self.new_window()
        window.present()

    def do_shutdown(self) -> None:
        # quit() does not send "close-request" to the windows that are still open.
        if self._windows:
            self._windows[-1].save_window_state()
        if self.session.owner is not None:
            self.session.owner.save_queue_state()
        self.state.save()  # e.g. a volume change whose delayed save is pending
        # A video that still plays would call Python handlers from a GStreamer
        # thread while the interpreter is shutting down, which crashes.
        for window in self._windows:
            window.media_view.clear()
        self.mpris.stop()
        Adw.Application.do_shutdown(self)

    def _on_about(self, *_args) -> None:
        about = Adw.AboutDialog(
            application_name="PicRandom",
            application_icon=APP_ID,
            version=__version__,
            comments=_("Random slideshow of images, GIFs and videos"),
            website="https://github.com/gechandesu/picrandom",
            issue_url="https://github.com/gechandesu/picrandom/issues/new",
            developers=["gechandesu"],
            license=_(
                "This application comes with absolutely no warranty. "
                "See the {license} for details."
            ).format(license='<a href="https://unlicense.org/">The Unlicense</a>'),
        )
        about.present(self.props.active_window)


def main() -> int:
    setup_i18n()
    setup_resources()
    try:
        return PicRandomApp().run(sys.argv)
    except KeyboardInterrupt:
        # PyGObject quits the application on Ctrl+C (so it shuts down cleanly)
        # and then re-raises the interrupt; exit quietly with the SIGINT status.
        return 130


if __name__ == "__main__":
    sys.exit(main())
