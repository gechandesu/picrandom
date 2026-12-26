"""Recognition of horizontal swipes (pure Python, no GTK)."""

from __future__ import annotations

SWIPE_THRESHOLD = 12.0  # pixels; a finger is less steady than a mouse
MIN_DISTANCE = 0.2  # part of the view width that switches the file by itself
MIN_FLICK_SPEED = 500.0  # pixels per second; a quick flick may be shorter
VELOCITY_WINDOW = 0.1  # seconds before the release that define the speed


class SwipeTracker:
    """Follows one horizontal finger movement and decides what it means."""

    def __init__(self, start: float) -> None:
        self._start = start
        self._samples: list[tuple[float, float]] = []

    @property
    def offset(self) -> float:
        """Distance moved since the swipe was recognised."""
        return self._samples[-1][1] - self._start if self._samples else 0.0

    def update(self, time: float, x: float) -> None:
        """Add a finger position; `time` is in seconds."""
        self._samples.append((time, x))
        while time - self._samples[0][0] > VELOCITY_WINDOW and len(self._samples) > 1:
            self._samples.pop(0)

    def velocity(self, now: float) -> float:
        """Speed at the time of the release, 0 if the finger had stopped."""
        recent = [s for s in self._samples if now - s[0] <= VELOCITY_WINDOW]
        if len(recent) < 2 or recent[-1][0] <= recent[0][0]:
            return 0.0
        return (recent[-1][1] - recent[0][1]) / (recent[-1][0] - recent[0][0])

    def result(self, now: float, width: float) -> int:
        """+1: next file (swiped left), -1: previous one, 0: stay."""
        offset = self.offset
        if offset == 0:
            return 0
        direction = -1 if offset > 0 else 1
        speed = -self.velocity(now) * direction  # negative: moving back
        if speed <= -MIN_FLICK_SPEED:
            return 0
        if speed >= MIN_FLICK_SPEED or abs(offset) >= width * MIN_DISTANCE:
            return direction
        return 0
