import random

from picrandom.queue import (
    MediaQueue,
    QueueSnapshot,
    default_queue_path,
    default_queue_pos_path,
)
from picrandom.state import default_state_path


def make(n=5):
    return MediaQueue([f"f{i}" for i in range(n)], rng=random.Random(1))


def test_empty():
    q = MediaQueue()
    assert q.current is None
    assert q.next() is None
    assert q.prev() is None
    assert len(q) == 0


def test_order_is_stable_and_cyclic():
    q = make()
    order = q.items
    seen = [q.current] + [q.next() for _ in range(len(order) - 1)]
    assert seen == order
    # wraps to the beginning
    assert q.next() == order[0]
    # and the order did not change
    assert q.items == order


def test_prev_from_start_goes_to_end():
    q = make()
    order = q.items
    assert q.prev() == order[-1]
    assert q.prev() == order[-2]
    assert q.next() == order[-1]
    assert q.next() == order[0]


def test_next_prev_roundtrip():
    q = make()
    start = q.current
    q.next()
    q.next()
    q.prev()
    q.prev()
    assert q.current == start


def test_randomize_resets_index_and_keeps_items():
    q = make(20)
    before = sorted(q.items)
    q.next()
    q.next()
    q.randomize()
    assert q.index == 0
    assert q.current == q.items[0]
    assert sorted(q.items) == before


def test_at_end():
    q = make(3)
    assert not q.at_end
    q.next()
    q.next()
    assert q.at_end


def fixed_queue():
    q = MediaQueue(["a.jpg", "b.mp4", "c.mp4", "d.png"], rng=random.Random(0))
    q._items = ["a.jpg", "b.mp4", "c.mp4", "d.png"]
    q._index = 0
    return q


def not_video(path):
    return not path.endswith(".mp4")


def test_next_matching_skips_items():
    q = fixed_queue()
    assert q.next_matching(not_video) == "d.png"
    assert q.index == 3


def test_next_matching_wraps():
    q = fixed_queue()
    q.next_matching(not_video)
    assert q.next_matching(not_video) == "a.jpg"
    assert q.index == 0


def test_next_matching_without_wrap_stops_at_end():
    q = fixed_queue()
    q.next_matching(not_video, wrap=False)
    assert q.next_matching(not_video, wrap=False) is None
    assert q.index == 3
    q._index = 1
    assert q.next_matching(not_video, wrap=False) == "d.png"


def test_next_matching_none_matches():
    q = MediaQueue(["a.mp4", "b.mp4"])
    assert q.next_matching(not_video) is None
    assert q.index == 0
    assert MediaQueue().next_matching(not_video) is None


def test_single_item():
    q = MediaQueue(["a"])
    assert q.next() == "a"
    assert q.prev() == "a"
    assert q.at_end


def test_refresh_drops_missing_and_appends_new():
    q = fixed_queue()
    q._index = 2  # c.mp4
    changed = q.refresh(["a.jpg", "c.mp4", "e.png", "f.png"])
    assert not changed
    assert q.items[:2] == ["a.jpg", "c.mp4"]
    assert sorted(q.items[2:]) == ["e.png", "f.png"]
    assert q.current == "c.mp4"
    assert q.index == 1


def test_refresh_current_removed_moves_to_next_survivor():
    q = fixed_queue()
    q._index = 1  # b.mp4
    changed = q.refresh(["a.jpg", "c.mp4", "d.png"])
    assert changed
    assert q.items == ["a.jpg", "c.mp4", "d.png"]
    assert q.current == "c.mp4"


def test_refresh_current_removed_at_end_clamps():
    q = fixed_queue()
    q._index = 3
    assert q.refresh(["a.jpg", "b.mp4"])
    assert q.current == "b.mp4"


def test_refresh_to_empty_and_from_empty():
    q = fixed_queue()
    assert q.refresh([])
    assert len(q) == 0 and q.current is None
    assert q.refresh(["x", "y"])
    assert sorted(q.items) == ["x", "y"]
    assert q.index == 0


