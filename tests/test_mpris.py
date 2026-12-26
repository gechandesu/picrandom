import os
from types import SimpleNamespace

from gi.repository import Gio, GLib

from picrandom.mpris import (
    NO_TRACK,
    PLAYER_IFACE,
    PLAYER_XML,
    MprisService,
    build_metadata,
)


def unpack(metadata):
    return {key: value.unpack() for key, value in metadata.items()}


def test_metadata_without_media():
    assert unpack(build_metadata(None, 3)) == {"mpris:trackid": NO_TRACK}


def test_metadata_for_image(tmp_path):
    path = tmp_path / "pic one.png"
    meta = unpack(build_metadata(str(path), 7))
    assert meta["xesam:title"] == "pic one.png"
    assert meta["xesam:url"] == meta["mpris:artUrl"]
    assert meta["xesam:url"].startswith("file:///") and "pic%20one.png" in meta["xesam:url"]
    assert meta["mpris:trackid"] == "/io/github/gechandesu/PicRandom/track/7"


def test_metadata_for_video_has_no_art(tmp_path):
    meta = unpack(build_metadata(str(tmp_path / "clip.mp4"), 1))
    assert "mpris:artUrl" not in meta
    assert meta["xesam:title"] == "clip.mp4"


def _make_service():
    calls = []

    class DummyWindow:
        slideshow = SimpleNamespace(running=False)

        def current_media_path(self):
            return None

        def randomize(self):
            calls.append("randomize")

    window = DummyWindow()
    app = SimpleNamespace(
        state=SimpleNamespace(volume=1.0),
        mpris_target=lambda: window,
        quit=lambda: None,
    )
    return MprisService(app), calls


def test_shuffle_property_in_introspection():
    info = Gio.DBusNodeInfo.new_for_xml(PLAYER_XML).interfaces[0]
    prop = info.lookup_property("Shuffle")
    assert prop is not None
    assert prop.signature == "b"
    assert prop.flags & Gio.DBusPropertyInfoFlags.READABLE
    assert prop.flags & Gio.DBusPropertyInfoFlags.WRITABLE


def test_shuffle_get_and_set_randomizes_queue():
    service, calls = _make_service()

    value = service._on_get_property(None, None, None, PLAYER_IFACE, "Shuffle")
    assert value is not None and value.unpack() is True

    assert service._on_set_property(
        None, None, None, PLAYER_IFACE, "Shuffle", GLib.Variant("b", True)
    ) is True
    assert service._on_set_property(
        None, None, None, PLAYER_IFACE, "Shuffle", GLib.Variant("b", False)
    ) is True
    assert calls == ["randomize", "randomize"]

    assert service._on_set_property(
        None, None, None, PLAYER_IFACE, "Rate", GLib.Variant("d", 1.0)
    ) is False


def test_metadata_for_a_name_that_is_not_utf8():
    metadata = build_metadata(os.fsdecode(b"/x/\xff.jpg"), 1)
    assert metadata["xesam:title"].get_string() == "\ufffd.jpg"
    assert metadata["xesam:url"].get_string() == "file:///x/%FF.jpg"
