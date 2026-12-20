"""Print what the touch driver itself reports, with no pygame/SDL in between.

On the Pi (stop the booth first if it's running):
    cd ~/photobooth && python3 tools/touch_raw.py

Press and drag slowly across the screen a few times. For each press it
prints how many positions the driver sent and where it started and ended.
Ctrl+C to stop. No extra packages needed.
"""

import struct
import sys
import time
from pathlib import Path

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
BTN_TOUCH = 0x14A
ABS_X, ABS_Y, ABS_PRESSURE = 0, 1, 24

EVENT = struct.Struct("llHHi")  # struct input_event on this machine


def touch_device():
    text = Path("/proc/bus/input/devices").read_text()
    for block in text.split("\n\n"):
        if "ADS7846" in block or "Touchscreen" in block:
            for word in block.split():
                if word.startswith("event"):
                    return f"/dev/input/{word}"
    return None


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else touch_device()
    if path is None:
        print("No touchscreen found in /proc/bus/input/devices.")
        return
    print(f"Reading {path}. Press and drag slowly; Ctrl+C to stop.")

    x = y = pressure = None
    pressed = False
    samples = 0
    reports = 0
    moved = False
    first = last = None
    pressures = []
    started = None

    with open(path, "rb") as dev:
        while True:
            data = dev.read(EVENT.size)
            if len(data) < EVENT.size:
                return
            _sec, _usec, ev_type, code, value = EVENT.unpack(data)

            if ev_type == EV_ABS:
                if code == ABS_X:
                    x = value
                    moved = True
                elif code == ABS_Y:
                    y = value
                    moved = True
                elif code == ABS_PRESSURE:
                    pressure = value
            elif ev_type == EV_KEY and code == BTN_TOUCH:
                if value:
                    pressed = True
                    samples = 0
                    reports = 0
                    first = None
                    pressures = []
                    started = time.monotonic()
                else:
                    pressed = False
                    held = (time.monotonic() - started) * 1000 if started else 0
                    p_range = (
                        f"{min(pressures)}..{max(pressures)}" if pressures else "none"
                    )
                    print(
                        f"press: {held:5.0f} ms, {reports} report(s), {samples} new position(s), "
                        f"from {first} to {last}, pressure {p_range}"
                    )
            elif ev_type == EV_SYN:
                if pressed and x is not None:
                    reports += 1
                    if moved or first is None:
                        samples += 1
                    if first is None:
                        first = (x, y)
                    last = (x, y)
                    if pressure is not None:
                        pressures.append(pressure)
                moved = False


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
