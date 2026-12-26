import time

from gi.repository import GLib

from picrandom.slideshow import Slideshow


def pump(seconds: float) -> None:
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.002)


def make(interval=0.2, results=None):
    calls = []
    states = []

    def advance():
        calls.append(time.monotonic())
        return True if results is None else results.pop(0)

    show = Slideshow(advance, states.append)
    show.interval_seconds = interval
    return show, calls, states


def test_advances_on_timer_only_while_running():
    show, calls, states = make(0.1)
    show.arm(timed=True)
    pump(0.25)
    assert calls == []  # not started
    show.start()
    show.arm(timed=True)
    pump(0.15)
    assert len(calls) == 1
    assert states == [True]
    show.stop()


def test_suspend_freezes_and_resume_keeps_remaining_time():
    show, calls, _ = make(0.4)
    show.start()
    show.arm(timed=True)
    pump(0.25)
    show.suspend()
    assert show.running and show.suspended
    pump(0.6)
    assert calls == []  # frozen
    show.resume()
    t_resume = time.monotonic()
    pump(0.05)
    assert calls == []  # about 0.15 s still left
    pump(0.25)
    assert len(calls) == 1
    assert 0.08 < calls[0] - t_resume < 0.3
    show.stop()


def test_arm_while_suspended_waits_for_resume():
    show, calls, _ = make(0.1)
    show.start()
    show.suspend()
    show.arm(timed=True)
    pump(0.3)
    assert calls == []
    show.resume()
    pump(0.2)
    assert len(calls) == 1
    show.stop()


def test_video_finished_while_suspended_is_deferred():
    show, calls, _ = make(10)
    show.start()
    show.arm(timed=False)
    show.suspend()
    show.item_finished()
    assert calls == []
    show.resume()
    assert len(calls) == 1
    show.stop()


def test_stop_while_suspended_does_not_advance_after_resume():
    show, calls, states = make(0.1)
    show.start()
    show.arm(timed=True)
    show.suspend()
    show.stop()
    show.resume()
    pump(0.25)
    assert calls == []
    assert states == [True, False]


def test_advance_false_stops_slideshow():
    show, calls, states = make(0.05, results=[False])
    show.start()
    show.arm(timed=True)
    pump(0.15)
    assert len(calls) == 1
    assert not show.running
    assert states == [True, False]
