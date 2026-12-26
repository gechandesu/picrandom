"""Automatic slideshow timer (uses the GLib main loop)."""

from __future__ import annotations

import time
from collections.abc import Callable

from gi.repository import GLib


class Slideshow:
    """Drives automatic advancing through the media queue.

    `advance` is called when it is time to show the next item; it must return
    False when the slideshow cannot continue (end of queue without looping),
    in which case the slideshow stops on the current item.

    The slideshow can also be temporarily suspended (for example while a menu
    is open): it stays "running", but the countdown for the current item is
    frozen and continues with the remaining time on `resume()`.
    """

    def __init__(
        self,
        advance: Callable[[], bool],
        on_running_changed: Callable[[bool], None],
    ) -> None:
        self._advance = advance
        self._on_running_changed = on_running_changed
        self._running = False
        self._source = 0
        self._suspended = False
        self._timed = False
        self._deadline = 0.0  # time.monotonic() value when the timer fires
        self._remaining_ms: int | None = None  # frozen countdown while suspended
        self._finished_while_suspended = False
        self.interval_seconds = 5.0

    @property
    def running(self) -> bool:
        return self._running

    @property
    def suspended(self) -> bool:
        return self._suspended

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._on_running_changed(True)

    def stop(self) -> None:
        self._cancel_timer()
        self._remaining_ms = None
        self._finished_while_suspended = False
        if not self._running:
            return
        self._running = False
        self._on_running_changed(False)

    def arm(self, timed: bool) -> None:
        """(Re)start waiting for the current item.

        `timed` is False for items that signal their own end (videos); the
        owner then calls `item_finished()`.
        """
        self._cancel_timer()
        self._timed = timed
        self._remaining_ms = None
        self._finished_while_suspended = False
        if not (self._running and timed):
            return
        ms = max(1, int(round(self.interval_seconds * 1000)))
        if self._suspended:
            self._remaining_ms = ms  # starts counting down on resume()
        else:
            self._schedule(ms)

    def item_finished(self) -> None:
        """The current self-timed item (a video) has ended."""
        if not self._running:
            return
        if self._suspended:
            self._finished_while_suspended = True
            return
        self._step()

    def suspend(self) -> None:
        """Freeze the countdown without stopping the slideshow."""
        if self._suspended:
            return
        self._suspended = True
        if self._source:
            left = int((self._deadline - time.monotonic()) * 1000)
            self._remaining_ms = max(1, left)
            self._cancel_timer()

    def resume(self) -> None:
        """Continue after `suspend()` with the time that was left."""
        if not self._suspended:
            return
        self._suspended = False
        if not self._running:
            return
        if self._finished_while_suspended:
            self._finished_while_suspended = False
            self._step()
        elif self._timed and self._remaining_ms is not None:
            self._schedule(self._remaining_ms)
        self._remaining_ms = None

    def _schedule(self, ms: int) -> None:
        self._deadline = time.monotonic() + ms / 1000
        self._source = GLib.timeout_add(ms, self._on_timeout)

    def _cancel_timer(self) -> None:
        if self._source:
            GLib.source_remove(self._source)
            self._source = 0

    def _on_timeout(self) -> bool:
        self._source = 0
        self._step()
        return GLib.SOURCE_REMOVE

    def _step(self) -> None:
        if not self._advance():
            self.stop()
