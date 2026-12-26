"""Geometry of the zoomable media view (pure Python, no GTK)."""

from __future__ import annotations

import math

MIN_ZOOM = 1.0
MAX_ZOOM = 10.0
ZOOM_STEP = 1.25

# Outside [MIN_ZOOM, MAX_ZOOM] the media can be squeezed/stretched temporarily,
# with growing resistance, before springing back on release.
SQUEEZE_LIMIT = 0.7
STRETCH_LIMIT = 13.0
_MIN_REQUEST = 0.1  # keeps `unsqueeze` away from 0, which no factor can leave
_MAX_REQUEST = MAX_ZOOM / _MIN_REQUEST


def squeeze(zoom: float) -> float:
    """Turn a requested zoom into the displayed one, within [SQUEEZE_LIMIT, STRETCH_LIMIT]."""
    if zoom < MIN_ZOOM:
        return SQUEEZE_LIMIT + (MIN_ZOOM - SQUEEZE_LIMIT) * max(zoom, _MIN_REQUEST) ** 2
    if zoom > MAX_ZOOM:
        ratio = MAX_ZOOM / min(zoom, _MAX_REQUEST)
        return STRETCH_LIMIT - (STRETCH_LIMIT - MAX_ZOOM) * ratio**2
    return zoom


def unsqueeze(zoom: float) -> float:
    """The requested zoom that `squeeze` displays as `zoom`."""
    if zoom < MIN_ZOOM:
        part = max(0.0, zoom - SQUEEZE_LIMIT) / (MIN_ZOOM - SQUEEZE_LIMIT)
        return max(math.sqrt(part), _MIN_REQUEST)
    if zoom > MAX_ZOOM:
        part = max(0.0, STRETCH_LIMIT - zoom) / (STRETCH_LIMIT - MAX_ZOOM)
        return MAX_ZOOM / max(math.sqrt(part), _MIN_REQUEST)
    return zoom


def fitted_size(
    media: tuple[float, float], view: tuple[float, float], fill: bool
) -> tuple[float, float]:
    """Size of the media at zoom 1: inside the view, or covering it if `fill`.

    Media without a known size (e.g. a video that is still loading) takes the
    whole view.
    """
    media_w, media_h = media
    view_w, view_h = view
    if media_w <= 0 or media_h <= 0:
        return view
    ratios = (view_w / media_w, view_h / media_h)
    scale = max(ratios) if fill else min(ratios)
    return (math.ceil(media_w * scale), math.ceil(media_h * scale))


class Viewport:
    """Zoom factor and position of the media inside the view.

    `x` and `y` are the offset of the media centre from the view centre. The
    media can only be moved while zoomed in, and never so far that a gap
    opens between its edge and the edge of the view.
    """

    def __init__(self) -> None:
        self.zoom = MIN_ZOOM
        self.x = 0.0
        self.y = 0.0
        self._media = (0.0, 0.0)
        self._view = (0.0, 0.0)
        self._fill = False

    @property
    def zoomed(self) -> bool:
        return self.zoom > MIN_ZOOM

    def configure(
        self, media: tuple[float, float], view: tuple[float, float], fill: bool
    ) -> None:
        """Update the sizes, keeping the zoom and (if possible) the position."""
        self._media, self._view, self._fill = media, view, fill
        self._clamp()

    def reset(self) -> None:
        self.zoom = MIN_ZOOM
        self.x = self.y = 0.0

    def set_zoom(
        self,
        zoom: float,
        anchor: tuple[float, float] | None = None,
        minimum: float = MIN_ZOOM,
        maximum: float = MAX_ZOOM,
    ) -> None:
        """Zoom while the media point under `anchor` stays where it is.

        `anchor` is in view coordinates; the default is the view centre.
        """
        zoom = max(minimum, min(maximum, zoom))
        if math.isclose(zoom, MIN_ZOOM, abs_tol=1e-6):
            zoom = MIN_ZOOM  # repeated steps must not leave a rounding error
        ax = ay = 0.0
        if anchor is not None:
            ax = anchor[0] - self._view[0] / 2
            ay = anchor[1] - self._view[1] / 2
        factor = zoom / self.zoom
        self.x = ax - (ax - self.x) * factor
        self.y = ay - (ay - self.y) * factor
        self.zoom = zoom
        self._clamp()

    def move_to(self, x: float, y: float) -> None:
        self.x, self.y = x, y
        self._clamp()

    def rect(self) -> tuple[float, float, float, float]:
        """Position and size of the media in view coordinates: x, y, w, h."""
        w, h = self._size()
        left = (self._view[0] - w) / 2 + self.x
        top = (self._view[1] - h) / 2 + self.y
        return (math.floor(left), math.floor(top), w, h)

    def _size(self) -> tuple[float, float]:
        w, h = fitted_size(self._media, self._view, self._fill)
        return (w * self.zoom, h * self.zoom)

    def _clamp(self) -> None:
        if not self.zoomed:
            self.x = self.y = 0.0
            return
        w, h = self._size()
        limit_x = max(0.0, (w - self._view[0]) / 2)
        limit_y = max(0.0, (h - self._view[1]) / 2)
        self.x = max(-limit_x, min(limit_x, self.x))
        self.y = max(-limit_y, min(limit_y, self.y))
