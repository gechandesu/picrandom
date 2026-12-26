"""MPRIS 2 D-Bus service: desktop media controls and media keys.

Mapping to the app:
* Play / Pause / PlayPause / Stop start and stop the slideshow.
* Next / Previous switch the current media file.
* Shuffle (write) reshuffles the media queue, like Ctrl+E.

Implemented with Gio only (no extra dependencies). Seeking, track lists and
opening URIs are not supported and are advertised as such.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

from gi.repository import Gio, GLib

from picrandom import APP_ID
from picrandom.scanner import MediaKind, classify

if TYPE_CHECKING:
    from picrandom.app import PicRandomApp

BUS_NAME = "org.mpris.MediaPlayer2.PicRandom"
OBJECT_PATH = "/org/mpris/MediaPlayer2"
ROOT_IFACE = "org.mpris.MediaPlayer2"
PLAYER_IFACE = "org.mpris.MediaPlayer2.Player"
PROPERTIES_IFACE = "org.freedesktop.DBus.Properties"
NO_TRACK = "/org/mpris/MediaPlayer2/TrackList/NoTrack"

ROOT_XML = """
<node>
  <interface name="org.mpris.MediaPlayer2">
    <method name="Raise"/>
    <method name="Quit"/>
    <property name="CanQuit" type="b" access="read"/>
    <property name="CanRaise" type="b" access="read"/>
    <property name="HasTrackList" type="b" access="read"/>
    <property name="Identity" type="s" access="read"/>
    <property name="DesktopEntry" type="s" access="read"/>
    <property name="SupportedUriSchemes" type="as" access="read"/>
    <property name="SupportedMimeTypes" type="as" access="read"/>
  </interface>
</node>
"""

PLAYER_XML = """
<node>
  <interface name="org.mpris.MediaPlayer2.Player">
    <method name="Next"/>
    <method name="Previous"/>
    <method name="Pause"/>
    <method name="PlayPause"/>
    <method name="Stop"/>
    <method name="Play"/>
    <method name="Seek"><arg direction="in" name="Offset" type="x"/></method>
    <method name="SetPosition">
      <arg direction="in" name="TrackId" type="o"/>
      <arg direction="in" name="Position" type="x"/>
    </method>
    <method name="OpenUri"><arg direction="in" name="Uri" type="s"/></method>
    <property name="PlaybackStatus" type="s" access="read"/>
    <property name="Shuffle" type="b" access="readwrite"/>
    <property name="Rate" type="d" access="read"/>
    <property name="MinimumRate" type="d" access="read"/>
    <property name="MaximumRate" type="d" access="read"/>
    <property name="Volume" type="d" access="read"/>
    <property name="Position" type="x" access="read"/>
    <property name="Metadata" type="a{sv}" access="read"/>
    <property name="CanGoNext" type="b" access="read"/>
    <property name="CanGoPrevious" type="b" access="read"/>
    <property name="CanPlay" type="b" access="read"/>
    <property name="CanPause" type="b" access="read"/>
    <property name="CanSeek" type="b" access="read"/>
    <property name="CanControl" type="b" access="read"/>
  </interface>
