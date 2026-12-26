"""What is remembered between launches, and by which window (no GTK).

The session consists of the opened paths (`State.last_opened`) and the queue
(`queue.json`). Several windows share it, so only its owner, the window where
files or directories were opened last, may write it. This keeps the paths and
the queue consistent with each other.
"""

from __future__ import annotations

from picrandom.queue import QueueSnapshot
from picrandom.settings import Settings
from picrandom.state import State


class Session:
    def __init__(self, settings: Settings, state: State) -> None:
        self._settings = settings
        self._state = state
        self._owner: object | None = None
        # What the owner shows. Tracked even while the settings forbid saving,
        # so it can be saved as soon as they are turned on.
        self._sources: list[str] = []
        self._snapshot: QueueSnapshot | None = None
        # What is currently written to `queue.json` and `queue-pos`, so moving
        # through the queue only rewrites `queue-pos`.
        self._saved_queue: tuple[list[str], list[str]] | None = None
        self._saved_index: int | None = None

    @property
    def owner(self) -> object | None:
        """The window that writes the session, or None."""
        return self._owner

    def claim(self, owner: object) -> None:
        """Make `owner` the only window that writes the session."""
        self._owner = owner
        self._sources = []
        self._snapshot = None
        self._saved_queue = None
        self._saved_index = None

    def release(self, owner: object) -> None:
        """`owner` is closed or empty. What has been saved so far is kept."""
        if self._owner is owner:
            self.claim(None)

    def opened(self, owner: object, sources: list[str]) -> None:
        """Files and directories were opened in `owner`, which takes over the session."""
        self.claim(owner)
        self._sources = list(sources)
        if self._settings.remember_last_location:
            self._remember(self._sources)

    def saved_queue(self, sources: list[str]) -> QueueSnapshot | None:
        """The saved queue, if there is one that was built from `sources`."""
        if not self._settings.persist_queue:
            return None
        saved = QueueSnapshot.load()
        if saved.items and set(saved.sources) == set(sources):
            self._saved_queue = (list(saved.sources), list(saved.items))
            self._saved_index = saved.index
            return saved
        return None

    def save_queue(self, owner: object, snapshot: QueueSnapshot) -> None:
        """Save the queue of `owner`; ignored for any other window.

        An empty queue does not replace a saved one: the directory may be on a
        disk that is not mounted at the moment.
        """
        if self._owner is not owner or not snapshot.items:
            return
        self._snapshot = snapshot
        if self._settings.persist_queue:
            self._write_queue(snapshot)

    def flush(self, owner: object) -> None:
        """Forget the session, unless it belongs to another open window."""
        if self._owner is not None and self._owner is not owner:
            return
        self.claim(None)
        self._remember([])
        QueueSnapshot.clear()

    def settings_changed(self) -> None:
        """Delete what must not be kept any more, save what must be kept now."""
        if not self._settings.remember_last_location:
            self._remember([])
        elif self._owner is not None:
            self._remember(self._sources)
        if not self._settings.persist_queue:
            QueueSnapshot.clear()
            self._saved_queue = None
            self._saved_index = None
        elif self._snapshot is not None:
            self._write_queue(self._snapshot)

    def _write_queue(self, snapshot: QueueSnapshot) -> None:
        key = (snapshot.sources, snapshot.items)
        if self._saved_queue != key:
            snapshot.save()
            self._saved_queue = (list(snapshot.sources), list(snapshot.items))
            self._saved_index = snapshot.index
        elif self._saved_index != snapshot.index:
            snapshot.save_position()
            self._saved_index = snapshot.index

    def _remember(self, sources: list[str]) -> None:
        if self._state.last_opened != sources:
            self._state.last_opened = list(sources)
            self._state.save()
