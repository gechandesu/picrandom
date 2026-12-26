import json
from pathlib import Path

import pytest

from picrandom.state import State, default_state_path


def test_default_state_path_uses_xdg(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert default_state_path() == tmp_path / "picrandom" / "state.json"


def test_default_state_path_fallback(monkeypatch):
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    assert default_state_path() == Path.home() / ".local" / "state" / "picrandom" / "state.json"


def test_defaults_when_missing(tmp_path):
    s = State.load(tmp_path / "none.json")
    assert s.last_opened == []
    assert s.media_fill_window is False
    assert s.volume == 1.0
    assert (s.window_width, s.window_height, s.window_maximized) == (960, 640, False)


def test_roundtrip(tmp_path):
    p = tmp_path / "state" / "state.json"
    s = State(
        last_opened=["/x", "/y/a.jpg"],
        media_fill_window=True,
        volume=0.4,
        window_width=1280,
        window_height=720,
        window_maximized=True,
    )
    s.save(p)
    assert State.load(p) == s


def test_corrupt_json(tmp_path):
    p = tmp_path / "state.json"
    p.write_text("{not json")
    assert State.load(p) == State()


def test_invalid_values_fall_back(tmp_path):
    p = tmp_path / "state.json"
    p.write_text(
        '{"last_opened": 5, "media_fill_window": "yes", "volume": "loud",'
        ' "window_width": "x", "window_height": true, "window_maximized": 1}'
    )
    assert State.load(p) == State()


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"last_opened": ["/a", "", 5, "/b.jpg"]}, ["/a", "/b.jpg"]),
        ({"last_opened": []}, []),
        ({"last_opened": "/x/a.jpg"}, []),
        ({"last_opened": 5}, []),
    ],
)
def test_last_opened(tmp_path, data, expected):
    state = State.from_dict(data)
    assert state.last_opened == expected
    path = tmp_path / "state.json"
    state.save(path)
    saved = json.loads(path.read_text())
    assert saved["last_opened"] == expected


def test_window_size_clamped(tmp_path):
    p = tmp_path / "state.json"
    p.write_text('{"window_width": -5, "window_height": 9999999}')
    s = State.load(p)
    assert (s.window_width, s.window_height) == (200, 16384)


def test_volume_clamped(tmp_path):
    p = tmp_path / "state.json"
    p.write_text('{"volume": 7}')
    assert State.load(p).volume == 1.0
    p.write_text('{"volume": -1}')
    assert State.load(p).volume == 0.0
    p.write_text('{"volume": true}')
    assert State.load(p).volume == 1.0
