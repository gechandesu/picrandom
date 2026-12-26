import pytest

from picrandom.zoom import (
    MAX_ZOOM,
    SQUEEZE_LIMIT,
    STRETCH_LIMIT,
    ZOOM_STEP,
    Viewport,
    fitted_size,
    squeeze,
    unsqueeze,
)


def make(media=(1000, 500), view=(1000, 1000), fill=False):
    v = Viewport()
    v.configure(media, view, fill)
    return v


def test_fitted_size():
    assert fitted_size((1000, 500), (500, 500), fill=False) == (500, 250)
    assert fitted_size((1000, 500), (500, 500), fill=True) == (1000, 500)
    assert fitted_size((10, 10), (500, 300), fill=False) == (300, 300)
    assert fitted_size((0, 0), (500, 300), fill=False) == (500, 300)


def test_unzoomed_media_is_centred():
    assert make().rect() == (0, 250, 1000, 500)
    assert make(fill=True).rect() == (-500, 0, 2000, 1000)


def test_zoom_is_limited():
    v = make()
    v.set_zoom(1000)
    assert v.zoom == MAX_ZOOM
    v.set_zoom(0.1)
    assert v.zoom == 1.0
    assert not v.zoomed


def test_steps_in_and_out_return_to_the_start():
    v = make()
    for _ in range(7):
        v.set_zoom(v.zoom * ZOOM_STEP, (900, 600))
    for _ in range(7):
        v.set_zoom(v.zoom / ZOOM_STEP, (100, 400))
    assert v.zoom == 1.0
    assert v.rect() == (0, 250, 1000, 500)


def test_point_under_anchor_stays_in_place():
    v = make(media=(1000, 1000))
    anchor = (700, 200)
    v.set_zoom(2, anchor)
    v.set_zoom(3.5, anchor)
    x, y, w, h = v.rect()
    assert (anchor[0] - x) / w == pytest.approx(0.7, abs=0.001)
    assert (anchor[1] - y) / h == pytest.approx(0.2, abs=0.001)


def test_panning_stops_at_the_edges():
    v = make()
    v.set_zoom(4)  # 4000x2000 in a 1000x1000 view
    v.move_to(99999, 99999)
    assert v.rect()[:2] == (0, 0)
    v.move_to(-99999, -99999)
    assert v.rect()[:2] == (-3000, -1000)


def test_axis_smaller_than_the_view_stays_centred():
    v = make()
    v.set_zoom(1.5)  # 1500x750: only the width exceeds the view
    v.move_to(100, 100)
    assert (v.x, v.y) == (100, 0)


@pytest.mark.parametrize("fill", [False, True])
def test_no_panning_without_zoom(fill):
    v = make(fill=fill)
    v.move_to(50, 50)
    assert (v.x, v.y) == (0, 0)


def test_resize_keeps_zoom_and_clamps_position():
    v = make()
    v.set_zoom(4)
    v.move_to(1500, 500)
    v.configure((1000, 500), (400, 400), False)
    assert v.zoom == 4
    assert (v.x, v.y) == (600, 200)


def test_squeeze_resists_more_and_more():
    assert squeeze(3.0) == 3.0
    assert squeeze(1.0) == 1.0
    shown = [squeeze(z) for z in (1.0, 0.8, 0.6, 0.4, 0.2)]
    steps = [a - b for a, b in zip(shown, shown[1:])]
    assert steps == sorted(steps, reverse=True) and steps[-1] > 0
    assert SQUEEZE_LIMIT < squeeze(0.0) < 0.71


@pytest.mark.parametrize("zoom", [0.2, 0.5, 0.99, 1.0, 4.0, 10.0, 12.5, 25.0, 50.0])
def test_unsqueeze_is_the_inverse(zoom):
    assert unsqueeze(squeeze(zoom)) == pytest.approx(zoom)


def test_stretch_resists_more_and_more():
    assert squeeze(MAX_ZOOM) == MAX_ZOOM
    shown = [squeeze(MAX_ZOOM * ZOOM_STEP**i) for i in range(6)]
    steps = [b - a for a, b in zip(shown, shown[1:])]
    assert steps == sorted(steps, reverse=True) and steps[-1] > 0
    assert MAX_ZOOM < squeeze(1000.0) < STRETCH_LIMIT


def test_zoom_can_leave_the_squeeze_limit():
    assert squeeze(unsqueeze(SQUEEZE_LIMIT) * 20) > 1.0
    assert squeeze(unsqueeze(STRETCH_LIMIT) / 20) < MAX_ZOOM


def test_squeezed_media_is_centred_and_not_zoomed():
    v = make()
    v.set_zoom(0.8, (0, 0), minimum=SQUEEZE_LIMIT)
    assert v.rect() == (100, 300, 800, 400)
    assert not v.zoomed
    v.set_zoom(0.8)  # without `minimum` the window size is the limit
    assert v.zoom == 1.0
    v.set_zoom(12.0, maximum=STRETCH_LIMIT)
    assert v.zoom == 12.0
    v.set_zoom(12.0)  # without `maximum` MAX_ZOOM is the limit
    assert v.zoom == MAX_ZOOM


def test_reset():
    v = make()
    v.set_zoom(4, (0, 0))
    v.reset()
    assert (v.zoom, v.x, v.y) == (1.0, 0.0, 0.0)
