from types import SimpleNamespace

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gdk  # noqa: E402

from picrandom.media_view import MediaView  # noqa: E402


@pytest.mark.parametrize("delta", [1, 5, 10, 25])
@pytest.mark.parametrize("distance, files", [(90, 0), (100, 1), (350, 3), (-200, -2)])
def test_vertical_touchpad_scroll_switches_files(delta, distance, files):
    steps = []
    view = SimpleNamespace(
        controls_hovered=lambda: False,
        _is_touchpad_scroll=lambda _controller: True,
        _picture=SimpleNamespace(zoomed=False),
        _wheel_zoom=False,
        _swipe=None,
        _scroll_accum=0.0,
        _scroll_swipe_dx=0.0,
        _scroll_swipe_dy=0.0,
        _scroll_swipe_blocked=False,
        emit=lambda _signal, step: steps.append(step),
    )
    controller = SimpleNamespace(
        get_unit=lambda: Gdk.ScrollUnit.SURFACE,
        get_current_event_state=lambda: Gdk.ModifierType(0),
    )
    sign = 1 if distance > 0 else -1
    for _ in range(abs(distance) // delta):
        MediaView._on_scroll(view, controller, 0.0, float(sign * delta))
    assert sum(steps) == files
    assert len(steps) == abs(files)


def test_ctrl_wheel_zooms_even_with_scroll_navigation():
    steps = []
    zooms = []
    picture = SimpleNamespace(
        zoomed=False,
        zoom=1.0,
        set_zoom=lambda z, anchor: zooms.append((z, anchor)),
    )
    view = SimpleNamespace(
        controls_hovered=lambda: False,
        _is_touchpad_scroll=lambda _controller: False,
        _picture=picture,
        _wheel_zoom=False,
        _last_pointer=(100.0, 200.0),
        _scroll_accum=0.0,
        emit=lambda _signal, step: steps.append(step),
    )
    controller = SimpleNamespace(
        get_unit=lambda: Gdk.ScrollUnit.WHEEL,
        get_current_event_state=lambda: Gdk.ModifierType.CONTROL_MASK,
    )
    assert MediaView._on_scroll(view, controller, 0.0, -1.0) is True
    assert steps == []
    assert len(zooms) == 1 and zooms[0][0] > 1.0 and zooms[0][1] == (100.0, 200.0)
