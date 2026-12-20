"""Touch-screen ‹ › buttons for changing frames.

Kept apart from photobooth.py (which needs the camera and GPIO) so it can be
tested on a laptop.
"""

import re

NEXT = 1
PREVIOUS = -1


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


def _column_width(ui_w, strip_w):
    """Width of the empty column either side of the strip."""
    return (ui_w - strip_w) // 2


def tap_direction(x, ui_w, strip_w):
    """PREVIOUS for a tap left of the strip, NEXT right of it, else None.

    The whole column counts, not only the drawn button: resistive touch
    lands a few millimetres off near the edges.
    """
    column = _column_width(ui_w, strip_w)
    if x < column:
        return PREVIOUS
    if x >= ui_w - column:
        return NEXT
    return None


def button_boxes(ui_w, ui_h, strip_w):
    """(x, y, w, h) of the ‹ (PREVIOUS) and › (NEXT) buttons on the UI."""
    column = _column_width(ui_w, strip_w)
    margin = max(4, column * 13 // 100)
    w = column - 2 * margin
    h = w * 16 // 10
    y = (ui_h - h) // 2
    return {
        PREVIOUS: (margin, y, w, h),
        NEXT: (ui_w - margin - w, y, w, h),
    }


def button_image(direction, w, h):
    """A see-through rounded button with a white arrow, as an RGBA image."""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    radius = min(w, h) // 4
    draw.rounded_rectangle(
        (0, 0, w - 1, h - 1), radius=radius,
        fill=(0, 0, 0, 140), outline=(200, 200, 200, 200), width=3,
    )
    arrow = [
        (w * 0.36, h * 0.32),
        (w * 0.64, h * 0.50),
        (w * 0.36, h * 0.68),
    ]
    draw.line(arrow, fill=(255, 255, 255, 255), width=max(3, w // 8), joint="curve")
    if direction == PREVIOUS:
        img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    return img


def frame_sort_key(path):
    """Sort frame files by the number in their name: frame2 before frame10."""
    numbers = re.findall(r"\d+", path.stem)
    if numbers:
        return (0, int(numbers[-1]), path.name)
    return (1, 0, path.name)


def step_frame(index, direction, count):
    return (index + direction) % count
