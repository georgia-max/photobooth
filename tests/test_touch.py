from pathlib import Path

import pytest

from touch import (
    NEXT,
    PREVIOUS,
    SwipeTracker,
    frame_sort_key,
    lcd_to_portrait,
    step_frame,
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


# SwipeTracker works in portrait pixels.

def swipe(tracker, start, end, finger=0):
    tracker.down(finger, *start)
    return tracker.up(finger, *end)


def tracker():
    return SwipeTracker(UI_W, UI_H)


def test_swipe_left_is_next():
    assert swipe(tracker(), (400, 360), (100, 360)) == NEXT


def test_swipe_right_is_previous():
    assert swipe(tracker(), (100, 360), (400, 360)) == PREVIOUS


def test_tap_is_ignored():
    assert swipe(tracker(), (240, 360), (245, 362)) is None


def test_short_drag_under_threshold_is_ignored():
    # 15% of 480 px is 72 px.
    assert swipe(tracker(), (240, 360), (240 - 70, 360)) is None


def test_drag_just_over_threshold_counts():
    assert swipe(tracker(), (240, 360), (240 - 75, 360)) == NEXT


def test_mostly_vertical_drag_is_ignored():
    assert swipe(tracker(), (240, 100), (140, 600)) is None


def test_up_without_down_is_ignored():
    assert tracker().up(0, 100, 360) is None


def test_second_finger_is_ignored():
    t = tracker()
    t.down(0, 400, 360)
    t.down(1, 400, 360)
    assert t.up(1, 100, 360) is None
    assert t.up(0, 100, 360) == NEXT


def test_reset_forgets_the_finger_down():
    t = tracker()
    t.down(0, 400, 360)
    t.reset()
    assert t.up(0, 100, 360) is None


def test_each_swipe_needs_its_own_down():
    t = tracker()
    assert swipe(t, (400, 360), (100, 360)) == NEXT
    assert t.up(0, 50, 360) is None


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