</node>
"""


def build_metadata(path: str | None, serial: int) -> dict[str, GLib.Variant]:
    """MPRIS metadata for the media file at `path` (None: nothing is shown).

    `serial` makes the track id unique for every displayed item.
    """
    if path is None:
        return {"mpris:trackid": GLib.Variant("o", NO_TRACK)}
    uri = Gio.File.new_for_path(path).get_uri()
    metadata = {
        "mpris:trackid": GLib.Variant("o", f"/io/github/gechandesu/PicRandom/track/{serial}"),
        "xesam:title": GLib.Variant("s", GLib.filename_display_name(Path(path).name)),
        "xesam:url": GLib.Variant("s", uri),
    }
    if classify(path) in (MediaKind.IMAGE, MediaKind.GIF):
        metadata["mpris:artUrl"] = GLib.Variant("s", uri)
    return metadata


class MprisService:
    """Exports the application on the session bus while enabled.

    There is one service per process. It controls the application's MPRIS target
    window (the most recently opened one) and follows it when it changes.
    """

    def __init__(self, app: PicRandomApp) -> None:
        self._app = app
        self._connection: Gio.DBusConnection | None = None
        self._owner_id = 0
        self._registrations: list[int] = []
        self._cache: dict[str, GLib.Variant] = {}
        self._serial = 0
        self._last_path: str | None = None
        self._methods = {
            (ROOT_IFACE, "Raise"): lambda: self._control("present"),
            (ROOT_IFACE, "Quit"): lambda: app.quit(),
            (PLAYER_IFACE, "Play"): lambda: self._control("start_slideshow"),
            (PLAYER_IFACE, "Pause"): lambda: self._control("pause"),
            (PLAYER_IFACE, "Stop"): lambda: self._control("pause"),
            (PLAYER_IFACE, "PlayPause"): lambda: self._control("toggle_slideshow"),
            (PLAYER_IFACE, "Next"): lambda: self._control("go_next"),
            (PLAYER_IFACE, "Previous"): lambda: self._control("go_prev"),
            # Advertised as unsupported (CanSeek is false): accepted and ignored.
            (PLAYER_IFACE, "Seek"): lambda: None,
            (PLAYER_IFACE, "SetPosition"): lambda: None,
            (PLAYER_IFACE, "OpenUri"): lambda: None,
        }

    @property
    def active(self) -> bool:
        return self._connection is not None

    # -- lifecycle ----------------------------------------------------------

    def start(self) -> None:
        if self.active:
            return
        connection = None
        try:
            connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            for xml in (ROOT_XML, PLAYER_XML):
                info = Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0]
                self._registrations.append(
                    connection.register_object(
                        OBJECT_PATH,
                        info,
                        self._on_method_call,
                        self._on_get_property,
                        self._on_set_property,
                    )
                )
        except GLib.Error as exc:
            print(f"MPRIS is unavailable: {exc.message}", file=sys.stderr)
            self._unregister(connection)
            return
        self._connection = connection
        self._owner_id = Gio.bus_own_name_on_connection(
            connection,
            BUS_NAME,
            Gio.BusNameOwnerFlags.DO_NOT_QUEUE,
            lambda _c, _n: None,
            lambda _c, name: print(f"MPRIS: could not own {name}", file=sys.stderr),
        )
        self._cache = self._player_state()

    def stop(self) -> None:
        if not self.active:
            return
        if self._owner_id:
            Gio.bus_unown_name(self._owner_id)
            self._owner_id = 0
        self._unregister(self._connection)
        self._connection = None
        self._cache = {}

    def _unregister(self, connection: Gio.DBusConnection | None) -> None:
        if connection is not None:
            for registration in self._registrations:
                connection.unregister_object(registration)
        self._registrations = []

    def _control(self, method: str) -> None:
        """Call a window method on the target window (if there is one)."""
        window = self._app.mpris_target()
        if window is not None:
            getattr(window, method)()

    # -- state --------------------------------------------------------------

    def _sync_serial(self, path: str | None) -> None:
        if path != self._last_path:
            self._serial += 1
            self._last_path = path

    def _player_state(self) -> dict[str, GLib.Variant]:
        """The Player properties that change while the app is used."""
        window = self._app.mpris_target()
        path = window.current_media_path() if window is not None else None
        self._sync_serial(path)
        if path is None:
            status = "Stopped"
        elif window.slideshow.running:
            status = "Playing"
        else:
            status = "Paused"
        available = path is not None
        return {
            "PlaybackStatus": GLib.Variant("s", status),
            "Metadata": GLib.Variant("a{sv}", build_metadata(path, self._serial)),
            "CanGoNext": GLib.Variant("b", available),
            "CanGoPrevious": GLib.Variant("b", available),
            "CanPlay": GLib.Variant("b", available),
            "CanPause": GLib.Variant("b", available),
        }

    def refresh(self) -> None:
        """Emit PropertiesChanged for whatever changed since the last call."""
        if not self.active:
            return
        state = self._player_state()
        changed = {
            name: value
            for name, value in state.items()
            if name not in self._cache or not value.equal(self._cache[name])
        }
        self._cache = state
        if not changed:
            return
        self._connection.emit_signal(
            None,
            OBJECT_PATH,
            PROPERTIES_IFACE,
            "PropertiesChanged",
            GLib.Variant("(sa{sv}as)", (PLAYER_IFACE, changed, [])),
        )

    # -- D-Bus callbacks ----------------------------------------------------

    def _on_method_call(
        self, _connection, _sender, _path, interface, method, _parameters, invocation
    ) -> None:
        handler = self._methods.get((interface, method))
        if handler is None:
            invocation.return_dbus_error(
                "org.freedesktop.DBus.Error.UnknownMethod", f"Unknown method {method}"
            )
            return
        try:
            handler()
        except Exception as exc:  # report to the caller instead of crashing the app
            invocation.return_dbus_error("org.freedesktop.DBus.Error.Failed", str(exc))
            return
        invocation.return_value(None)

    def _on_get_property(self, _connection, _sender, _path, interface, name):
        if interface == ROOT_IFACE:
            root = {
                "CanQuit": GLib.Variant("b", True),
                "CanRaise": GLib.Variant("b", True),
                "HasTrackList": GLib.Variant("b", False),
                "Identity": GLib.Variant("s", "PicRandom"),
                "DesktopEntry": GLib.Variant("s", APP_ID),
                "SupportedUriSchemes": GLib.Variant("as", ["file"]),
                "SupportedMimeTypes": GLib.Variant("as", []),
            }
            return root.get(name)
        if interface == PLAYER_IFACE:
            player = self._player_state()
            player.update(
                {
                    "Shuffle": GLib.Variant("b", True),
                    "Rate": GLib.Variant("d", 1.0),
                    "MinimumRate": GLib.Variant("d", 1.0),
                    "MaximumRate": GLib.Variant("d", 1.0),
                    "Volume": GLib.Variant("d", float(self._app.state.volume)),
                    "Position": GLib.Variant("x", 0),
                    "CanSeek": GLib.Variant("b", False),
                    "CanControl": GLib.Variant("b", True),
                }
            )
            return player.get(name)
        return None

    def _on_set_property(
        self, _connection, _sender, _path, interface, name, _value
    ) -> bool:
        if interface == PLAYER_IFACE and name == "Shuffle":
            self._control("randomize")
            return True
        return False
