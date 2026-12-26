import pytest

from picrandom.queue import QueueSnapshot, default_queue_path, default_queue_pos_path
from picrandom.session import Session
from picrandom.settings import Settings
from picrandom.state import State

ONE, TWO = "window 1", "window 2"


@pytest.fixture(autouse=True)
def state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))


def make(**settings):
    settings = Settings(**{"persist_queue": True, **settings})
    return Session(settings, State()), settings


def queue_of(folder, index=0):
    return QueueSnapshot([folder], [f"{folder}/2.jpg", f"{folder}/1.jpg"], index)


def test_opened_paths_and_queue_are_saved():
    session, _ = make()
    session.opened(ONE, ["/a", "/b.jpg"])
    assert State.load().last_opened == ["/a", "/b.jpg"]
    session.save_queue(ONE, queue_of("/a", 1))
    assert session.saved_queue(["/a"]) == queue_of("/a", 1)
    assert session.saved_queue(["/a", "/b.jpg"]) is None


def test_only_the_window_opened_last_writes():
    session, _ = make()
    session.opened(ONE, ["/a"])
    session.opened(TWO, ["/b"])
    session.save_queue(TWO, queue_of("/b"))
    session.save_queue(ONE, queue_of("/a"))
    assert State.load().last_opened == ["/b"]
    assert QueueSnapshot.load() == queue_of("/b")
    session.opened(ONE, ["/c"])
    session.save_queue(ONE, queue_of("/c"))
    assert QueueSnapshot.load() == queue_of("/c")


def test_closed_owner_leaves_its_session():
    session, _ = make()
    session.opened(ONE, ["/a"])
    session.opened(TWO, ["/b"])
    session.save_queue(TWO, queue_of("/b"))
    session.release(ONE)
    assert session.owner is TWO
    session.release(TWO)
    assert session.owner is None
    session.save_queue(ONE, queue_of("/a"))
    session.settings_changed()
    assert State.load().last_opened == ["/b"]
    assert QueueSnapshot.load() == queue_of("/b")


def test_empty_queue_does_not_replace_the_saved_one():
    session, _ = make()
    session.opened(ONE, ["/a"])
    session.save_queue(ONE, queue_of("/a", 1))
    session.save_queue(ONE, QueueSnapshot(["/a"]))
    assert session.saved_queue(["/a"]) == queue_of("/a", 1)


def test_flush_by_the_owner_and_without_an_owner():
    session, _ = make()
    for close_first in (False, True):
        session.opened(ONE, ["/a"])
        session.save_queue(ONE, queue_of("/a"))
        if close_first:
            session.release(ONE)
        session.flush(TWO if close_first else ONE)
        assert State.load().last_opened == []
        assert not default_queue_path().exists()
        assert not default_queue_pos_path().exists()
        assert session.owner is None


def test_flush_does_not_touch_the_session_of_another_window():
    session, _ = make()
    session.opened(ONE, ["/a"])
    session.save_queue(ONE, queue_of("/a"))
    session.flush(TWO)
    assert session.owner is ONE
    assert State.load().last_opened == ["/a"]
    assert QueueSnapshot.load() == queue_of("/a")


def test_toggling_remember_last_location():
    session, settings = make(remember_last_location=False)
    session.opened(ONE, ["/a"])
    assert State.load().last_opened == []
    settings.remember_last_location = True
    session.settings_changed()
    assert State.load().last_opened == ["/a"]
    settings.remember_last_location = False
    session.settings_changed()
    assert State.load().last_opened == []


def test_toggling_persist_queue():
    session, settings = make(persist_queue=False)
    session.opened(ONE, ["/a"])
    session.save_queue(ONE, queue_of("/a", 1))
    assert not default_queue_path().exists()
    settings.persist_queue = True
    session.settings_changed()
    assert QueueSnapshot.load() == queue_of("/a", 1)
    settings.persist_queue = False
    assert session.saved_queue(["/a"]) is None
    session.settings_changed()
    assert not default_queue_path().exists()
    assert not default_queue_pos_path().exists()
    assert State.load().last_opened == ["/a"]  # the settings are independent


def test_changing_position_does_not_rewrite_queue_json():
    session, _ = make()
    session.opened(ONE, ["/a"])
    session.save_queue(ONE, queue_of("/a", 0))
    ino_before = default_queue_path().stat().st_ino

    session.save_queue(ONE, queue_of("/a", 1))
    assert default_queue_path().stat().st_ino == ino_before
    assert QueueSnapshot.load() == queue_of("/a", 1)
