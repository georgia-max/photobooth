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
    mouse_events = 0
    began = time.monotonic()
    end = began + RUN_SECONDS

    # The probe's own copy of the stroke, only for printing it.
    stroke_start = stroke_end = lifted_at = None
    presses = moves = 0
    touching = False

    try:
        while time.monotonic() < end:
            now = time.monotonic()
            for event in pygame.event.get():
                if event.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                    finger_events += 1
                    u, v = event.x, event.y
                    kind = {
                        pygame.FINGERDOWN: "down",
                        pygame.FINGERMOTION: "move",
                        pygame.FINGERUP: "up",
                    }[event.type]
                elif event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                    mouse_events += 1
                    if getattr(event, "touch", False):
                        continue  # SDL's copy of a finger event
                    u, v = event.pos[0] / screen_w, event.pos[1] / screen_h
                    kind = "down" if event.type == pygame.MOUSEBUTTONDOWN else "up"
                else:
                    continue

                px, py = lcd_to_portrait(
                    u, v, PORTRAIT_TO_LCD_ROTATION, PORTRAIT_UI_W, PORTRAIT_UI_H
                )
                getattr(swipes, kind)(px, py, now)

                if kind == "move":
                    moves += 1
                    pygame.draw.circle(
                        lcd, (120, 120, 120), (int(u * screen_w), int(v * screen_h)), 3
                    )
                else:
                    print(
                        f"{(now - began) * 1000:7.0f} ms  {kind:4}  screen ({u:.2f}, {v:.2f})"
                        f"  portrait ({px:.0f}, {py:.0f})"
                    )
                    pygame.draw.circle(
                        lcd, (255, 255, 255), (int(u * screen_w), int(v * screen_h)), 8
                    )
                pygame.display.flip()

                if kind == "down":
                    if stroke_start is None:
                        stroke_start = (px, py)
                    presses += 1
                    touching = True
                elif kind == "up":
                    touching = False
                    lifted_at = now
                if stroke_start is not None:
                    stroke_end = (px, py)

            now = time.monotonic()
            finished = (
                stroke_start is not None
                and not touching
                and now - lifted_at >= swipes.gap
            )
            direction = swipes.poll(now)
            if finished:
                dx = stroke_end[0] - stroke_start[0]
                dy = stroke_end[1] - stroke_start[1]
                verdict = {NEXT: "SWIPE NEXT", None: "no swipe"}.get(direction, "SWIPE PREVIOUS")
                print(
                    f"  STROKE: {presses} press(es), {moves} motion events, "
                    f"moved {dx:+.0f} px sideways, {dy:+.0f} px up/down "
                    f"(needs {swipes.min_dx:.0f} sideways) -> {verdict}"
                )
                stroke_start = stroke_end = lifted_at = None
                presses = moves = 0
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