def test_refresh_without_changes_keeps_order():
    q = fixed_queue()
    q._index = 2
    assert not q.refresh(["d.png", "c.mp4", "b.mp4", "a.jpg"])
    assert q.items == ["a.jpg", "b.mp4", "c.mp4", "d.png"]
    assert q.index == 2


def test_restore_preserves_order_and_clamps_index():
    q = MediaQueue()
    q.restore(["c.jpg", "a.jpg", "b.jpg"], 1)
    assert q.items == ["c.jpg", "a.jpg", "b.jpg"]
    assert q.index == 1
    assert q.current == "a.jpg"

    q.restore(["c.jpg", "a.jpg"], 99)
    assert q.index == 1
    q.restore(["c.jpg", "a.jpg"], -5)
    assert q.index == 0
    q.restore([], 3)
    assert q.items == []
    assert q.index == 0
    assert q.current is None


def test_restore_then_refresh_keeps_order_and_position():
    q = MediaQueue(rng=random.Random(0))
    q.restore(["/d/3.jpg", "/d/1.jpg", "/d/2.jpg"], 1)
    q.refresh(["/d/1.jpg", "/d/2.jpg", "/d/4.jpg"])
    assert q.items == ["/d/1.jpg", "/d/2.jpg", "/d/4.jpg"]
    assert q.current == "/d/1.jpg"
    assert q.index == 0


def test_queue_snapshot_roundtrip_and_path(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    q_path = default_queue_path()
    pos_path = default_queue_pos_path()
    assert q_path == tmp_path / "picrandom" / "queue.json"
    assert pos_path == tmp_path / "picrandom" / "queue-pos"
    assert q_path != default_state_path()

    snap = QueueSnapshot(
        sources=["/photos", "/other/d.jpg"],
        items=["/photos/b.jpg", "/photos/a.jpg", "/photos/c.mp4"],
        index=2,
    )
    snap.save()
    assert '"index"' not in q_path.read_text(encoding="utf-8")
    assert pos_path.read_text(encoding="utf-8").strip() == "2"
    loaded = QueueSnapshot.load()
    assert loaded == snap
    assert not default_state_path().exists()


def test_queue_snapshot_invalid_data(tmp_path):
    p = tmp_path / "queue.json"
    pos = tmp_path / "queue-pos"
    assert QueueSnapshot.load(p) == QueueSnapshot()

    p.write_text("{corrupt")
    assert QueueSnapshot.load(p) == QueueSnapshot()

    p.write_text('{"sources": ["/x", "", 5], "items": ["a", "", 5, "b"]}')
    pos.write_text("10\n")
    loaded = QueueSnapshot.load(p)
    assert loaded.sources == ["/x"]
    assert loaded.items == ["a", "b"]
    assert loaded.index == 1

    pos.write_text("-5\n")
    assert QueueSnapshot.load(p).index == 0

    pos.write_text("not-an-int\n")
    assert QueueSnapshot.load(p).index == 0


def test_queue_snapshot_save_position(tmp_path):
    p = tmp_path / "queue.json"
    pos = tmp_path / "queue-pos"
    snap = QueueSnapshot(sources=["/x"], items=["/x/a.jpg", "/x/b.jpg"], index=0)
    snap.save(p)
    ino_before = p.stat().st_ino

    snap.index = 1
    snap.save_position(p)
    assert p.stat().st_ino == ino_before
    assert pos.read_text(encoding="utf-8").strip() == "1"
    assert QueueSnapshot.load(p) == snap


def test_queue_snapshot_clear(tmp_path):
    p = tmp_path / "queue.json"
    pos = tmp_path / "queue-pos"
    QueueSnapshot(sources=["/x"], items=["/x/a.jpg"], index=0).save(p)
    assert p.exists() and pos.exists()
    QueueSnapshot.clear(p)
    assert not p.exists() and not pos.exists()
    QueueSnapshot.clear(p)  # missing files are a no-op
