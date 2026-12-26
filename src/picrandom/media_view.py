"""Widget that displays an image, an animated GIF or a video.

Media is always scaled proportionally to the size of the widget. While the
pointer moves over the view, previous/next buttons (and, for videos, a control
panel) fade in; a right click opens a context menu for the current file.
Media can be zoomed, and moved by dragging while it is zoomed in. When not
zoomed, dragging horizontally switches files.

On a touchscreen a tap shows or hides the buttons, a long press opens the
context menu and a horizontal swipe switches files.
"""

from __future__ import annotations

import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk  # noqa: E402

from picrandom.i18n import _  # noqa: E402
from picrandom.scanner import MediaKind, classify  # noqa: E402
from picrandom.swipe import SWIPE_THRESHOLD, SwipeTracker  # noqa: E402
from picrandom.zoom import ZOOM_STEP  # noqa: E402
from picrandom.zoom_picture import ZoomPicture  # noqa: E402

HIDE_BUTTONS_DELAY_MS = 2000
TOUCH_HIDE_BUTTONS_DELAY_MS = 3500  # a finger needs longer to reach a button
DRAG_THRESHOLD = 6  # pixels; a shorter movement is still a click
TOUCHPAD_FILE_STEP = 100.0  # pixels of vertical scrolling that switch one file
TOUCHPAD_PAN_STEP = 40.0  # pixels per scroll unit when X11 reports steps
ERROR_FINISH_DELAY_MS = 500
MIN_GIF_FRAME_MS = 20

_PRESS_EVENTS = (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.TOUCH_BEGIN)
_RELEASE_EVENTS = (
    Gdk.EventType.BUTTON_RELEASE,
    Gdk.EventType.TOUCH_END,
    Gdk.EventType.TOUCH_CANCEL,
    Gdk.EventType.GRAB_BROKEN,
)


def is_touch(controller: Gtk.EventController) -> bool:
    """True if the event being handled comes from a touchscreen."""
    device = controller.get_current_event_device()
    return device is not None and device.get_source() == Gdk.InputSource.TOUCHSCREEN


