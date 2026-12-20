"""Check that pygame sees the touch screen the way the booth runs it.

On the Pi:
    (stop the booth first if it's running)
    cd ~/photobooth && python3 tools/touch_probe.py

It runs for 60 s (Ctrl+C to stop early) and prints every touch. Then:
1. Tap the corner that is top-left when you look at the booth upright
   (portrait). The "portrait" numbers should be near (0, 0).
2. Swipe left, then right. You should see SWIPE NEXT, then SWIPE PREVIOUS.
A white dot is drawn where each press starts and ends, and grey dots along
the drag.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from touch import NEXT, SwipeTracker, lcd_to_portrait  # noqa: E402

# Must match photobooth.py.
PORTRAIT_UI_W = 480
PORTRAIT_UI_H = 720
PORTRAIT_TO_LCD_ROTATION = -90

RUN_SECONDS = 60


def input_devices():
    try:
        text = Path("/proc/bus/input/devices").read_text()
    except OSError:
        return []
    return [
        line.split("=", 1)[1].strip('"')
        for line in text.splitlines()
        if line.startswith("N: Name=")
    ]


def main():
    print("Input devices the kernel sees:")
    for name in input_devices():
        print(f"  - {name}")

    pygame.init()
    lcd = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
    screen_w, screen_h = lcd.get_size()
    print(f"pygame {pygame.version.ver}, SDL {pygame.version.SDL}")
    print(f"Video driver: {pygame.display.get_driver()}, screen {screen_w}x{screen_h}")
    try:
        from pygame._sdl2 import touch as sdl_touch

        print(f"Touch devices pygame sees: {sdl_touch.get_num_devices()}")
    except Exception as e:
        print(f"Could not count touch devices: {e}")
    print(f"Touch the screen now ({RUN_SECONDS} s)...")

    lcd.fill((0, 0, 0))
    pygame.display.flip()

    swipes = SwipeTracker(PORTRAIT_UI_W, PORTRAIT_UI_H)
    finger_events = 0
    moves = 0
    down_at = None
    mouse_events = 0
    end = time.monotonic() + RUN_SECONDS

    try:
        while time.monotonic() < end:
            for event in pygame.event.get():
                if event.type == pygame.FINGERMOTION:
                    moves += 1
                    pygame.draw.circle(
                        lcd, (120, 120, 120),
                        (int(event.x * screen_w), int(event.y * screen_h)), 3,
                    )
                    pygame.display.flip()
                    continue
                if event.type in (pygame.FINGERDOWN, pygame.FINGERUP):
                    finger_events += 1
                    u, v, finger = event.x, event.y, event.finger_id
                    kind = "down" if event.type == pygame.FINGERDOWN else "up"
                    source = "finger"
                elif event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                    mouse_events += 1
                    if getattr(event, "touch", False):
                        continue  # SDL's copy of a finger event
                    u, v, finger = event.pos[0] / screen_w, event.pos[1] / screen_h, "mouse"
                    kind = "down" if event.type == pygame.MOUSEBUTTONDOWN else "up"
                    source = "mouse"
                else:
                    continue

                px, py = lcd_to_portrait(
                    u, v, PORTRAIT_TO_LCD_ROTATION, PORTRAIT_UI_W, PORTRAIT_UI_H
                )
                print(
                    f"{source} {kind}: screen ({u:.2f}, {v:.2f}) "
                    f"-> portrait ({px:.0f}, {py:.0f})"
                )
                pygame.draw.circle(
                    lcd, (255, 255, 255), (int(u * screen_w), int(v * screen_h)), 8
                )
                pygame.display.flip()

                if kind == "down":
                    moves = 0
                    down_at = (px, py)
                    swipes.down(finger, px, py)
                else:
                    direction = swipes.up(finger, px, py)
                    if down_at is not None:
                        dx, dy = px - down_at[0], py - down_at[1]
                        print(
                            f"  moved {dx:+.0f} px sideways, {dy:+.0f} px up/down, "
                            f"{moves} motion events (swipe needs {swipes.min_dx:.0f} sideways)"
                        )
                    if direction is not None:
                        print("SWIPE NEXT" if direction == NEXT else "SWIPE PREVIOUS")
            time.sleep(0.01)
    except KeyboardInterrupt:
        pass
    finally:
        pygame.quit()

    print("")
    print(f"Finger events: {finger_events}, mouse events: {mouse_events}")
    if finger_events == 0 and mouse_events == 0:
        if not any("touch" in name.lower() for name in input_devices()):
            print("RESULT: no touchscreen in the kernel. Check the touch")
            print("driver line in /boot/firmware/config.txt (README \"Touch setup\").")
        else:
            print("RESULT: the kernel has a touchscreen but no touches arrived.")
            print("Run: grep -i ads7846 /proc/interrupts")
            print("A count of 0 means the press signal isn't reaching the Pi:")
            print("check the 6 jumper wires (README \"Touch setup\").")
    else:
        print("RESULT: pygame gets touches. Paste this output back to Claude.")


if __name__ == "__main__":
    main()
