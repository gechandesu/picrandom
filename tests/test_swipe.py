import pytest

from picrandom.swipe import SwipeTracker


def swipe(points, start=0.0):
    tracker = SwipeTracker(start)
    for time, x in points:
        tracker.update(time, x)
    return tracker


@pytest.mark.parametrize(("x", "expected"), [(-400, 1), (400, -1), (-150, 0), (150, 0), (0, 0)])
def test_slow_swipe_depends_on_distance(x, expected):
    tracker = swipe([(0.0, 0), (1.0, x), (2.0, x)])
    assert tracker.result(2.0, 1000) == expected


@pytest.mark.parametrize(("x", "expected"), [(-80, 1), (80, -1)])
def test_short_flick_is_enough(x, expected):
    assert swipe([(0.0, 0), (0.05, x)]).result(0.06, 1000) == expected


def test_finger_that_stopped_is_not_a_flick():
    tracker = swipe([(0.0, 0), (0.05, -80)])
    assert tracker.velocity(0.5) == 0.0
    assert tracker.result(0.5, 1000) == 0


def test_flick_back_cancels_a_long_swipe():
    assert swipe([(0.0, 0), (1.0, -600), (1.05, -500)]).result(1.05, 1000) == 0


def test_offset_starts_where_the_swipe_was_recognised():
    tracker = SwipeTracker(-12)
    assert tracker.offset == 0
    tracker.update(0.0, -50)
    assert tracker.offset == -38