def format_time(microseconds: int) -> str:
    """Format a GTK media timestamp (microseconds) as m:ss or h:mm:ss."""
    seconds = max(0, int(microseconds // 1_000_000))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def volume_icon(muted: bool, volume: float) -> str:
    if muted or volume <= 0.0:
        return "audio-volume-muted-symbolic"
    if volume < 0.34:
        return "audio-volume-low-symbolic"
    if volume < 0.67:
        return "audio-volume-medium-symbolic"
    return "audio-volume-high-symbolic"


class MediaView(Gtk.Overlay):
    """Displays one media file at a time."""

    __gsignals__ = {
        # Emitted when a video reached its end (or failed to play).
        "video-finished": (GObject.SignalFlags.RUN_FIRST, None, ()),
        # Emitted when the user toggles mute in the video panel.
        "loop-changed": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),
        "muted-changed": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),
        # Emitted when the user moves the volume slider.
        "volume-changed": (GObject.SignalFlags.RUN_FIRST, None, (float,)),
        # Emitted when the context menu is shown or hidden.
        "context-menu-visible": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),
        # Emitted for each wheel step over the view: +1 (down) or -1 (up).
        "scroll-step": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        # Emitted when a swipe asks for the next (+1) or the previous (-1) file.
        "swiped": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        # Emitted when the buttons are shown by a tap, and when they hide again.
        "touch-controls": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),
    }

    def __init__(self) -> None:
        super().__init__()
        self.add_css_class("picrandom-view")
        self.set_hexpand(True)
        self.set_vexpand(True)

        self._picture = ZoomPicture()
        self._picture.set_hexpand(True)
        self._picture.set_vexpand(True)
        self.set_child(self._picture)

        self._error_label = Gtk.Label()
        self._error_label.add_css_class("picrandom-error")
        self._error_label.set_wrap(True)
        self._error_label.set_halign(Gtk.Align.CENTER)
        self._error_label.set_valign(Gtk.Align.CENTER)
        self._error_label.set_visible(False)
        self.add_overlay(self._error_label)
        self.set_measure_overlay(self._error_label, False)

        self._kind: MediaKind | None = None
        self._media_file: Gtk.MediaFile | None = None
        self._media_handlers: list[int] = []
        self._gif_iter: GdkPixbuf.PixbufAnimationIter | None = None
        self._gif_source = 0
        self._error_source = 0
        self._end_source = 0
        self._end_handled = False
        self._failed = False

        self._autoplay = True

        # Audio state applied to every video.
        self._muted = True
        self._volume = 1.0
        self._loop = False
        self._loop_allowed = True
        self._dragging = False
        self._last_shown_second = -1
        self._last_pointer: tuple[float, float] | None = None

        self._hover_trackers: list[Gtk.EventControllerMotion] = []
        self._controls_visible = False
        self._nav_allowed = True
        self._prev_button = self._make_nav_button(
            "go-previous-symbolic", "win.prev", Gtk.Align.START, _("Previous")
        )
        self._next_button = self._make_nav_button(
            "go-next-symbolic", "win.next", Gtk.Align.END, _("Next")
        )
        self._build_controls()
        self._hide_source = 0
        self._shown_by_touch = False

        motion = Gtk.EventControllerMotion()
        motion.connect("enter", self._on_pointer_activity)
        motion.connect("motion", self._on_pointer_activity)
        motion.connect("leave", self._on_pointer_leave)
        self.add_controller(motion)

        # Double click toggles fullscreen, a tap toggles the buttons.
        double_click = Gtk.GestureClick()
        double_click.set_button(Gdk.BUTTON_PRIMARY)
        double_click.connect("pressed", self._on_primary_click)
        double_click.connect("released", self._on_primary_release)
        self.add_controller(double_click)

        # Dragging moves zoomed media; otherwise it swipes between files.
        self._swipe: SwipeTracker | None = None
        self._touch_moved = False  # the current touch is not a tap any more
        self._tapped = False  # the previous touch was a tap
        self._pan_start: tuple[float, float] | None = None
        self._pan_allowed = True
        drag = Gtk.GestureDrag()
        drag.set_button(Gdk.BUTTON_PRIMARY)
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("cancel", lambda *_: self._cancel_swipe())
        drag.connect("end", self._on_drag_finished)
        self.add_controller(drag)

        # A pinch on a touchpad or a touchscreen zooms.
        self._pinch_start_zoom = 1.0
        # Set by the signals: is_active() stays true after the pinch has ended.
        self._pinching = False
        pinch = Gtk.GestureZoom()
        pinch.connect("begin", self._on_pinch_begin)
        pinch.connect("scale-changed", self._on_pinch_scale)
        pinch.connect("end", self._on_pinch_end)
        self.add_controller(pinch)

        # The wheel zooms or switches files; two-finger scroll pans zoomed
        # media or swipes horizontally between files.
        self._wheel_zoom = True
        self._scroll_accum = 0.0
        self._scroll_swipe_dx = 0.0
        self._scroll_swipe_dy = 0.0
        self._scroll_swipe_blocked = False
        scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.BOTH_AXES)
        scroll.connect("scroll-begin", self._on_scroll_begin)
        scroll.connect("scroll", self._on_scroll)
        scroll.connect("scroll-end", self._on_scroll_end)
        self.add_controller(scroll)

        self._build_context_menu()

    def _on_primary_click(self, gesture, n_press: int, x: float, y: float) -> None:
        if n_press != 2 or self.controls_hovered() or self._is_control_at(x, y):
            return
        if self._tapped or not is_touch(gesture):  # two quick swipes are not a double tap
            self.activate_action("win.fullscreen", None)

    def _on_primary_release(self, gesture, n_press: int, x: float, y: float) -> None:
        self._tapped = (
            n_press == 1
            and is_touch(gesture)
            and not self._touch_moved
            and not self._is_control_at(x, y)
        )
        if self._tapped:
            self._show_touch_controls(not self._controls_visible)

    def _on_scroll_begin(self, _controller) -> None:
        self._scroll_swipe_dx = 0.0
        self._scroll_swipe_dy = 0.0
        self._scroll_swipe_blocked = False

    def _on_scroll_end(self, _controller) -> None:
        self._scroll_accum = 0.0
        self._scroll_swipe_dx = 0.0
        self._scroll_swipe_dy = 0.0
        self._scroll_swipe_blocked = False
        self._finish_swipe()

    def _on_scroll(self, controller, dx: float, dy: float) -> bool:
        if self.controls_hovered():
            return False  # let the volume/progress sliders handle it
        touchpad = self._is_touchpad_scroll(controller)
        if touchpad:
            scale = 1.0 if controller.get_unit() == Gdk.ScrollUnit.SURFACE else TOUCHPAD_PAN_STEP
            if self._picture.zoomed:
                x, y = self._picture.offset
                self._picture.move_to(x - dx * scale, y - dy * scale)
                return True
            if not self._scroll_swipe_blocked:
                self._scroll_swipe_dx -= dx * scale
                self._scroll_swipe_dy -= dy * scale
                if self._swipe is None:
                    if max(abs(self._scroll_swipe_dx), abs(self._scroll_swipe_dy)) < SWIPE_THRESHOLD:
                        return True
                    if abs(self._scroll_swipe_dy) > abs(self._scroll_swipe_dx):
                        self._scroll_swipe_blocked = True
                        # Count the movement spent on finding the direction.
                        dy = -self._scroll_swipe_dy / scale
                    else:
                        self._swipe = SwipeTracker(self._scroll_swipe_dx)
                if self._swipe is not None:
                    self._swipe.update(GLib.get_monotonic_time() / 1e6, self._scroll_swipe_dx)
                    self._picture.set_slide(self._swipe.offset)
                    return True
        ctrl = bool(controller.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK)
        if self._wheel_zoom or ctrl:
            if touchpad or dy == 0:
                return False  # touchpads zoom with a pinch
            self._picture.set_zoom(self._picture.zoom * ZOOM_STEP**-dy, self._last_pointer)
            return True
        if dy == 0:
            return False
        if touchpad:
            dy *= scale / TOUCHPAD_FILE_STEP
        if self._scroll_accum * dy < 0:
            self._scroll_accum = 0.0  # direction changed
        self._scroll_accum += dy
        while abs(self._scroll_accum) >= 1.0 - 1e-6:  # tolerate rounding
            step = 1 if self._scroll_accum > 0 else -1
            self._scroll_accum -= step
            self.emit("scroll-step", step)
        return True

    # -- zoom ---------------------------------------------------------------

    def set_wheel_zoom(self, enabled: bool) -> None:
        """Let the wheel zoom the media instead of emitting "scroll-step"."""
        self._wheel_zoom = enabled
        self._scroll_accum = 0.0

    def zoom_in(self) -> None:
        self._picture.set_elastic_zoom(self._picture.requested_zoom * ZOOM_STEP)

    def zoom_out(self) -> None:
        """Zoom out; past the window size the media springs back on `zoom_released()`."""
        self._picture.set_elastic_zoom(self._picture.requested_zoom / ZOOM_STEP)

    def zoom_released(self) -> None:
        """The zoom key was released."""
        if not self._pinching:
            self._picture.release_zoom()

    def zoom_reset(self) -> None:
        self._picture.reset_zoom()

    @staticmethod
    def _is_touchpad_scroll(controller: Gtk.EventControllerScroll) -> bool:
        # Wayland reports finger scrolling in pixels, X11 names the device.
        if controller.get_unit() == Gdk.ScrollUnit.SURFACE:
            return True
        device = controller.get_current_event_device()
        return device is not None and device.get_source() == Gdk.InputSource.TOUCHPAD

    def _on_pinch_begin(self, gesture: Gtk.GestureZoom, _sequence) -> None:
        self._pinching = True
        self._touch_moved = True  # lifting the last finger is not a tap
        self._stop_panning()
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self._picture.hold_zoom()
        self._pinch_start_zoom = self._picture.requested_zoom

    def _on_pinch_scale(self, gesture: Gtk.GestureZoom, scale: float) -> None:
        known, x, y = gesture.get_bounding_box_center()
        self._picture.set_elastic_zoom(self._pinch_start_zoom * scale, (x, y) if known else None)

    def _on_pinch_end(self, _gesture, _sequence) -> None:
        self._pinching = False
        self._picture.release_zoom()

    def _on_drag_begin(self, _gesture, x: float, y: float) -> None:
        self._pan_allowed = not self._is_control_at(x, y)
        self._touch_moved = self._pinching

    def _claim_drag(self, gesture: Gtk.GestureDrag) -> None:
        """From here on it is not a click, a tap or a double click any more."""
        if is_touch(gesture):
            # Claiming would keep a second finger from starting a pinch.
            self._touch_moved = True
        else:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def _on_drag_update(self, gesture: Gtk.GestureDrag, dx: float, dy: float) -> None:
        if self._pinching:
            # The first finger of a pinch also moves this gesture; claiming it
            # here would cancel the pinch. The finger that is lifted last must
            # not move the media either, so wait for the next touch.
            self._pan_allowed = False
        if not self._pan_allowed:
            return
        if self._swipe is not None or not self._picture.zoomed:
            self._update_swipe(gesture, dx, dy)
            return
        if self._pan_start is None:
            if not self._picture.zoomed or max(abs(dx), abs(dy)) < DRAG_THRESHOLD:
                return
            self._claim_drag(gesture)
            self._pan_start = self._picture.offset
            self._picture.set_cursor_from_name("grabbing")
        self._picture.move_to(self._pan_start[0] + dx, self._pan_start[1] + dy)

    def _on_drag_finished(self, _gesture, _sequence) -> None:
        self._stop_panning()
        self._finish_swipe()

    def _update_swipe(self, gesture: Gtk.GestureDrag, dx: float, dy: float) -> None:
        if self._swipe is None:
            if max(abs(dx), abs(dy)) < SWIPE_THRESHOLD:
                return
            self._claim_drag(gesture)
            if abs(dy) > abs(dx):
                self._pan_allowed = False  # a vertical movement means nothing here
                return
            self._swipe = SwipeTracker(dx)
            if not is_touch(gesture):
                self._picture.set_cursor_from_name("grabbing")
        self._swipe.update(GLib.get_monotonic_time() / 1e6, dx)
        self._picture.set_slide(self._swipe.offset)

    def _finish_swipe(self) -> None:
        swipe, self._swipe = self._swipe, None
        if swipe is None:
            return
        self._picture.set_cursor(None)
        direction = swipe.result(GLib.get_monotonic_time() / 1e6, self.get_width())
        if not direction:
            self._picture.slide_back()
            return
        outgoing, x = self._picture.capture(), self._picture.slide
        self.emit("swiped", direction)  # replaces the media
        self._picture.slide_in(outgoing, x, direction)

    def _cancel_swipe(self) -> None:
        if self._swipe is not None:
            self._swipe = None
            self._picture.set_cursor(None)
            self._picture.slide_back()

    def _stop_panning(self) -> None:
        if self._pan_start is not None:
            self._pan_start = None
            self._picture.set_cursor(None)

    # -- overlay widgets ----------------------------------------------------

    def _track_hover(self, widget: Gtk.Widget) -> None:
        tracker = Gtk.EventControllerMotion()
        widget.add_controller(tracker)
        self._hover_trackers.append(tracker)

    def _make_nav_button(
        self, icon: str, action: str, align: Gtk.Align, tooltip: str
    ) -> Gtk.Revealer:
        button = Gtk.Button(icon_name=icon)
        button.set_action_name(action)
        button.set_tooltip_text(tooltip)
        button.add_css_class("osd")
        button.add_css_class("circular")
        button.set_size_request(48, 48)
        button.set_focusable(False)
        button.set_margin_start(12)
        button.set_margin_end(12)
        self._track_hover(button)

        revealer = Gtk.Revealer()
        revealer.set_child(button)
        revealer.set_transition_type(Gtk.RevealerTransitionType.CROSSFADE)
        revealer.set_transition_duration(200)
        revealer.set_halign(align)
        revealer.set_valign(Gtk.Align.CENTER)
        revealer.set_reveal_child(False)
        self.add_overlay(revealer)
        self.set_measure_overlay(revealer, False)
        return revealer

    def _build_controls(self) -> None:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.add_css_class("osd")
        bar.add_css_class("picrandom-controls")

        self._play_button = Gtk.Button(icon_name="media-playback-start-symbolic")
        self._play_button.add_css_class("flat")
        self._play_button.add_css_class("circular")
        self._play_button.set_focusable(False)
        self._play_button.set_tooltip_text(_("Play / pause"))
        self._play_button.connect("clicked", lambda _b: self.toggle_video())
        bar.append(self._play_button)

        self._time_label = Gtk.Label(label="0:00 / 0:00")
        self._time_label.add_css_class("numeric")
        bar.append(self._time_label)

        self._progress = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 1.0, 0.001)
        self._progress.set_draw_value(False)
        self._progress.set_hexpand(True)
        self._progress.set_focusable(False)
        self._progress.connect("change-value", self._on_progress_change_value)
        legacy = Gtk.EventControllerLegacy()
        legacy.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        legacy.connect("event", self._on_progress_event)
        self._progress.add_controller(legacy)
        bar.append(self._progress)

        self._mute_button = Gtk.Button(icon_name=volume_icon(True, 1.0))
        self._mute_button.add_css_class("flat")
        self._mute_button.add_css_class("circular")
        self._mute_button.set_focusable(False)
        self._mute_button.connect("clicked", self._on_mute_clicked)
        bar.append(self._mute_button)

        self._volume_label = Gtk.Label(label="100%")
        self._volume_label.add_css_class("numeric")
        self._volume_label.set_width_chars(4)
        self._volume_label.set_xalign(1.0)
        bar.append(self._volume_label)

        self._volume_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 1.0, 0.01)
        self._volume_scale.set_draw_value(False)
        self._volume_scale.set_size_request(100, -1)
        self._volume_scale.set_focusable(False)
        self._volume_scale.set_tooltip_text(_("Volume"))
        self._volume_scale.connect("change-value", self._on_volume_change_value)
        bar.append(self._volume_scale)

        self._loop_button = Gtk.Button(icon_name="media-playlist-repeat-symbolic")
        self._loop_button.add_css_class("flat")
        self._loop_button.add_css_class("circular")
        self._loop_button.set_focusable(False)
        self._loop_button.connect("clicked", self._on_loop_clicked)
        bar.append(self._loop_button)

        self._controls_bar = bar
        self._track_hover(bar)

        clamp = Adw.Clamp(maximum_size=760, tightening_threshold=560)
        clamp.set_child(bar)
        clamp.set_margin_start(18)
        clamp.set_margin_end(18)
        clamp.set_margin_bottom(18)

        self._controls_revealer = Gtk.Revealer()
        self._controls_revealer.set_child(clamp)
        self._controls_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
        self._controls_revealer.set_transition_duration(200)
        self._controls_revealer.set_halign(Gtk.Align.FILL)
        self._controls_revealer.set_valign(Gtk.Align.END)
        self._controls_revealer.set_reveal_child(False)
        self.add_overlay(self._controls_revealer)
        self.set_measure_overlay(self._controls_revealer, False)
        self._refresh_audio_ui()

    def _build_context_menu(self) -> None:
        menu = Gio.Menu()
        menu.append(_("Open with…"), "win.open-with")
        menu.append(_("Open location"), "win.open-location")
        menu.append(_("Copy path"), "win.copy-path")
        self._popover = Gtk.PopoverMenu.new_from_model(menu)
        self._popover.set_parent(self)
        self._popover.set_has_arrow(False)
        self._popover.set_halign(Gtk.Align.START)
        self.connect("destroy", lambda _w: self._popover.unparent())
        self._popover.connect(
            "notify::visible",
            lambda p, _pspec: self.emit("context-menu-visible", p.get_visible()),
        )

        click = Gtk.GestureClick()
        click.set_button(Gdk.BUTTON_SECONDARY)
        click.connect("pressed", self._on_context_click)
        self.add_controller(click)

        long_press = Gtk.GestureLongPress()
        long_press.set_touch_only(True)
        long_press.connect("pressed", self._on_long_press)
        self.add_controller(long_press)

    def _on_context_click(self, _gesture, _n_press: int, x: float, y: float) -> None:
        self._show_context_menu(x, y)

    def _on_long_press(self, gesture: Gtk.GestureLongPress, x: float, y: float) -> None:
        if self._pinching or self._is_control_at(x, y):
            return
        # The finger is still down: it must not tap or swipe after this.
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self._show_context_menu(x, y)

    def _show_context_menu(self, x: float, y: float) -> None:
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        self._popover.set_pointing_to(rect)
        self._popover.popup()

    # -- pointer activity ---------------------------------------------------

    def controls_hovered(self) -> bool:
        """True while the pointer is over a button/panel or the progress is dragged."""
        if self._dragging:
            return True
        # Unmapped widgets may keep a stale "contains pointer" state: ignore them.
        return any(
            t.get_widget().get_mapped() and t.contains_pointer() for t in self._hover_trackers
        )

    def _is_control_at(self, x: float, y: float) -> bool:
        """True if a button or the video panel is at this point of the view."""
        widget = self.pick(x, y, Gtk.PickFlags.DEFAULT)
        return widget is not None and any(
            widget == t.get_widget() or widget.is_ancestor(t.get_widget())
            for t in self._hover_trackers
        )

    def _show_touch_controls(self, visible: bool) -> None:
        self._cancel_hide_timer()
        self._shown_by_touch = visible
        self._set_buttons_visible(visible)
        if visible:
            self._start_hide_timer(TOUCH_HIDE_BUTTONS_DELAY_MS)
        self.emit("touch-controls", visible)

    def _start_hide_timer(self, delay: int) -> None:
        self._cancel_hide_timer()
        self._hide_source = GLib.timeout_add(delay, self._hide_buttons_cb)

    def _cancel_hide_timer(self) -> None:
        if self._hide_source:
            GLib.source_remove(self._hide_source)
            self._hide_source = 0

    def _sync_controls(self) -> None:
        """Show the video panel together with the nav buttons, for videos only."""
        wanted = self._controls_visible and self.waits_for_end
        self._controls_revealer.set_reveal_child(wanted)

    def _set_buttons_visible(self, visible: bool) -> None:
        self._controls_visible = visible
        nav_visible = visible and self._nav_allowed
        self._prev_button.set_reveal_child(nav_visible)
        self._next_button.set_reveal_child(nav_visible)
        self._sync_controls()

    def set_nav_allowed(self, allowed: bool) -> None:
        """Show the previous/next buttons only when navigation is possible."""
        self._nav_allowed = allowed
        nav_visible = self._controls_visible and allowed
        self._prev_button.set_reveal_child(nav_visible)
        self._next_button.set_reveal_child(nav_visible)

    def _on_pointer_activity(self, controller, x: float = -1.0, y: float = -1.0) -> None:
        if is_touch(controller):
            # A finger shows the buttons with a tap; here it only keeps them.
            if self._shown_by_touch:
                self._start_hide_timer(TOUCH_HIDE_BUTTONS_DELAY_MS)
            return
        if controller.get_current_event_device() is None:
            return  # made up by GTK (e.g. after a touch), nothing has moved
        # GTK also reports "motion" when only the layout changed under a still
        # pointer; ignore those or the buttons would never stay hidden.
        if (x, y) == self._last_pointer:
            return
        self._last_pointer = (x, y)
        self._shown_by_touch = False
        self._set_buttons_visible(True)
        self._start_hide_timer(HIDE_BUTTONS_DELAY_MS)

    def _on_pointer_leave(self, controller) -> None:
        if is_touch(controller) or self._shown_by_touch:
            return  # lifting a finger also "leaves" the view
        self._last_pointer = None
        self._cancel_hide_timer()
        self._set_buttons_visible(False)

    def _hide_buttons_cb(self) -> bool:
        if self.controls_hovered():
            return GLib.SOURCE_CONTINUE
        self._hide_source = 0
        if self._shown_by_touch:
            self._show_touch_controls(False)
        else:
            self._set_buttons_visible(False)
        return GLib.SOURCE_REMOVE

    # -- media display ------------------------------------------------------

    def set_fill_window(self, fill: bool) -> None:
        """Cover the whole view, cropping the media, instead of fitting inside it."""
        self._picture.set_fill(fill)

    def set_autoplay(self, autoplay: bool) -> None:
        """Set whether the following videos start playing when they are shown."""
        self._autoplay = autoplay

    @property
    def waits_for_end(self) -> bool:
        """True while a video is loaded that is expected to emit video-finished."""
        return self._kind is MediaKind.VIDEO and not self._failed

    def clear(self) -> None:
        """Stop and release whatever is currently shown."""
        if self._gif_source:
            GLib.source_remove(self._gif_source)
            self._gif_source = 0
        if self._error_source:
            GLib.source_remove(self._error_source)
            self._error_source = 0
        if self._end_source:
            GLib.source_remove(self._end_source)
            self._end_source = 0
        self._gif_iter = None
        mf = self._media_file
        if mf is not None:
            for handler in self._media_handlers:
                mf.disconnect(handler)
            self._media_handlers = []
            mf.pause()
            self._picture.set_paintable(None)
            self._media_file = None
        else:
            self._picture.set_paintable(None)
        self._stop_panning()
        # A finger that is still down must not move the next media.
        self._pan_allowed = False
        self._swipe = None
        self._picture.set_cursor(None)
        self._scroll_swipe_blocked = True
        self._picture.reset_slide()
        self._picture.reset_zoom()
        self._kind = None
        self._failed = False
        self._dragging = False
        self._controls_revealer.set_reveal_child(False)
        self._error_label.set_visible(False)
        self._refresh_play_ui()
        self._refresh_progress_ui()
        self._refresh_audio_ui()

    def show_media(self, path: str) -> None:
        """Display the file at `path`, replacing the previous media."""
        self.clear()
        kind = classify(path)
        self._kind = kind
        try:
            if kind is MediaKind.VIDEO:
                self._show_video(path)
            elif kind is MediaKind.GIF:
                self._show_gif(path)
            else:
                self._show_image(path)
        except (GLib.Error, OSError) as exc:
            self._show_error(path, str(exc))
        self._sync_controls()

    def _show_error(self, path: str, message: str) -> None:
        self._failed = True
        self._picture.set_paintable(None)
        self._error_label.set_text(
            _("Failed to open {name}").format(
                name=GLib.filename_display_name(os.path.basename(path))
            )
            + f"\n{message}"
        )
        self._error_label.set_visible(True)
        self._controls_revealer.set_reveal_child(False)

    def _load_pixbuf(self, path: str) -> GdkPixbuf.Pixbuf:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
        oriented = pixbuf.apply_embedded_orientation()
        return oriented or pixbuf

    def _show_image(self, path: str) -> None:
        try:
            texture = Gdk.Texture.new_for_pixbuf(self._load_pixbuf(path))
        except GLib.Error:
            texture = Gdk.Texture.new_from_filename(path)
        self._picture.set_paintable(texture)

    def _show_gif(self, path: str) -> None:
        animation = GdkPixbuf.PixbufAnimation.new_from_file(path)
        if animation.is_static_image():
            self._picture.set_paintable(Gdk.Texture.new_for_pixbuf(animation.get_static_image()))
            return
        self._gif_iter = animation.get_iter(None)
        self._gif_frame()

    def _gif_frame(self) -> bool:
        it = self._gif_iter
        if it is None:
            return GLib.SOURCE_REMOVE
        self._picture.set_paintable(Gdk.Texture.new_for_pixbuf(it.get_pixbuf()))
        delay = it.get_delay_time()
        if delay < 0:
            self._gif_source = 0
            return GLib.SOURCE_REMOVE
        self._gif_source = GLib.timeout_add(max(delay, MIN_GIF_FRAME_MS), self._gif_advance)
        return GLib.SOURCE_REMOVE

    def _gif_advance(self) -> bool:
        self._gif_source = 0
        if self._gif_iter is not None:
            self._gif_iter.advance(None)
            self._gif_frame()
        return GLib.SOURCE_REMOVE

    def _show_video(self, path: str) -> None:
        mf = Gtk.MediaFile.new_for_filename(path)
        # Looping is done in _watch_end: Gtk.MediaStream.set_loop did not
        # restart playback in testing.
        mf.set_loop(False)
        self._media_file = mf
        self._last_shown_second = -1
        self._apply_audio_to_stream()
        self._media_handlers = [
            mf.connect("notify::error", self._on_video_error),
            mf.connect("notify::playing", lambda *_: self._refresh_play_ui()),
            mf.connect("notify::timestamp", self._on_timestamp),
            mf.connect("notify::duration", lambda *_: self._refresh_progress_ui()),
            mf.connect("notify::has-audio", lambda *_: self._refresh_audio_ui()),
            mf.connect("notify::prepared", self._on_prepared),
        ]
        self._picture.set_paintable(mf)
        if self._autoplay:
            mf.play()
        self._end_handled = False
        self._end_source = GLib.timeout_add(200, self._watch_end)
        self._refresh_play_ui()
        self._refresh_progress_ui()
        self._refresh_audio_ui()

    def _watch_end(self) -> bool:
        """Poll the current video for its end.

        Polling is used instead of the "ended" notification because that
        notification does not fire again after a video was restarted by
        looping. `_end_handled` makes one end count once; it is cleared when
        the stream reports it is no longer ended (i.e. it was restarted).
        """
        mf = self._media_file
        if mf is None or self._failed:
            self._end_source = 0
            return GLib.SOURCE_REMOVE
        if self._end_handled:
            if not mf.get_ended():
                self._end_handled = False
            return GLib.SOURCE_CONTINUE
        if mf.get_ended():
            self._end_handled = True
            if self._loop and self._loop_allowed:
                mf.seek(0)
                mf.play()
            else:
                self.emit("video-finished")
        return GLib.SOURCE_CONTINUE

    def _on_video_error(self, mf: Gtk.MediaFile, _pspec) -> None:
        error = mf.get_error()
        if error is None:
            return
        self._show_error(mf.get_file().get_path() or "", error.message)
        # Let the slideshow move on, but not in a tight loop.
        if not self._error_source:
            self._error_source = GLib.timeout_add(ERROR_FINISH_DELAY_MS, self._error_finish)

    def _error_finish(self) -> bool:
        self._error_source = 0
        self.emit("video-finished")
        return GLib.SOURCE_REMOVE

    def _on_prepared(self, _mf, _pspec) -> None:
        # Make sure audio settings reach the stream once it exists.
        self._apply_audio_to_stream()
        self._refresh_progress_ui()
        self._refresh_audio_ui()

    # -- video playback control --------------------------------------------

    @property
    def is_video(self) -> bool:
        return self._media_file is not None

    @property
    def video_playing(self) -> bool:
        return self._media_file is not None and self._media_file.get_playing()

    def set_video_playing(self, playing: bool) -> None:
        mf = self._media_file
        if mf is None or self._failed:
            return
        if playing:
            if mf.get_ended():
                mf.seek(0)
            mf.play()
        else:
            mf.pause()

    def toggle_video(self) -> None:
        """Play or pause the current video (no-op for other media)."""
        if self._media_file is not None and not self._failed:
            self.set_video_playing(not self._media_file.get_playing())

    def video_ended(self) -> bool:
        return self._media_file is not None and self._media_file.get_ended()

    # -- audio --------------------------------------------------------------

    def set_audio_state(self, muted: bool, volume: float) -> None:
        """Set mute/volume for the current and all following videos."""
        self._muted = muted
        self._volume = max(0.0, min(1.0, volume))
        self._apply_audio_to_stream()
        self._refresh_audio_ui()

    def _apply_audio_to_stream(self) -> None:
        mf = self._media_file
        if mf is None:
            return
        mf.set_muted(self._muted)
        mf.set_volume(self._volume)

    def _refresh_audio_ui(self) -> None:
        mf = self._media_file
        has_audio = mf is not None and mf.has_audio()
        self._mute_button.set_icon_name(volume_icon(self._muted, self._volume))
        self._mute_button.set_tooltip_text(_("Unmute") if self._muted else _("Mute"))
        self._mute_button.set_sensitive(has_audio)
        self._volume_label.set_text(f"{round(self._volume * 100)}%")
        self._volume_scale.set_value(self._volume)
        self._volume_scale.set_sensitive(has_audio and not self._muted)
        self._refresh_loop_ui()

    def _refresh_loop_ui(self) -> None:
        looping = self._loop and self._loop_allowed
        self._loop_button.set_icon_name(
            "media-playlist-repeat-symbolic" if looping else "media-playlist-consecutive-symbolic"
        )
        if not self._loop_allowed:
            tip = _("Looping is disabled during the slideshow")
        elif self._loop:
            tip = _("Loop video: on")
        else:
            tip = _("Loop video: off")
        self._loop_button.set_tooltip_text(tip)
        if looping:
            self._loop_button.add_css_class("picrandom-active")
        else:
            self._loop_button.remove_css_class("picrandom-active")

    def set_loop_state(self, loop: bool, allowed: bool = True) -> None:
        """Set whether the current and following videos loop.

        `allowed` is False during a slideshow: the stream does not loop and the
        button only shows the saved preference.
        """
        self._loop = loop
        self._loop_allowed = allowed
        self._refresh_loop_ui()

    def _on_loop_clicked(self, _button) -> None:
        self.set_loop_state(not self._loop, self._loop_allowed)
        self.emit("loop-changed", self._loop)

    def _on_mute_clicked(self, _button) -> None:
        self._muted = not self._muted
        self._apply_audio_to_stream()
        self._refresh_audio_ui()
        self.emit("muted-changed", self._muted)

    def _on_volume_change_value(self, _scale, _scroll, value: float) -> bool:
        self._volume = max(0.0, min(1.0, value))
        self._apply_audio_to_stream()
        self._volume_label.set_text(f"{round(self._volume * 100)}%")
        self._mute_button.set_icon_name(volume_icon(self._muted, self._volume))
        self.emit("volume-changed", self._volume)
        return False

    # -- progress -----------------------------------------------------------

    def _refresh_play_ui(self) -> None:
        playing = self._media_file is not None and self._media_file.get_playing()
        self._play_button.set_icon_name(
            "media-playback-pause-symbolic" if playing else "media-playback-start-symbolic"
        )
        self._play_button.set_tooltip_text(_("Pause") if playing else _("Play"))

    def _refresh_progress_ui(self) -> None:
        mf = self._media_file
        duration = mf.get_duration() if mf is not None else 0
        timestamp = mf.get_timestamp() if mf is not None else 0
        self._last_shown_second = int(timestamp // 1_000_000)
        self._time_label.set_text(f"{format_time(timestamp)} / {format_time(duration)}")
        self._progress.set_sensitive(duration > 0 and mf is not None and mf.is_seekable())
        if not self._dragging:
            self._progress.set_value(min(1.0, timestamp / duration) if duration > 0 else 0.0)

    def _on_timestamp(self, mf: Gtk.MediaFile, _pspec) -> None:
        if self._dragging:
            return
        duration = mf.get_duration()
        timestamp = mf.get_timestamp()
        self._progress.set_value(min(1.0, timestamp / duration) if duration > 0 else 0.0)
        second = int(timestamp // 1_000_000)
        if second != self._last_shown_second:
            self._last_shown_second = second
            self._time_label.set_text(f"{format_time(timestamp)} / {format_time(duration)}")

    def _on_progress_change_value(self, _scale, _scroll, value: float) -> bool:
        mf = self._media_file
        if mf is None or mf.get_duration() <= 0:
            return True
        fraction = max(0.0, min(1.0, value))
        target = int(fraction * mf.get_duration())
        mf.seek(target)
        self._time_label.set_text(f"{format_time(target)} / {format_time(mf.get_duration())}")
        return False

    def _on_progress_event(self, _controller, event) -> bool:
        if event is None:
            # GTK emits "event" without an event when the widget is unmapped or
            # reset (e.g. the video panel hides); any drag in progress is over.
            self._dragging = False
            return False
        event_type = event.get_event_type()
        if event_type in _PRESS_EVENTS:
            self._dragging = True
        elif event_type in _RELEASE_EVENTS:
            self._dragging = False
        return False
