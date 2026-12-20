from pathlib import Path

import pytest

from touch import (
    NEXT,
    PREVIOUS,
    button_boxes,
    button_image,
    frame_sort_key,
    lcd_to_portrait,
    step_frame,
    tap_direction,
)

UI_W, UI_H = 480, 720


# lcd_to_portrait: the app rotates its portrait UI -90 (clockwise) onto the
# landscape screen, so touches must be turned back the other way.

def test_lcd_top_right_is_portrait_top_left():
    assert lcd_to_portrait(1.0, 0.0, -90, UI_W, UI_H) == (0, 0)


def test_lcd_bottom_left_is_portrait_bottom_right():
    assert lcd_to_portrait(0.0, 1.0, -90, UI_W, UI_H) == (UI_W, UI_H)


def test_lcd_top_left_is_portrait_bottom_left():
    assert lcd_to_portrait(0.0, 0.0, -90, UI_W, UI_H) == (0, UI_H)


def test_lcd_centre_stays_centre():
    assert lcd_to_portrait(0.5, 0.5, -90, UI_W, UI_H) == (UI_W / 2, UI_H / 2)


def test_rotation_90_is_the_mirror_turn():
    assert lcd_to_portrait(0.0, 1.0, 90, UI_W, UI_H) == (0, 0)


def test_rotation_0_only_scales():
    assert lcd_to_portrait(0.25, 0.5, 0, UI_W, UI_H) == (UI_W * 0.25, UI_H * 0.5)


def test_unsupported_rotation_is_refused():
    with pytest.raises(ValueError):
        lcd_to_portrait(0.5, 0.5, 45, UI_W, UI_H)


# Frame buttons: the strip fills the middle of the portrait UI and the
# ‹ › buttons sit in the black columns either side. Tapping anywhere in a
# column counts, not only on the drawn button.

STRIP_W = 240  # a 1:3 strip fitted to 480x720


def test_tap_in_left_column_is_previous():
    assert tap_direction(60, UI_W, STRIP_W) == PREVIOUS


def test_tap_in_right_column_is_next():
    assert tap_direction(420, UI_W, STRIP_W) == NEXT


def test_tap_on_the_strip_does_nothing():
    assert tap_direction(240, UI_W, STRIP_W) is None


def test_left_column_ends_where_the_strip_starts():
    assert tap_direction(119, UI_W, STRIP_W) == PREVIOUS
    assert tap_direction(120, UI_W, STRIP_W) is None


def test_right_column_starts_where_the_strip_ends():
    assert tap_direction(359, UI_W, STRIP_W) is None
    assert tap_direction(360, UI_W, STRIP_W) == NEXT


def test_buttons_sit_inside_their_columns():
    boxes = button_boxes(UI_W, UI_H, STRIP_W)
    px, py, pw, ph = boxes[PREVIOUS]
    nx, ny, nw, nh = boxes[NEXT]
    assert px >= 0 and px + pw <= 120
    assert nx >= 360 and nx + nw <= UI_W
    assert 0 <= py and py + ph <= UI_H


def test_buttons_are_mirror_images():
    boxes = button_boxes(UI_W, UI_H, STRIP_W)
    px, py, pw, ph = boxes[PREVIOUS]
    nx, ny, nw, nh = boxes[NEXT]
    assert (pw, ph, py) == (nw, nh, ny)
    assert px == UI_W - (nx + nw)


def test_button_image_has_the_box_size():
    w, h = button_boxes(UI_W, UI_H, STRIP_W)[NEXT][2:]
    img = button_image(NEXT, w, h)
    assert img.size == (w, h)
    assert img.mode == "RGBA"


def test_button_arrows_point_their_way():
    # A > has its tip (middle row) to the right of its arms (upper row);
    # a < the other way round.
    w, h = 90, 144

    def white_x(img, y):
        xs = [x for x in range(w) if img.getpixel((x, y))[:3] == (255, 255, 255)]
        return sum(xs) / len(xs)

    def tip_minus_arm(direction):
        img = button_image(direction, w, h)
        return white_x(img, h // 2) - white_x(img, int(h * 0.36))

    assert tip_minus_arm(NEXT) > 0
    assert tip_minus_arm(PREVIOUS) < 0


# Frames are ordered by the number in their name, not alphabetically.

def test_frames_sort_by_number():
    names = ["frame1.png", "frame10.png", "frame2.png", "frame9.png"]
    ordered = sorted((Path(n) for n in names), key=frame_sort_key)
    assert [p.name for p in ordered] == [
        "frame1.png", "frame2.png", "frame9.png", "frame10.png"
    ]


def test_names_without_numbers_sort_after_by_name():
    names = ["zeta.png", "frame2.png", "alpha.png"]
    ordered = sorted((Path(n) for n in names), key=frame_sort_key)
    assert [p.name for p in ordered] == ["frame2.png", "alpha.png", "zeta.png"]


# step_frame wraps around both ends.

def test_step_next_wraps_to_first():
    assert step_frame(9, NEXT, 10) == 0


def test_step_previous_wraps_to_last():
    assert step_frame(0, PREVIOUS, 10) == 9


def test_step_moves_one():
    assert step_frame(3, NEXT, 10) == 4
