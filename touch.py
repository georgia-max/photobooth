"""Touch-screen swipes for changing frames.

Kept apart from photobooth.py (which needs the camera and GPIO) so it can be
tested on a laptop.
"""

import re

NEXT = 1
PREVIOUS = -1

# A swipe has to cover this share of the portrait UI's width.
MIN_SWIPE_FRACTION = 0.15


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
    """Turns finger-down / finger-up pairs into NEXT, PREVIOUS or None.

    Only the first finger on the screen counts. Coordinates are portrait
    pixels. Swipe left is NEXT, swipe right is PREVIOUS.
    """

    def __init__(self, ui_w, ui_h, min_fraction=MIN_SWIPE_FRACTION):
        self.ui_w = ui_w
        self.ui_h = ui_h
        self.min_dx = ui_w * min_fraction
        self._finger = None
        self._start = None

    def down(self, finger, x, y):
        if self._finger is None:
            self._finger = finger
            self._start = (x, y)

    def up(self, finger, x, y):
        if finger != self._finger:
            return None
        start_x, start_y = self._start
        self.reset()

        dx = x - start_x
        dy = y - start_y
        if abs(dx) < self.min_dx or abs(dx) <= abs(dy):
            return None
        return NEXT if dx < 0 else PREVIOUS

    def reset(self):
        self._finger = None
        self._start = None


def frame_sort_key(path):
    """Sort frame files by the number in their name: frame2 before frame10."""
    numbers = re.findall(r"\d+", path.stem)
    if numbers:
        return (0, int(numbers[-1]), path.name)
    return (1, 0, path.name)


def step_frame(index, direction, count):
    return (index + direction) % count
