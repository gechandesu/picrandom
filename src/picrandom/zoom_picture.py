"""Widget that draws a paintable with zoom and panning."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Graphene, Gsk, Gtk  # noqa: E402

from picrandom.zoom import (  # noqa: E402
    MAX_ZOOM,
    MIN_ZOOM,
    SQUEEZE_LIMIT,
    STRETCH_LIMIT,
    Viewport,
    squeeze,
    unsqueeze,
)

SPRING_BACK_MS = 250
SLIDE_MS = 250


class ZoomPicture(Gtk.Widget):
    """Like Gtk.Picture, but the content can be zoomed and moved.

    Works for any paintable, so a video keeps playing while it is zoomed.
    Replacing the paintable keeps the zoom (GIF frames are separate
    paintables); call `reset_zoom()` when different media is shown.
    """

    __gtype_name__ = "PicRandomZoomPicture"

    def __init__(self) -> None:
        super().__init__()
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self._paintable: Gdk.Paintable | None = None
        self._handlers: list[int] = []
        self._fill = False
        self._viewport = Viewport()
        self._spring_back = Adw.TimedAnimation.new(
            self,
            MIN_ZOOM,
            MIN_ZOOM,
            SPRING_BACK_MS,
            Adw.CallbackAnimationTarget.new(self._on_spring_back),
        )
        self._spring_back.set_easing(Adw.Easing.EASE_OUT_CUBIC)

        # Sideways shift of the content, and the frame that it pushes out:
        # its picture and its position relative to the content.
        self._slide_x = 0.0
        self._outgoing: tuple[Gsk.RenderNode, float] | None = None
        self._slide_animation = Adw.TimedAnimation.new(
            self, 0.0, 0.0, SLIDE_MS, Adw.CallbackAnimationTarget.new(self._on_slide)
        )
        self._slide_animation.set_easing(Adw.Easing.EASE_OUT_CUBIC)
        self._slide_animation.connect("done", lambda _a: self.reset_slide())

    # -- content ------------------------------------------------------------

    def set_paintable(self, paintable: Gdk.Paintable | None) -> None:
        if self._paintable is not None:
            for handler in self._handlers:
                self._paintable.disconnect(handler)
        self._paintable = paintable
        self._handlers = []
        if paintable is not None:
            self._handlers = [
                paintable.connect("invalidate-contents", lambda _p: self.queue_draw()),
                paintable.connect("invalidate-size", lambda _p: self._reconfigure()),
            ]
        self._reconfigure()

    def set_fill(self, fill: bool) -> None:
        """Cover the whole widget (cropping the content) instead of fitting inside."""
        self._fill = fill
        self._reconfigure()

    def _reconfigure(self) -> None:
        p = self._paintable
        media = (p.get_intrinsic_width(), p.get_intrinsic_height()) if p is not None else (0, 0)
        self._viewport.configure(media, (self.get_width(), self.get_height()), self._fill)
        self.queue_draw()

    # -- zoom ---------------------------------------------------------------

    @property
    def zoom(self) -> float:
        return self._viewport.zoom

    @property
    def zoomed(self) -> bool:
        return self._viewport.zoomed

    @property
    def offset(self) -> tuple[float, float]:
        return (self._viewport.x, self._viewport.y)

    def set_zoom(self, zoom: float, anchor: tuple[float, float] | None = None) -> None:
        """Zoom around `anchor` (widget coordinates, default: the centre)."""
        if self._paintable is None:
            return
        self._spring_back.pause()
        self._viewport.set_zoom(zoom, anchor)
        self.queue_draw()

    @property
    def requested_zoom(self) -> float:
        """The zoom to continue from with `set_elastic_zoom()`."""
        return unsqueeze(self._viewport.zoom)

    def set_elastic_zoom(self, zoom: float, anchor: tuple[float, float] | None = None) -> None:
        """Like `set_zoom()`, but the media can temporarily go past the zoom limits.

        Call `release_zoom()` when the user lets go to return to the nearest limit.
        """
        if self._paintable is None:
            return
        self._spring_back.pause()
        self._viewport.set_zoom(
            squeeze(zoom), anchor, minimum=SQUEEZE_LIMIT, maximum=STRETCH_LIMIT
        )
        self.queue_draw()

    def hold_zoom(self) -> None:
        """Stop returning to the limit: the user took hold of the media again."""
        self._spring_back.pause()

    def release_zoom(self) -> None:
        """Animate squeezed or stretched media back to [MIN_ZOOM, MAX_ZOOM]."""
        if MIN_ZOOM <= self._viewport.zoom <= MAX_ZOOM:
            return
        if self._spring_back.get_state() == Adw.AnimationState.PLAYING:
            return
        target = MIN_ZOOM if self._viewport.zoom < MIN_ZOOM else MAX_ZOOM
        self._spring_back.reset()
        self._spring_back.set_value_from(self._viewport.zoom)
        self._spring_back.set_value_to(target)
        self._spring_back.play()

    def _on_spring_back(self, value: float) -> None:
        # reset() also reports a value; only a running animation may zoom.
        if self._spring_back.get_state() in (
            Adw.AnimationState.PLAYING,
            Adw.AnimationState.FINISHED,
        ):
            self._viewport.set_zoom(value, minimum=SQUEEZE_LIMIT, maximum=STRETCH_LIMIT)
            self.queue_draw()

    def reset_zoom(self) -> None:
        self._spring_back.pause()
        self._viewport.reset()
        self.queue_draw()

    def move_to(self, x: float, y: float) -> None:
        self._viewport.move_to(x, y)
        self.queue_draw()

    # -- sliding ------------------------------------------------------------

    @property
    def slide(self) -> float:
        return self._slide_x

    def set_slide(self, x: float) -> None:
        """Shift the content sideways, following a finger."""
        self.reset_slide()
        self._slide_x = x

    def reset_slide(self) -> None:
        """Put the content in its place at once."""
        self._slide_animation.pause()
        self._slide_x = 0.0
        self._outgoing = None
        self.queue_draw()

    def slide_back(self) -> None:
        """Animate shifted content back to its place."""
        if self._slide_x:
            self._play_slide(self._slide_x)

    def capture(self) -> Gsk.RenderNode | None:
        """The current frame, to be passed to `slide_in()` after it was replaced."""
        snapshot = Gtk.Snapshot()
        self._snapshot_content(snapshot)
        return snapshot.to_node()

    def slide_in(self, outgoing: Gsk.RenderNode | None, x: float, direction: int) -> None:
        """Animate the content in, pushing out `outgoing`, which is shifted by `x`.

        `direction` is +1 to come from the right and -1 to come from the left.
        """
        distance = direction * self.get_width()
        self.reset_slide()
        if outgoing is not None:
            self._outgoing = (outgoing, -distance)
        self._play_slide(x + distance)

    def _play_slide(self, start: float) -> None:
        self._slide_x = start
        self._slide_animation.set_value_from(start)
        self._slide_animation.play()

    def _on_slide(self, value: float) -> None:
        self._slide_x = value
        self.queue_draw()

    # -- Gtk.Widget ---------------------------------------------------------

    def do_measure(self, _orientation: Gtk.Orientation, _for_size: int):
        return (0, 0, -1, -1)  # takes whatever space it is given

    def do_size_allocate(self, _width: int, _height: int, _baseline: int) -> None:
        self._reconfigure()

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        snapshot.save()
        snapshot.translate(Graphene.Point().init(self._slide_x, 0))
        self._snapshot_content(snapshot)
        if self._outgoing is not None:
            node, x = self._outgoing
            snapshot.translate(Graphene.Point().init(x, 0))
            snapshot.append_node(node)
        snapshot.restore()

    def _snapshot_content(self, snapshot: Gtk.Snapshot) -> None:
        if self._paintable is None:
            return
        x, y, width, height = self._viewport.rect()
        if width <= 0 or height <= 0:
            return
        snapshot.save()
        snapshot.translate(Graphene.Point().init(x, y))
        self._paintable.snapshot(snapshot, width, height)
        snapshot.restore()
