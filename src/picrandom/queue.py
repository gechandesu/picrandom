"""Cyclic random media queue (pure Python, no GTK)."""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from picrandom.state import default_state_dir
from picrandom.storage import load_json, load_text, save_json, save_text


def default_queue_path() -> Path:
    return default_state_dir() / "queue.json"


def default_queue_pos_path() -> Path:
    return default_state_dir() / "queue-pos"


def _pos_path_for(queue_path: Path) -> Path:
    return queue_path.with_name("queue-pos")


def _load_position(path: Path) -> int:
    text = load_text(path)
    if text is None:
        return 0
    try:
        return int(text.strip())
    except ValueError:
        return 0


@dataclass
class QueueSnapshot:
    """Persisted media queue: its sources, ordered file list, and current index."""

    # Files and directories the queue was built from.
    sources: list[str] = field(default_factory=list)
    items: list[str] = field(default_factory=list)
    index: int = 0

    @classmethod
    def from_dict(cls, data: object) -> "QueueSnapshot":
        s = cls()
        if not isinstance(data, dict):
            return s
        sources = data.get("sources")
        if isinstance(sources, list):
            s.sources = [p for p in sources if isinstance(p, str) and p]
        items = data.get("items")
        if isinstance(items, list):
            s.items = [p for p in items if isinstance(p, str) and p]
        return s

    def to_dict(self) -> dict:
        return {
            "sources": list(self.sources),
            "items": list(self.items),
        }

    @classmethod
    def load(cls, path: Path | None = None) -> "QueueSnapshot":
        path = path or default_queue_path()
        snap = cls.from_dict(load_json(path))
        if snap.items:
            pos = _load_position(_pos_path_for(path))
            snap.index = max(0, min(pos, len(snap.items) - 1))
        return snap

    def save(self, path: Path | None = None) -> None:
        path = path or default_queue_path()
        save_json(path, self.to_dict(), tmp_prefix=".queue-")
        self.save_position(path)

    def save_position(self, path: Path | None = None) -> None:
        """Write only the current index to `queue-pos` without rewriting `queue.json`."""
        path = path or default_queue_path()
        save_text(_pos_path_for(path), f"{self.index}\n", tmp_prefix=".queue-pos-")

    @classmethod
    def clear(cls, path: Path | None = None) -> None:
        """Delete the saved queue and position, if there are any."""
        path = path or default_queue_path()
        for p in (path, _pos_path_for(path)):
            try:
                p.unlink()
            except OSError:
                pass


class MediaQueue:
    """A shuffled, cyclic list of media paths with a current position.

    The order is fixed until `randomize()` is called, so moving next/prev
    always visits items in the same order.
    """

    def __init__(
        self,
        items: Iterable[str] = (),
        rng: random.Random | None = None,
    ) -> None:
        self._rng = rng or random.Random()
        self._items: list[str] = []
        self._index = 0
        self.set_items(items)

    def set_items(self, items: Iterable[str]) -> None:
        """Replace content with `items`, shuffled, and go to the first."""
        self._items = list(items)
        self.randomize()

    def restore(self, items: Iterable[str], index: int = 0) -> None:
        """Replace content with `items` in the given order and position."""
        self._items = list(items)
        if not self._items:
            self._index = 0
        else:
            self._index = max(0, min(index, len(self._items) - 1))

    def refresh(self, files: Iterable[str]) -> bool:
        """Sync the queue with a fresh file listing without reshuffling it.

        Files that no longer exist are dropped, new files are appended in
        random order. The current item is kept if it still exists; otherwise
        the position moves to the next surviving item. Returns True if the
        current item changed.
        """
        current = self.current
        wanted = set(files)
        kept: list[str] = []
        survivors_before = 0
        for i, path in enumerate(self._items):
            if path in wanted:
                kept.append(path)
                if i < self._index:
                    survivors_before += 1
        known = set(kept)
        added = [p for p in wanted if p not in known]
        added.sort()
        self._rng.shuffle(added)
        self._items = kept + added
        if current is not None and current in known:
            self._index = kept.index(current)
        else:
            self._index = survivors_before
        if self._index >= len(self._items):
            self._index = max(0, len(self._items) - 1)
        return self.current != current

    def randomize(self) -> None:
        """Reshuffle the queue; current item becomes the first of the new queue."""
        self._rng.shuffle(self._items)
        self._index = 0

    def __len__(self) -> int:
        return len(self._items)

    @property
    def items(self) -> list[str]:
        return list(self._items)

    @property
    def index(self) -> int:
        return self._index

    @property
    def current(self) -> str | None:
        if not self._items:
            return None
        return self._items[self._index]

    @property
    def at_end(self) -> bool:
        """True if the current item is the last in the queue."""
        return bool(self._items) and self._index == len(self._items) - 1

    def next(self) -> str | None:
        """Advance, wrapping from the last item to the first."""
        if not self._items:
            return None
        self._index = (self._index + 1) % len(self._items)
        return self.current

    def next_matching(
        self, predicate: Callable[[str], bool], wrap: bool = True
    ) -> str | None:
        """Advance to the next item for which `predicate` is true.

        With `wrap=False` the search stops at the end of the queue. Returns
        None, leaving the position unchanged, if no item matches.
        """
        n = len(self._items)
        for step in range(1, n + 1):
            i = self._index + step
            if i >= n and not wrap:
                return None
            i %= n
            if predicate(self._items[i]):
                self._index = i
                return self._items[i]
        return None

    def prev(self) -> str | None:
        """Step back, wrapping from the first item to the last."""
        if not self._items:
            return None
        self._index = (self._index - 1) % len(self._items)
        return self.current
