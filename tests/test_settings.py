import json

from picrandom.settings import DEFAULT_HOTKEYS, Settings


def test_defaults_when_missing(tmp_path):
    s = Settings.load(tmp_path / "none.json")
    assert s.slide_seconds == 5.0
    assert s.loop_slideshow is True
    assert s.hotkeys == DEFAULT_HOTKEYS
    assert s.hotkeys["media_fill_window"] == "c"


def test_new_defaults():
    s = Settings()
    assert s.skip_videos_in_slideshow is False
    assert s.loop_video is False
    assert s.mpris_enabled is False
    assert s.video_sound is False
    assert s.video_sound_in_slideshow is False
    assert s.hotkeys["play_pause"] == "space"
    assert "slideshow" not in s.hotkeys
    assert "pause" not in s.hotkeys
    assert "video_toggle" in s.hotkeys
    assert s.scroll_navigation is False
    assert s.remember_last_location is True
    assert s.persist_queue is False
    assert s.color_scheme == "default"


def test_old_file_gets_new_defaults(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"slide_seconds": 2, "hotkeys": {"next": "n"}}')
    s = Settings.load(p)
    assert s.hotkeys["next"] == "n"
    assert s.hotkeys["play_pause"] == "space"
    assert s.hotkeys["shuffle"] == "<Control>e"


def test_old_slideshow_hotkeys_are_ignored(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"hotkeys": {"slideshow": "x", "pause": "y", "next": "space"}}')
    s = Settings.load(p)
    assert s.hotkeys["play_pause"] == "space"
    assert s.hotkeys["next"] == DEFAULT_HOTKEYS["next"]  # space is taken by play/pause
    assert "slideshow" not in s.hotkeys and "pause" not in s.hotkeys


def test_shuffle_owns_its_default_key(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"hotkeys": {"next": "<Control>e"}}')
    s = Settings.load(p)
    assert s.hotkeys["shuffle"] == "<Control>e"
    assert s.hotkeys["next"] == DEFAULT_HOTKEYS["next"]


def test_scroll_and_scheme_roundtrip(tmp_path):
    p = tmp_path / "s.json"
    s = Settings(scroll_navigation=True, color_scheme="dark")
    s.save(p)
    loaded = Settings.load(p)
    assert loaded.scroll_navigation is True
    assert loaded.color_scheme == "dark"
    p.write_text('{"scroll_navigation": 1, "color_scheme": "purple"}')
    loaded = Settings.load(p)
    assert loaded.scroll_navigation is False
    assert loaded.color_scheme == "default"


def test_view_and_slideshow_options(tmp_path):
    p = tmp_path / "s.json"
    s = Settings()
    assert s.autoplay_videos is True
    assert s.skip_animated_in_slideshow is False
    assert s.exclude_patterns == []
    s = Settings(
        autoplay_videos=False,
        skip_animated_in_slideshow=True,
        exclude_patterns=["*.gif", "cache/"],
    )
    s.save(p)
    assert Settings.load(p) == s


def test_state_keys_not_saved_in_settings(tmp_path):
    p = tmp_path / "s.json"
    Settings().save(p)
    raw = json.loads(p.read_text(encoding="utf-8"))
    for key in ("last_opened", "last_dir", "fill_window", "media_fill_window", "volume", "window_width", "window_height", "window_maximized"):
        assert key not in raw


def test_exclude_patterns_validation(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"exclude_patterns": [" a ", "", 5, "a", "b"]}')
    assert Settings.load(p).exclude_patterns == ["a", "b"]
    p.write_text('{"exclude_patterns": "*.gif"}')
    assert Settings.load(p).exclude_patterns == []


def test_mpris_flag_roundtrip(tmp_path):
    p = tmp_path / "s.json"
    s = Settings(mpris_enabled=True)
    s.save(p)
    assert Settings.load(p).mpris_enabled is True
    p.write_text('{"mpris_enabled": "no"}')
    assert Settings.load(p).mpris_enabled is False  # invalid value -> default (off)


def test_persist_queue_roundtrip(tmp_path):
    p = tmp_path / "s.json"
    s = Settings(persist_queue=True)
    s.save(p)
    assert Settings.load(p).persist_queue is True
    p.write_text('{"persist_queue": 1}')
    assert Settings.load(p).persist_queue is False


def test_remember_last_location_roundtrip(tmp_path):
    p = tmp_path / "s.json"
    s = Settings(remember_last_location=False)
    s.save(p)
    assert Settings.load(p).remember_last_location is False
    p.write_text('{"remember_last_location": 0}')
    assert Settings.load(p).remember_last_location is True


def test_flags_validation(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"video_sound": true, "skip_videos_in_slideshow": "yes"}')
    s = Settings.load(p)
    assert s.video_sound is True
    assert s.skip_videos_in_slideshow is False


def test_roundtrip(tmp_path):
    p = tmp_path / "cfg" / "s.json"
    s = Settings(slide_seconds=0.25, loop_slideshow=False)
    s.video_sound = True
    s.hotkeys["next"] = "n"
    s.save(p)
    loaded = Settings.load(p)
    assert loaded == s


def test_corrupt_json(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{not json")
    assert Settings.load(p) == Settings()


def test_invalid_values_fall_back(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(
        '{"slide_seconds": "x", "loop_slideshow": 1,'
        ' "hotkeys": {"next": 3, "prev": "a", "bogus": "b"}}'
    )
    s = Settings.load(p)
    assert s.slide_seconds == 5.0
    assert s.loop_slideshow is True
    assert s.hotkeys["next"] == "Right"
    assert s.hotkeys["prev"] == "a"
    assert "bogus" not in s.hotkeys


def test_slide_seconds_clamped(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"slide_seconds": 0}')
    assert Settings.load(p).slide_seconds == 0.05
