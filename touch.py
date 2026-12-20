"""Touch-screen swipes for changing frames.

Kept apart from photobooth.py (which needs the camera and GPIO) so it can be
tested on a laptop.
"""

import re

NEXT = 1
PREVIOUS = -1

# A swipe has to cover this share of the portrait UI's width.
MIN_SWIPE_FRACTION = 0.15

# Presses closer together than this are one stroke (see SwipeTracker).
STROKE_GAP_SECONDS = 0.3


def lcd_to_portrait(u, v, rotation, ui_w, ui_h):
    """Turn a touch on the screen into a point on the portrait UI.

    u, v run 0..1 across and down the screen as it is wired (landscape).
    rotation is the angle the UI was rotated by to draw it (PIL's
    Image.rotate, counter-clockwise degrees), so this undoes that turn.
    Returns portrait pixel coordinates.
    """
    if rotation == 0:
        return u * ui_w, v * ui_h
    if rotation == -90:
        return v * ui_w, (1 - u) * ui_h
    if rotation == 90:
        return (1 - v) * ui_w, u * ui_h
    if rotation in (180, -180):
        return (1 - u) * ui_w, (1 - v) * ui_h
    raise ValueError(f"Unsupported rotation: {rotation}")


class SwipeTracker:
    """Turns presses into NEXT (swipe left), PREVIOUS (swipe right) or None.

    The resistive screen often breaks one drag into many short presses, so
    presses that follow each other within STROKE_GAP_SECONDS are one stroke.
    The stroke is judged by poll() once the finger has been off that long,
    from where it started to where it ended.

    Coordinates are portrait pixels, times are seconds (time.monotonic()).
    """

    def __init__(self, ui_w, ui_h, min_fraction=MIN_SWIPE_FRACTION,
                 gap=STROKE_GAP_SECONDS):
        self.ui_w = ui_w
        self.ui_h = ui_h
        self.min_dx = ui_w * min_fraction
        self.gap = gap
        self.reset()

    def down(self, x, y, at):
        if self._start is None:
            self._start = (x, y)
        self._end = (x, y)
        self._touching = True

    def move(self, x, y, at):
        if self._start is not None:
            self._end = (x, y)

    def up(self, x, y, at):
        if self._start is None:
            return
        self._end = (x, y)
        self._touching = False
        self._lifted_at = at

    def poll(self, now):
        """The finished stroke's direction, once; otherwise None."""
        if self._start is None or self._touching:
            return None
        if now - self._lifted_at < self.gap:
            return None

        (start_x, start_y), (end_x, end_y) = self._start, self._end
        self.reset()

        dx = end_x - start_x
        dy = end_y - start_y
        if abs(dx) < self.min_dx or abs(dx) <= abs(dy):
            return None
        return NEXT if dx < 0 else PREVIOUS

    def reset(self):
        self._start = None
        self._end = None
        self._touching = False
        self._lifted_at = None


def frame_sort_key(path):
    """Sort frame files by the number in their name: frame2 before frame10."""
    numbers = re.findall(r"\d+", path.stem)
    if numbers:
        return (0, int(numbers[-1]), path.name)
    return (1, 0, path.name)


def step_frame(index, direction, count):
    return (index + direction) % count
